import hashlib
import io
import unittest
import zipfile
from unittest.mock import patch

from bridge_worker import (
    assert_artifact_integrity,
    download_bytes,
    find_named_files,
    get_all_items,
    is_github_api_url,
    safe_artifact_file_stem,
    validate_drive_folder_id,
    validate_run_id,
    verify_artifact_zip,
)


def make_artifact_zip(content=b"payload", manifest_name="SHA256SUMS.txt", manifest_line=None):
    digest = hashlib.sha256(content).hexdigest()
    if manifest_line is None:
        manifest_line = f"{digest}  artifact.txt\n"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("artifact.txt", content)
        if manifest_name:
            archive.writestr(manifest_name, manifest_line)
    return stream.getvalue()


class RunIdValidationTests(unittest.TestCase):
    def test_ascii_numeric_run_id_is_accepted(self):
        self.assertEqual(validate_run_id("123456"), "123456")

    def test_invalid_run_ids_are_rejected(self):
        for value in ("", "../123", "123?x=1", "١٢٣", " 123 "):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "ASCII digits"):
                    validate_run_id(value)


class ArtifactFilenameSafetyTests(unittest.TestCase):
    def test_path_traversal_and_separators_are_reduced_to_safe_names(self):
        for name in ("../../outside", r"..\\..\\outside", r"..\..\outside", "/tmp/escape", "nested/name"):
            with self.subTest(name=name):
                stem = safe_artifact_file_stem(42, name)
                self.assertNotIn("/", stem)
                self.assertNotIn("\\", stem)
                self.assertNotIn(":", stem)
                self.assertTrue(stem.endswith("-42"))

    def test_empty_and_dot_names_use_safe_fallback(self):
        self.assertEqual(safe_artifact_file_stem(7, ".."), "artifact-7")
        self.assertEqual(safe_artifact_file_stem(8, ""), "artifact-8")

    def test_artifact_ids_must_be_ascii_digits(self):
        for artifact_id in ("../7", "٧", "", None):
            with self.subTest(artifact_id=artifact_id):
                with self.assertRaisesRegex(ValueError, "ASCII digits"):
                    safe_artifact_file_stem(artifact_id, "bundle")

    def test_artifact_id_keeps_sanitized_names_unique(self):
        self.assertNotEqual(
            safe_artifact_file_stem(1, "bundle"),
            safe_artifact_file_stem(2, "bundle"),
        )


class DriveFilePaginationTests(unittest.TestCase):
    class FakeRequest:
        def __init__(self, response):
            self.response = response

        def execute(self):
            return self.response

    class FakeFiles:
        def __init__(self):
            self.calls = []

        def list(self, **kwargs):
            self.calls.append(kwargs)
            if kwargs.get("pageToken") is None:
                return DriveFilePaginationTests.FakeRequest({
                    "files": [{"id": "first", "name": "receipt.json"}],
                    "nextPageToken": "next-page",
                })
            return DriveFilePaginationTests.FakeRequest({
                "files": [{"id": "second", "name": "receipt.json"}],
            })

    class FakeDrive:
        def __init__(self):
            self.file_api = DriveFilePaginationTests.FakeFiles()

        def files(self):
            return self.file_api

    def test_find_named_files_reads_all_pages(self):
        drive = self.FakeDrive()
        result = find_named_files(drive, "folder_id_123", "receipt.json")
        self.assertEqual([item["id"] for item in result], ["first", "second"])
        self.assertEqual(len(drive.file_api.calls), 2)
        self.assertEqual(drive.file_api.calls[0]["pageSize"], 1000)
        self.assertEqual(drive.file_api.calls[1]["pageToken"], "next-page")

    def test_find_named_files_rejects_invalid_folder_id_before_request(self):
        drive = self.FakeDrive()
        with self.assertRaisesRegex(ValueError, "Google Drive folder ID"):
            find_named_files(drive, "../escape", "receipt.json")
        self.assertEqual(drive.file_api.calls, [])

    def test_find_named_files_enforces_page_limit(self):
        drive = self.FakeDrive()
        with patch("bridge_worker.MAX_DRIVE_PAGES", 1):
            with self.assertRaisesRegex(RuntimeError, "exceeded 1 pages"):
                find_named_files(drive, "folder_id_123", "receipt.json")
        self.assertEqual(len(drive.file_api.calls), 1)

    def test_find_named_files_rejects_repeated_page_token(self):
        class RepeatingFiles:
            def list(self, **kwargs):
                return DriveFilePaginationTests.FakeRequest({
                    "files": [],
                    "nextPageToken": "same-token",
                })

        class RepeatingDrive:
            def files(self):
                return RepeatingFiles()

        with self.assertRaisesRegex(RuntimeError, "repeated page token"):
            find_named_files(RepeatingDrive(), "folder_id_123", "receipt.json")


