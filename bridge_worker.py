#!/usr/bin/env python3
"""Sync one GitHub Actions run into DRIVE_VIRTUAL_CLOUD.

The worker is idempotent: retrying a source run updates files with the same name
inside the same Drive folder instead of creating duplicate copies. A receipt is
written only after the run has been processed, with SHA-256 verification results.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

import requests
from google.oauth2.credentials import Credentials as UserCredentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

API = "https://api.github.com"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_ARTIFACT_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
MAX_ARTIFACT_MEMBERS = 10_000
MAX_CHECKSUM_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_GITHUB_API_PAGES = 100
MAX_DRIVE_PAGES = 100
DOWNLOAD_CHUNK_SIZE = 1024 * 1024


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value

def validate_run_id(value: str) -> str:
    """Reject malformed manually supplied source run IDs before any API or Drive call."""
    if not isinstance(value, str) or re.fullmatch(r"[0-9]+", value) is None:
        raise ValueError("GitHub Actions run ID must contain ASCII digits only.")
    return value


def validate_drive_folder_id(value: object) -> str:
    """Accept only opaque Drive IDs; reject query injection and path-like values."""
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9_-]{10,200}", value) is None:
        raise ValueError("Google Drive folder ID must contain 10-200 ASCII letters, digits, hyphens, or underscores.")
    return value


def is_github_api_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme == "https" and parsed.netloc == "api.github.com"


def safe_artifact_file_stem(artifact_id: object, artifact_name: object) -> str:
    """Build a unique, filesystem-safe local stem from untrusted artifact metadata."""
    artifact_id_text = str(artifact_id)
    if re.fullmatch(r"[0-9]+", artifact_id_text) is None:
        raise ValueError("GitHub artifact ID must contain ASCII digits only.")

    name = re.sub(r"[^A-Za-z0-9._-]+", "_", str(artifact_name or "")).strip(" ._")
    name = name[:80].rstrip(" ._")
    if not name or name in {".", ".."}:
        name = "artifact"
    return f"{name}-{artifact_id_text}"


def github_session(token: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "drive-virtual-cloud-bridge/3.0",
    })
    return session


def get_json(session: requests.Session, url: str) -> Any:
    response = session.get(url, timeout=60)
    response.raise_for_status()
    return response.json()

def get_all_items(session: requests.Session, url: str, key: str) -> list[dict[str, Any]]:
    """Follow GitHub API pagination with same-origin and page-count guards."""
    items: list[dict[str, Any]] = []
    visited_urls: set[str] = set()
    pages = 0
    while url:
        if not is_github_api_url(url):
            raise RuntimeError("GitHub API pagination URL must remain on https://api.github.com")
        if url in visited_urls:
            raise RuntimeError("GitHub API pagination returned a repeated URL")
        pages += 1
        if pages > MAX_GITHUB_API_PAGES:
            raise RuntimeError(f"GitHub API pagination exceeded {MAX_GITHUB_API_PAGES} pages")
        visited_urls.add(url)
        response = session.get(url, timeout=60)
        try:
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict) or not isinstance(payload.get(key, []), list):
                raise RuntimeError(f"GitHub API response field {key!r} must be a list")
            items.extend(payload.get(key, []))
            next_url = response.links.get("next", {}).get("url")
        finally:
            response.close()
        if next_url and not is_github_api_url(next_url):
            raise RuntimeError("GitHub pagination link must remain on https://api.github.com")
        url = next_url
    return items


def download_bytes(session: requests.Session, url: str) -> bytes:
    """Download a response with a strict byte ceiling and bounded memory use."""
    response = session.get(url, timeout=180, allow_redirects=True, stream=True)
    try:
        response.raise_for_status()
        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > MAX_DOWNLOAD_BYTES:
                    raise RuntimeError("download exceeds the 512 MiB response limit")
            except ValueError:
                pass

        payload = bytearray()
        for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
            if not chunk:
                continue
            if len(payload) + len(chunk) > MAX_DOWNLOAD_BYTES:
                raise RuntimeError("download exceeds the 512 MiB response limit")
            payload.extend(chunk)
        return bytes(payload)
    finally:
        response.close()


def drive_client(user_credentials_json: str):
    info = json.loads(user_credentials_json)
    if info.get("type") != "authorized_user":
        raise RuntimeError("GDRIVE_USER_CREDENTIALS_JSON must be an authorized_user OAuth JSON.")
    creds = UserCredentials.from_authorized_user_info(info, scopes=[DRIVE_SCOPE])
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def escape_drive_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")


def find_named_files(drive, folder_id: str, name: str) -> list[dict[str, Any]]:
    """Return matching Drive files with validated IDs and bounded pagination."""
    folder_id = validate_drive_folder_id(folder_id)
    q = f"'{folder_id}' in parents and name = '{escape_drive_query(name)}' and trashed = false"
    files: list[dict[str, Any]] = []
    page_token = None
    seen_tokens: set[str] = set()
    pages = 0
    while True:
        pages += 1
        if pages > MAX_DRIVE_PAGES:
            raise RuntimeError(f"Google Drive pagination exceeded {MAX_DRIVE_PAGES} pages")
        if page_token:
            if page_token in seen_tokens:
                raise RuntimeError("Google Drive pagination returned a repeated page token")
            seen_tokens.add(page_token)
        params = {
            "q": q,
            "fields": "nextPageToken,files(id,name,webViewLink,parents)",
            "pageSize": 1000,
        }
        if page_token:
            params["pageToken"] = page_token
        result = drive.files().list(**params).execute()
        files.extend(result.get("files", []))
        next_page_token = result.get("nextPageToken")
        if not next_page_token:
            return files
        if next_page_token in seen_tokens:
            raise RuntimeError("Google Drive pagination returned a repeated page token")
        page_token = next_page_token


def upsert_file(drive, local_path: Path, folder_id: str, name: str | None = None):
    final_name = name or local_path.name
    media = MediaFileUpload(str(local_path), resumable=True)
    existing = find_named_files(drive, folder_id, final_name)
    if existing:
        file_id = existing[0]["id"]
        return drive.files().update(fileId=file_id, media_body=media, fields="id,name,webViewLink,parents").execute()
    return drive.files().create(
        body={"name": final_name, "parents": [folder_id]},
        media_body=media,
        fields="id,name,webViewLink,parents",
    ).execute()


def delete_named(drive, folder_id: str, name: str) -> None:
    for item in find_named_files(drive, folder_id, name):
        drive.files().delete(fileId=item["id"]).execute()


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def verify_artifact_zip(raw: bytes) -> dict[str, Any]:
    result: dict[str, Any] = {"ok": False, "checked": 0, "errors": []}
    try:
        if len(raw) > MAX_DOWNLOAD_BYTES:
            result["errors"].append("artifact ZIP exceeds the 512 MiB download limit")
            return result
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ARTIFACT_MEMBERS:
                result["errors"].append(f"artifact ZIP contains more than {MAX_ARTIFACT_MEMBERS} members")
                return result
            declared_uncompressed = sum(info.file_size for info in infos)
            if declared_uncompressed > MAX_ARTIFACT_UNCOMPRESSED_BYTES:
                result["errors"].append("artifact ZIP exceeds the 1 GiB uncompressed size limit")
                return result
            member_names = [info.filename for info in infos]
            if len(member_names) != len(set(member_names)):
                result["errors"].append("duplicate ZIP member names")
                return result
            names = set(member_names)
            checksum_members = [n for n in member_names if n.endswith("SHA256SUMS.txt")]
            if not checksum_members:
                result["errors"].append("SHA256SUMS.txt missing")
                return result
            if len(checksum_members) != 1:
                result["errors"].append("multiple SHA256SUMS.txt manifests")
                return result
            manifest_name = checksum_members[0]
            manifest_info = zf.getinfo(manifest_name)
            if manifest_info.file_size > MAX_CHECKSUM_MANIFEST_BYTES:
                result["errors"].append("SHA256SUMS.txt exceeds the 4 MiB manifest limit")
                return result
            with zf.open(manifest_info) as manifest_stream:
                manifest_bytes = manifest_stream.read(MAX_CHECKSUM_MANIFEST_BYTES + 1)
            if len(manifest_bytes) > MAX_CHECKSUM_MANIFEST_BYTES:
                result["errors"].append("SHA256SUMS.txt exceeds the 4 MiB manifest limit")
                return result
            manifest = manifest_bytes.decode("utf-8", errors="replace")
            manifest_prefix = manifest_name.rsplit("/", 1)[0] + "/" if "/" in manifest_name else ""
            total_uncompressed_read = len(manifest_bytes)
            for line in manifest.splitlines():
                if not line.strip():
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2:
                    result["errors"].append(f"invalid manifest line: {line[:100]}")
                    continue
                expected, rel = parts[0].lower(), parts[1].strip().lstrip("*")
                safe_rel = PurePosixPath(rel.replace(chr(92), "/"))
                if (
                    not re.fullmatch(r"[0-9a-f]{64}", expected)
                    or safe_rel.is_absolute()
                    or PureWindowsPath(rel).is_absolute()
                    or ".." in safe_rel.parts
                    or (safe_rel.parts and ":" in safe_rel.parts[0])
                ):
                    result["errors"].append(f"unsafe or invalid manifest entry: {rel[:120]}")
                    continue
                candidates = [rel, manifest_prefix + rel]
                member = next((c for c in candidates if c in names), None)
                if not member:
                    result["errors"].append(f"missing {rel}")
                    continue
                digest = hashlib.sha256()
                with zf.open(member) as member_stream:
                    while True:
                        chunk = member_stream.read(DOWNLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        total_uncompressed_read += len(chunk)
                        if total_uncompressed_read > MAX_ARTIFACT_UNCOMPRESSED_BYTES:
                            result["errors"].append("artifact ZIP exceeds the 1 GiB uncompressed size limit while reading")
                            return result
                        digest.update(chunk)
                actual = digest.hexdigest().lower()
                result["checked"] += 1
                if actual != expected:
                    result["errors"].append(f"checksum mismatch {rel}")
            result["ok"] = result["checked"] > 0 and not result["errors"]
            return result
    except Exception as exc:
        result["errors"].append(str(exc))
        return result


def assert_artifact_integrity(verification: dict[str, dict[str, Any]]) -> None:
    """Fail the sync when any uploaded artifact does not pass its SHA-256 manifest."""
    failures = [
        f"{name}: {', '.join(details.get('errors') or ['verification failed'])}"
        for name, details in verification.items()
        if details.get("ok") is not True
    ]
    if failures:
        raise RuntimeError("Artifact integrity verification failed: " + "; ".join(failures[:10]))


def write_status(drive, root: Path, folder_id: str, run_id: str, status: str, extra: dict[str, Any] | None = None):
    name = f"sync-run-{run_id}.json"
    path = root / name
    payload = {"run_id": run_id, "status": status, "updated_at": now_iso()}
    if extra:
        payload.update(extra)
    write_json(path, payload)
    return upsert_file(drive, path, folder_id, name)


def main() -> int:
    token = require("GITHUB_TOKEN")
    repo = require("GITHUB_REPOSITORY")
    run_id = validate_run_id(require("GITHUB_RUN_ID"))
    drive_user = require("GDRIVE_USER_CREDENTIALS_JSON")
    folders = {
        "artifacts": validate_drive_folder_id(require("GDRIVE_ARTIFACTS_FOLDER_ID")),
        "logs": validate_drive_folder_id(require("GDRIVE_LOGS_FOLDER_ID")),
        "metadata": validate_drive_folder_id(require("GDRIVE_RUN_METADATA_FOLDER_ID")),
        "checksums": validate_drive_folder_id(require("GDRIVE_CHECKSUMS_FOLDER_ID")),
        "receipts": validate_drive_folder_id(require("GDRIVE_RECEIPTS_FOLDER_ID")),
        "pending": validate_drive_folder_id(require("GDRIVE_SYNC_PENDING_FOLDER_ID")),
        "completed": validate_drive_folder_id(require("GDRIVE_SYNC_COMPLETED_FOLDER_ID")),
        "failed": validate_drive_folder_id(require("GDRIVE_SYNC_FAILED_FOLDER_ID")),
    }

    session = github_session(token)
    drive = drive_client(drive_user)
    pending_name = f"sync-run-{run_id}.json"

    with tempfile.TemporaryDirectory(prefix="virtual-cloud-bridge-") as td:
        root = Path(td)
        write_status(drive, root, folders["pending"], run_id, "pending", {"repo": repo})
        uploaded: list[dict[str, Any]] = []
        artifact_names: list[str] = []
        verification: dict[str, Any] = {}
        try:
            run = get_json(session, f"{API}/repos/{repo}/actions/runs/{run_id}")
            job_items = get_all_items(session, f"{API}/repos/{repo}/actions/runs/{run_id}/jobs?per_page=100", "jobs")
            artifact_items = get_all_items(session, f"{API}/repos/{repo}/actions/runs/{run_id}/artifacts?per_page=100", "artifacts")
            jobs = {"total_count": len(job_items), "jobs": job_items}
            artifacts = {"total_count": len(artifact_items), "artifacts": artifact_items}

            run_meta = root / f"run-{run_id}.json"
            write_json(run_meta, {"run": run, "jobs": jobs})
            uploaded.append(upsert_file(drive, run_meta, folders["metadata"]))

            for artifact in artifacts.get("artifacts", []):
                artifact_id = artifact["id"]
                artifact_name = str(artifact.get("name") or f"artifact-{artifact_id}")
                artifact_names.append(artifact_name)
                local_stem = safe_artifact_file_stem(artifact_id, artifact_name)
                verification_key = artifact_name
                if verification_key in verification:
                    verification_key = f"{artifact_name} (id {artifact_id})"

                raw = download_bytes(session, f"{API}/repos/{repo}/actions/artifacts/{artifact_id}/zip")
                verification[verification_key] = verify_artifact_zip(raw)
                if verification[verification_key].get("ok") is not True:
                    continue

                # Never use the user-controlled GitHub artifact name as a local path.
                zip_path = root / f"{local_stem}.zip"
                zip_path.write_bytes(raw)
                uploaded.append(upsert_file(drive, zip_path, folders["artifacts"]))

                with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                    checksum_members = [m for m in zf.namelist() if m.endswith("SHA256SUMS.txt")]
                    if checksum_members:
                        checksum_path = root / f"{local_stem}-SHA256SUMS.txt"
                        checksum_path.write_bytes(zf.read(sorted(checksum_members)[0]))
                        uploaded.append(upsert_file(drive, checksum_path, folders["checksums"]))

            for job in jobs.get("jobs", []):
                job_id = job["id"]
                job_name = str(job.get("name", job_id)).replace("/", "-").replace("\\", "-")
                try:
                    log_bytes = download_bytes(session, f"{API}/repos/{repo}/actions/jobs/{job_id}/logs")
                except requests.HTTPError as exc:
                    # GitHub may not expose logs for a job that was skipped/cancelled before execution.
                    log_bytes = f"Job log unavailable: {exc}\n".encode("utf-8")
                log_path = root / f"job-{job_id}-{job_name}.log"
                log_path.write_bytes(log_bytes)
                uploaded.append(upsert_file(drive, log_path, folders["logs"]))

            assert_artifact_integrity(verification)

            receipt = {
                "ok": True,
                "repo": repo,
                "run_id": run_id,
                "source_conclusion": run.get("conclusion"),
                "source_status": run.get("status"),
                "artifact_names": artifact_names,
                "verification": verification,
                "uploaded": uploaded,
                "synced_at": now_iso(),
            }
            receipt_path = root / f"receipt-run-{run_id}.json"
            write_json(receipt_path, receipt)
            upsert_file(drive, receipt_path, folders["receipts"])
            write_status(drive, root, folders["completed"], run_id, "completed", {
                "repo": repo, "receipt": receipt, "artifact_count": len(artifact_names)
            })
            delete_named(drive, folders["pending"], pending_name)
            delete_named(drive, folders["failed"], pending_name)
            print(json.dumps(receipt, indent=2))
            return 0
        except Exception as exc:
            error = str(exc)
            failed_receipt = {
                "ok": False, "repo": repo, "run_id": run_id, "artifact_names": artifact_names,
                "verification": verification, "uploaded": uploaded, "error": error, "synced_at": now_iso(),
            }
            try:
                receipt_path = root / f"receipt-run-{run_id}.json"
                write_json(receipt_path, failed_receipt)
                upsert_file(drive, receipt_path, folders["receipts"])
                write_status(drive, root, folders["failed"], run_id, "failed", {"repo": repo, "error": error})
                delete_named(drive, folders["pending"], pending_name)
            except Exception as marker_exc:
                print(f"Could not write Drive failure receipt: {marker_exc}", file=sys.stderr)
            print(json.dumps(failed_receipt, indent=2), file=sys.stderr)
            raise


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        raise