class DriveFolderIdValidationTests(unittest.TestCase):
    def test_valid_folder_id_is_returned_unchanged(self):
        value = "A1_b2-C3_d4"
        self.assertEqual(validate_drive_folder_id(value), value)

    def test_invalid_folder_ids_are_rejected(self):
        for value in ("", "../escape", "short", "folder id 123", "a" * 201, None):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "Google Drive folder ID"):
                    validate_drive_folder_id(value)


class GitHubListPaginationTests(unittest.TestCase):
    class FakeResponse:
        def __init__(self, payload, next_url=None):
            self.payload = payload
            self.links = {"next": {"url": next_url}} if next_url else {}
            self.closed = False

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

        def close(self):
            self.closed = True

    class FakeSession:
        def __init__(self, responses):
            self.responses = responses
            self.urls = []

        def get(self, url, timeout):
            self.urls.append(url)
            return self.responses[url]

    def test_github_api_url_requires_exact_https_origin(self):
        self.assertTrue(is_github_api_url("https://api.github.com/repos/example/repo"))
        for url in (
            "http://api.github.com/repos/example/repo",
            "https://api.github.com.evil.example/repos/example/repo",
            "https://api.github.com@evil.example/repos/example/repo",
            "https://evil.example/repos/example/repo",
        ):
            with self.subTest(url=url):
                self.assertFalse(is_github_api_url(url))

    def test_get_all_items_follows_next_page(self):
        first = "https://api.github.com/repos/example/repo/actions/runs/1/artifacts?per_page=100"
        second = "https://api.github.com/repos/example/repo/actions/runs/1/artifacts?per_page=100&page=2"
        first_response = self.FakeResponse({"artifacts": [{"id": 1}]}, second)
        second_response = self.FakeResponse({"artifacts": [{"id": 2}]})
        session = self.FakeSession({first: first_response, second: second_response})
        result = get_all_items(session, first, "artifacts")
        self.assertEqual([item["id"] for item in result], [1, 2])
        self.assertEqual(session.urls, [first, second])
        self.assertTrue(first_response.closed)
        self.assertTrue(second_response.closed)

    def test_get_all_items_rejects_external_pagination_link(self):
        first = "https://api.github.com/repos/example/repo/actions/runs/1/jobs?per_page=100"
        response = self.FakeResponse({"jobs": []}, "https://evil.example/steal")
        session = self.FakeSession({first: response})
        with self.assertRaisesRegex(RuntimeError, "api.github.com"):
            get_all_items(session, first, "jobs")
        self.assertTrue(response.closed)

    def test_get_all_items_rejects_non_list_response_field(self):
        first = "https://api.github.com/repos/example/repo/actions/runs/1/jobs?per_page=100"
        response = self.FakeResponse({"jobs": None})
        session = self.FakeSession({first: response})
        with self.assertRaisesRegex(RuntimeError, "must be a list"):
            get_all_items(session, first, "jobs")
        self.assertTrue(response.closed)

    def test_get_all_items_rejects_repeated_pagination_url(self):
        first = "https://api.github.com/repos/example/repo/actions/runs/1/jobs?per_page=100"
        response = self.FakeResponse({"jobs": []}, first)
        session = self.FakeSession({first: response})
        with self.assertRaisesRegex(RuntimeError, "repeated URL"):
            get_all_items(session, first, "jobs")
        self.assertEqual(session.urls, [first])
        self.assertTrue(response.closed)

    def test_get_all_items_enforces_page_limit(self):
        first = "https://api.github.com/repos/example/repo/actions/runs/1/jobs?per_page=100"
        second = "https://api.github.com/repos/example/repo/actions/runs/1/jobs?per_page=100&page=2"
        response = self.FakeResponse({"jobs": []}, second)
        session = self.FakeSession({first: response, second: self.FakeResponse({"jobs": []})})
        with patch("bridge_worker.MAX_GITHUB_API_PAGES", 1):
            with self.assertRaisesRegex(RuntimeError, "exceeded 1 pages"):
                get_all_items(session, first, "jobs")
        self.assertEqual(session.urls, [first])
        self.assertTrue(response.closed)

    def test_get_all_items_rejects_external_initial_url(self):
        session = self.FakeSession({})
        with self.assertRaisesRegex(RuntimeError, "api.github.com"):
            get_all_items(session, "https://evil.example/steal", "jobs")
        self.assertEqual(session.urls, [])


class DownloadBytesTests(unittest.TestCase):
    class FakeResponse:
        def __init__(self, chunks, headers=None):
            self.chunks = chunks
            self.headers = headers or {}
            self.closed = False

        def raise_for_status(self):
            return None

        def iter_content(self, chunk_size):
            self.chunk_size = chunk_size
            yield from self.chunks

        def close(self):
            self.closed = True

    class FakeSession:
        def __init__(self, response):
            self.response = response
            self.kwargs = None

        def get(self, url, **kwargs):
            self.kwargs = kwargs
            return self.response

    def test_download_rejects_oversized_content_length(self):
        response = self.FakeResponse([], {"Content-Length": "6"})
        session = self.FakeSession(response)
        with patch("bridge_worker.MAX_DOWNLOAD_BYTES", 5):
            with self.assertRaisesRegex(RuntimeError, "512 MiB response limit"):
                download_bytes(session, "https://example.invalid/artifact.zip")
        self.assertTrue(response.closed)
        self.assertTrue(session.kwargs["stream"])

    def test_download_rejects_stream_that_exceeds_limit(self):
        response = self.FakeResponse([b"1234", b"56"])
        session = self.FakeSession(response)
        with patch("bridge_worker.MAX_DOWNLOAD_BYTES", 5):
            with self.assertRaisesRegex(RuntimeError, "512 MiB response limit"):
                download_bytes(session, "https://example.invalid/artifact.zip")
        self.assertTrue(response.closed)

    def test_download_returns_bounded_stream(self):
        response = self.FakeResponse([b"ab", b"cd"])
        session = self.FakeSession(response)
        with patch("bridge_worker.MAX_DOWNLOAD_BYTES", 4):
            self.assertEqual(download_bytes(session, "https://example.invalid/log.txt"), b"abcd")
        self.assertTrue(response.closed)
        self.assertEqual(session.kwargs["timeout"], 180)


class VerifyArtifactZipTests(unittest.TestCase):
    def test_uncompressed_archive_size_limit_is_enforced(self):
        with patch("bridge_worker.MAX_ARTIFACT_UNCOMPRESSED_BYTES", 1):
            result = verify_artifact_zip(make_artifact_zip())
        self.assertFalse(result["ok"])
        self.assertIn("artifact ZIP exceeds the 1 GiB uncompressed size limit", result["errors"])

    def test_archive_member_count_limit_is_enforced(self):
        with patch("bridge_worker.MAX_ARTIFACT_MEMBERS", 1):
            result = verify_artifact_zip(make_artifact_zip())
        self.assertFalse(result["ok"])
        self.assertIn("artifact ZIP contains more than 1 members", result["errors"])

    def test_manifest_size_limit_is_enforced(self):
        with patch("bridge_worker.MAX_CHECKSUM_MANIFEST_BYTES", 1):
            result = verify_artifact_zip(make_artifact_zip())
        self.assertFalse(result["ok"])
        self.assertIn("SHA256SUMS.txt exceeds the 4 MiB manifest limit", result["errors"])

    def test_valid_manifest_passes(self):
        result = verify_artifact_zip(make_artifact_zip())
        self.assertTrue(result["ok"])
        self.assertEqual(result["checked"], 1)
        self.assertEqual(result["errors"], [])

    def test_checksum_mismatch_fails(self):
        result = verify_artifact_zip(make_artifact_zip(manifest_line=f"{'0' * 64}  artifact.txt\n"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("checksum mismatch" in error for error in result["errors"]))

    def test_missing_manifest_fails(self):
        result = verify_artifact_zip(make_artifact_zip(manifest_name=""))
        self.assertFalse(result["ok"])
        self.assertIn("SHA256SUMS.txt missing", result["errors"])

    def test_multiple_manifests_fail_closed(self):
        content = b"payload"
        digest = hashlib.sha256(content).hexdigest()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("artifact.txt", content)
            archive.writestr("SHA256SUMS.txt", f"{digest}  artifact.txt" + chr(10))
            archive.writestr("nested/SHA256SUMS.txt", f"{digest}  artifact.txt" + chr(10))
        result = verify_artifact_zip(stream.getvalue())
        self.assertFalse(result["ok"])
        self.assertIn("multiple SHA256SUMS.txt manifests", result["errors"])

    def test_duplicate_zip_member_names_fail_closed(self):
        content = b"payload"
        digest = hashlib.sha256(content).hexdigest()
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("artifact.txt", content)
            with self.assertWarns(UserWarning):
                archive.writestr("artifact.txt", content)
            archive.writestr("SHA256SUMS.txt", f"{digest}  artifact.txt" + chr(10))
        result = verify_artifact_zip(stream.getvalue())
        self.assertFalse(result["ok"])
        self.assertIn("duplicate ZIP member names", result["errors"])

    def test_malformed_digest_fails(self):
        result = verify_artifact_zip(make_artifact_zip(manifest_line="not-a-hash  artifact.txt\n"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("unsafe or invalid" in error for error in result["errors"]))

    def test_parent_traversal_manifest_path_fails(self):
        result = verify_artifact_zip(make_artifact_zip(manifest_line=f"{hashlib.sha256(b'x').hexdigest()}  ../outside.txt\n"))
        self.assertFalse(result["ok"])
        self.assertTrue(any("unsafe or invalid" in error for error in result["errors"]))


class ArtifactIntegrityGateTests(unittest.TestCase):
    def test_failed_artifact_prevents_success_receipt(self):
        with self.assertRaisesRegex(RuntimeError, "Artifact integrity verification failed"):
            assert_artifact_integrity({"bundle": {"ok": False, "errors": ["checksum mismatch"]}})

    def test_empty_artifact_set_is_allowed(self):
        assert_artifact_integrity({})


if __name__ == "__main__":
    unittest.main()
