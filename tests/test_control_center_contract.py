import hashlib
import json
import threading
import time
import re
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import control_center


ROOT = Path(__file__).resolve().parents[1]


class BootstrapCommandContractTests(unittest.TestCase):
    def test_command_uses_only_supported_bootstrap_parameter(self):
        script = ROOT / "bootstrap-control-plane.ps1"
        command = control_center.build_bootstrap_command(script, "owner/control-plane")
        self.assertEqual(
            command,
            [
                "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(script), "-Repo", "owner/control-plane",
            ],
        )
        source = script.read_text(encoding="utf-8")
        match = re.search(r"(?s)param\((.*?)\n\)", source)
        self.assertIsNotNone(match, "Bootstrap script parameter block must exist")
        declared = set(re.findall(r"\$([A-Za-z_]\w*)", match.group(1)))
        passed = {command[i][1:] for i in range(command.index("-Repo"), len(command), 2) if command[i].startswith("-")}
        self.assertTrue(passed.issubset(declared))
        self.assertNotIn("-DriveUserCredentialsJsonPath", command)
        self.assertNotIn("-SkipSecrets", command)


class WindowsLauncherContractTests(unittest.TestCase):
    def test_dependency_install_failure_is_the_only_install_exit_path(self):
        launcher = (ROOT / "run-control-center.bat").read_text(encoding="utf-8").lower()
        self.assertNotIn("if errorlevel 1 pause & exit /b 1", launcher)
        self.assertIn("import requests, google.auth, google_auth_oauthlib, googleapiclient.discovery", launcher)
        self.assertIn("if errorlevel 1 (\n    pause\n    exit /b 1\n  )", launcher)

    def test_application_failure_is_returned_to_the_caller(self):
        launcher = (ROOT / "run-control-center.bat").read_text(encoding="utf-8").lower()
        self.assertIn("%py% control_center.py\nif errorlevel 1 (\n  pause\n  exit /b 1\n)", launcher)
        self.assertTrue(launcher.rstrip().endswith("exit /b 0"))


class SecretManagementDocumentationTests(unittest.TestCase):
    def test_docs_distinguish_safe_bootstrap_from_confirmed_multi_repo_secret_write(self):
        module_doc = (control_center.__doc__ or "").lower()
        self.assertIn("safe bootstrap never writes github secrets", module_doc)
        self.assertIn("multi_repo_token", module_doc)

        readme = " ".join((ROOT / "README.md").read_text(encoding="utf-8").lower().split())
        self.assertIn("safe bootstrap never creates or updates github secrets", readme)
        self.assertIn("explicit confirmation", readme)
        self.assertIn("multi_repo_token", readme)

    def test_command_display_redacts_all_github_field_values(self):
        rendered = control_center.CommandRunner.display_cmd([
            "gh", "workflow", "run", "deploy.yml",
            "-f", "token=secret-value",
            "-f", "environment=production",
            "-F", "payload={\"api_key\":\"another-secret\"}",
        ])
        self.assertNotIn("secret-value", rendered)
        self.assertNotIn("production", rendered)
        self.assertNotIn("another-secret", rendered)
        self.assertIn("token=<redacted>", rendered)
        self.assertIn("environment=<redacted>", rendered)
        self.assertIn("payload=<redacted>", rendered)



class RunnerWorkflowCredentialTests(unittest.TestCase):
    def test_checkout_does_not_persist_cross_repository_token(self):
        workflow = (ROOT / "virtual-cloud-runners.yml").read_text(encoding="utf-8")
        self.assertIn("persist-credentials: false", workflow)

    def test_missing_build_hook_fails_unless_noop_is_explicit(self):
        workflow = (ROOT / "virtual-cloud-runners.yml").read_text(encoding="utf-8")
        self.assertIn("allow_noop:", workflow)
        self.assertIn("default: false", workflow)
        self.assertIn("explicitly set allow_noop=true", workflow)
        self.assertIn("exit 1", workflow)
        self.assertIn("throw 'No project build hook was found.", workflow)


class RuntimeStatusFailureTests(unittest.TestCase):
    def test_jobs_api_failure_is_unknown_not_idle(self):
        instance = object.__new__(control_center.ControlCenter)
        responses = iter([(0, '[{"databaseId": 123}]'), (1, "API unavailable")])
        instance._run_quiet = lambda args: next(responses)
        self.assertEqual(instance._runtime_status("owner/repo"), ("Unknown", "Unknown"))


class BackgroundTaskGateTests(unittest.TestCase):
    def test_duplicate_task_is_coalesced_until_completion(self):
        gate = control_center.BackgroundTaskGate()
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        second_finished = threading.Event()

        def first_task():
            started.set()
            release.wait(2)
            finished.set()

        self.assertTrue(gate.start("health", first_task))
        self.assertTrue(started.wait(1))
        self.assertFalse(gate.start("health", lambda: None))
        self.assertTrue(gate.is_running("health"))
        release.set()
        self.assertTrue(finished.wait(1))
        deadline = time.monotonic() + 1
        while gate.is_running("health") and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(gate.is_running("health"))
        self.assertTrue(gate.start("health", second_finished.set))
        self.assertTrue(second_finished.wait(1))

    def test_different_task_keys_can_run_independently(self):
        gate = control_center.BackgroundTaskGate()
        first = threading.Event()
        second = threading.Event()
        self.assertTrue(gate.start("health", first.set))
        self.assertTrue(gate.start("runs", second.set))
        self.assertTrue(first.wait(1))
        self.assertTrue(second.wait(1))


class RunIdValidationTests(unittest.TestCase):
    def test_only_numeric_run_ids_are_valid(self):
        self.assertTrue(control_center.is_valid_github_run_id("123456"))
        self.assertTrue(control_center.is_valid_github_run_id(123456))
        self.assertFalse(control_center.is_valid_github_run_id("../123"))
        self.assertFalse(control_center.is_valid_github_run_id("123?x=1"))
        self.assertFalse(control_center.is_valid_github_run_id(True))
        self.assertFalse(control_center.is_valid_github_run_id(""))
        self.assertFalse(control_center.is_valid_github_run_id("١٢٣"))


class OAuthRedirectValidationTests(unittest.TestCase):
    def test_localhost_redirect_with_port_is_allowed(self):
        self.assertTrue(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback"))

    def test_ipv4_loopback_redirect_with_port_is_allowed(self):
        self.assertTrue(control_center.is_safe_local_redirect_uri("http://127.0.0.1:7357/oauth2callback"))

    def test_userinfo_host_confusion_is_rejected(self):
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765@attacker.example:80/oauth2callback"))

    def test_non_loopback_host_is_rejected(self):
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://attacker.example:8765/oauth2callback"))

    def test_https_and_missing_port_are_rejected(self):
        self.assertFalse(control_center.is_safe_local_redirect_uri("https://localhost:8765/oauth2callback"))
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost/oauth2callback"))

    def test_query_and_fragment_are_rejected(self):
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback?next=evil"))
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback#fragment"))
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback?"))
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback#"))

    def test_control_characters_are_rejected(self):
        self.assertFalse(control_center.is_safe_local_redirect_uri("http://localhost:8765/oauth2callback\r\n"))

    def test_oauth_error_is_html_escaped_and_bounded(self):
        rendered = control_center.escape_oauth_error_html("<script>alert(1)</script>")
        self.assertEqual(rendered, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertLessEqual(len(control_center.escape_oauth_error_html("x" * 5000)), 1000)


class OAuthRedirectBackslashTests(unittest.TestCase):
    def test_backslash_url_confusion_is_rejected(self):
        uri = "http://localhost:8765" + chr(92) + "@attacker.example/oauth2callback"
        self.assertFalse(control_center.is_safe_local_redirect_uri(uri))


class ArtifactDownloadPathTests(unittest.TestCase):
    def test_artifact_name_cannot_escape_download_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = control_center.build_artifact_download_path(base, "12345", "67890", "../../outside/evil")
            self.assertEqual(path.resolve().parent.parent, base.resolve())
            self.assertNotIn("..", path.parts)
            self.assertTrue(path.name.endswith("-67890"))

    def test_non_numeric_run_id_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "run ID"):
                control_center.build_artifact_download_path(Path(tmp), "../123", "67890", "bundle")


class AtomicSettingsPersistenceTests(unittest.TestCase):
    def test_atomic_write_replaces_file_with_complete_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            target.write_text('{"old": true}', encoding="utf-8")
            control_center.atomic_write_text(target, '{"new": true}')
            self.assertEqual(target.read_text(encoding="utf-8"), '{"new": true}')

    def test_failed_replace_preserves_previous_file_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            target.write_text('{"preserve": true}', encoding="utf-8")
            with patch("control_center.os.replace", side_effect=OSError("replace failed")):
                with self.assertRaisesRegex(OSError, "replace failed"):
                    control_center.atomic_write_text(target, '{"new": true}')
            self.assertEqual(target.read_text(encoding="utf-8"), '{"preserve": true}')
            self.assertEqual(list(Path(tmp).glob(".config.json.*.tmp")), [])

    def test_config_mapping_rejects_invalid_types_and_clamps_ranges(self):
        config = control_center.AppConfig.from_mapping({
            "repo": [],
            "auto_refresh": "false",
            "notifications": False,
            "refresh_seconds": 999999,
            "retention_days": -10,
            "download_dir": "",
        })
        self.assertEqual(config.repo, control_center.DEFAULT_REPO)
        self.assertFalse(control_center.is_valid_github_repo("owner/.."))
        self.assertFalse(control_center.is_valid_github_repo("../repository"))
        self.assertTrue(config.auto_refresh)
        self.assertFalse(config.notifications)
        self.assertEqual(config.refresh_seconds, 3600)
        self.assertEqual(config.retention_days, 1)
        self.assertEqual(config.download_dir, control_center.default_download_dir())

    def test_config_load_preserves_corrupt_source_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            original = "{invalid-json"
            target.write_text(original, encoding="utf-8")
            with patch.object(control_center, "CONFIG_PATH", target):
                loaded = control_center.AppConfig.load()
            self.assertEqual(loaded.repo, control_center.DEFAULT_REPO)
            self.assertEqual(target.read_text(encoding="utf-8"), original)

    def test_app_config_save_and_load_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            with patch.object(control_center, "CONFIG_PATH", target):
                control_center.AppConfig(repo="owner/repository", refresh_seconds=30).save()
                loaded = control_center.AppConfig.load()
            self.assertEqual(loaded.repo, "owner/repository")
            self.assertEqual(loaded.refresh_seconds, 30)

    def test_legacy_config_keeps_existing_project_and_drive_defaults(self):
        config = control_center.AppConfig.from_mapping({"repo": "owner/repository"})
        app = object.__new__(control_center.ControlCenter)
        app.config_data = config
        self.assertEqual(app.google_cloud_project_id(), control_center.DEFAULT_GOOGLE_CLOUD_PROJECT)
        self.assertEqual(app.drive_folder_id("root"), control_center.DRIVE_ROOT_ID)
        self.assertEqual(app.drive_folder_id("receipts"), control_center.DRIVE_RECEIPTS_ID)

    def test_project_and_folder_overrides_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            config = control_center.AppConfig.from_mapping({
                "google_cloud_project_id": "my-custom-project-123",
                "drive_folder_ids": {"root": "custom_root_folder_123", "receipts": "custom_receipts_123"},
            })
            with patch.object(control_center, "CONFIG_PATH", target):
                config.save()
                loaded = control_center.AppConfig.load()
            app = object.__new__(control_center.ControlCenter)
            app.config_data = loaded
            self.assertEqual(app.google_cloud_project_id(), "my-custom-project-123")
            self.assertEqual(app.drive_folder_id("root"), "custom_root_folder_123")
            self.assertEqual(app.drive_folder_id("receipts"), "custom_receipts_123")
            self.assertEqual(app.drive_folder_url("root"), "https://drive.google.com/drive/folders/custom_root_folder_123")

    def test_invalid_project_and_folder_overrides_are_ignored(self):
        config = control_center.AppConfig.from_mapping({
            "google_cloud_project_id": "INVALID PROJECT",
            "drive_folder_ids": {"root": "../escape", "unknown": "custom_folder_12345"},
        })
        self.assertEqual(config.google_cloud_project_id, "")
        self.assertEqual(config.drive_folder_ids, {})

    def test_project_and_folder_identifier_validation(self):
        self.assertTrue(control_center.is_valid_google_cloud_project_id("shift-calendar-engine"))
        self.assertFalse(control_center.is_valid_google_cloud_project_id("INVALID PROJECT"))
        self.assertFalse(control_center.is_valid_google_cloud_project_id("short"))
        self.assertTrue(control_center.is_valid_drive_folder_id("custom_folder_12345"))
        self.assertFalse(control_center.is_valid_drive_folder_id("../outside"))
        self.assertFalse(control_center.is_valid_drive_folder_id("short"))

    def test_oauth_import_accepts_the_configured_project(self):
        app = object.__new__(control_center.ControlCenter)
        app.config_data = control_center.AppConfig(google_cloud_project_id="my-custom-project-123")
        payload = {"installed": {"client_id": "client-id", "client_secret": "client-secret", "project_id": "my-custom-project-123"}}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "oauth.json"
            target = Path(tmp) / "imported.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            with patch.object(control_center, "OAUTH_CLIENT_PATH", target):
                imported = app._import_oauth_client_json(source)
            self.assertEqual(imported, target)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), payload)

    def test_oauth_import_rejects_client_without_project_id(self):
        app = object.__new__(control_center.ControlCenter)
        app.config_data = control_center.AppConfig(google_cloud_project_id="my-custom-project-123")
        payload = {"installed": {"client_id": "client-id", "client_secret": "client-secret"}}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "oauth.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not include a project_id"):
                app._import_oauth_client_json(source)

    def test_oauth_import_rejects_a_project_that_does_not_match_settings(self):
        app = object.__new__(control_center.ControlCenter)
        app.config_data = control_center.AppConfig(google_cloud_project_id="my-custom-project-123")
        payload = {"installed": {"client_id": "client-id", "client_secret": "client-secret", "project_id": "other-project-456"}}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "oauth.json"
            source.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "configured for"):
                app._import_oauth_client_json(source)


class OAuthProjectChangeTests(unittest.TestCase):
    class FakeVar:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    def make_app(self, oauth_path="old-oauth.json", credential_path="old-token.json", oauth_project="shift-calendar-engine"):
        app = object.__new__(control_center.ControlCenter)
        app.config_data = control_center.AppConfig(
            google_cloud_project_id="shift-calendar-engine",
            oauth_client_path=oauth_path,
            credential_path=credential_path,
        )
        app.oauth_client_var = self.FakeVar(oauth_path)
        app.cred_var = self.FakeVar(credential_path)
        app._oauth_project_id = lambda: oauth_project
        return app

    def test_project_change_detaches_mismatched_oauth_and_token_paths(self):
        app = self.make_app()
        changed = app._clear_oauth_state_for_project_change("shift-calendar-engine", "my-custom-project-123")
        self.assertTrue(changed)
        self.assertEqual(app.oauth_client_var.get(), "")
        self.assertEqual(app.cred_var.get(), "")
        self.assertEqual(app.config_data.oauth_client_path, "")
        self.assertEqual(app.config_data.credential_path, "")

    def test_project_change_preserves_only_matching_client_and_token(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            token = Path(tmp) / "token.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "new-client", "client_secret": "new-secret", "project_id": "my-custom-project-123"},
            }), encoding="utf-8")
            token.write_text(json.dumps({
                "client_id": "new-client", "client_secret": "new-secret", "refresh_token": "refresh",
            }), encoding="utf-8")
            app.oauth_client_var.set(str(client))
            app.cred_var.set(str(token))
            changed = app._clear_oauth_state_for_project_change("shift-calendar-engine", "my-custom-project-123")
        self.assertFalse(changed)
        self.assertEqual(app.oauth_client_var.get(), str(client))
        self.assertEqual(app.cred_var.get(), str(token))

    def test_project_change_clears_token_when_client_identity_differs(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            token = Path(tmp) / "token.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "new-client", "client_secret": "new-secret", "project_id": "my-custom-project-123"},
            }), encoding="utf-8")
            token.write_text(json.dumps({
                "client_id": "old-client", "client_secret": "old-secret", "refresh_token": "refresh",
            }), encoding="utf-8")
            app.oauth_client_var.set(str(client))
            app.cred_var.set(str(token))
            changed = app._clear_oauth_state_for_project_change("shift-calendar-engine", "my-custom-project-123")
        self.assertTrue(changed)
        self.assertEqual(app.oauth_client_var.get(), str(client))
        self.assertEqual(app.cred_var.get(), "")

    def test_unchanged_project_keeps_existing_oauth_state(self):
        app = self.make_app()
        changed = app._clear_oauth_state_for_project_change("shift-calendar-engine", "shift-calendar-engine")
        self.assertFalse(changed)
        self.assertEqual(app.oauth_client_var.get(), "old-oauth.json")
        self.assertEqual(app.cred_var.get(), "old-token.json")

    def test_project_change_without_existing_oauth_state_needs_no_reset(self):
        app = self.make_app(oauth_path="", credential_path="", oauth_project="")
        changed = app._clear_oauth_state_for_project_change("shift-calendar-engine", "my-custom-project-123")
        self.assertFalse(changed)
        self.assertEqual(app.config_data.oauth_client_path, "")
        self.assertEqual(app.config_data.credential_path, "")


class DrivePaginationTests(unittest.TestCase):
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
                return DrivePaginationTests.FakeRequest({
                    "files": [{"id": "1"}],
                    "nextPageToken": "next",
                })
            return DrivePaginationTests.FakeRequest({"files": [{"id": "2"}]})

    class FakeDrive:
        def __init__(self):
            self.file_api = DrivePaginationTests.FakeFiles()

        def files(self):
            return self.file_api

    def test_unbounded_drive_list_reads_all_pages(self):
        instance = object.__new__(control_center.ControlCenter)
        instance._drive_service = DrivePaginationTests.FakeDrive
        drive = DrivePaginationTests.FakeDrive()
        instance._drive_service = lambda: drive
        result = instance._drive_list("folder-id", None)
        self.assertEqual([item["id"] for item in result], ["1", "2"])
        self.assertEqual(len(drive.file_api.calls), 2)
        self.assertEqual(drive.file_api.calls[0]["pageSize"], 1000)


class DriveCleanupResultTests(unittest.TestCase):
    class FakeDelete:
        def __init__(self, file_id, failed_ids):
            self.file_id = file_id
            self.failed_ids = failed_ids

        def execute(self):
            if self.file_id in self.failed_ids:
                raise PermissionError("denied")

    class FakeDrive:
        def __init__(self, failed_ids=()):
            self.failed_ids = set(failed_ids)
            self.deleted_ids = []

        def files(self):
            return self

        def delete(self, fileId):
            self.deleted_ids.append(fileId)
            return DriveCleanupResultTests.FakeDelete(fileId, self.failed_ids)

    def test_cleanup_reports_partial_failures(self):
        drive = self.FakeDrive(failed_ids={"2"})
        candidates = [("logs", {"id": "1"}), ("logs", {"id": "2"})]
        removed, failed, first_error = control_center.delete_drive_candidates(drive, candidates)
        self.assertEqual((removed, failed, first_error), (1, 1, "PermissionError"))

    def test_cleanup_empty_list_is_successful_noop(self):
        removed, failed, first_error = control_center.delete_drive_candidates(self.FakeDrive(), [])
        self.assertEqual((removed, failed, first_error), (0, 0, None))

    def test_cleanup_deletes_each_file_id_once_when_folders_overlap(self):
        drive = self.FakeDrive()
        candidates = [
            ("artifacts", {"id": "same-file"}),
            ("logs", {"id": "same-file"}),
            ("metadata", {"id": "other-file"}),
        ]
        removed, failed, first_error = control_center.delete_drive_candidates(drive, candidates)
        self.assertEqual((removed, failed, first_error), (2, 0, None))
        self.assertEqual(drive.deleted_ids, ["same-file", "other-file"])

    def test_cleanup_candidate_requires_a_file_id(self):
        with self.assertRaisesRegex(ValueError, "missing a file ID"):
            control_center.deduplicate_drive_candidates([("logs", {"name": "missing-id"})])


class ArtifactDirectoryVerificationTests(unittest.TestCase):
    def test_valid_manifest_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            payload = b"artifact payload"
            (root / "artifact.bin").write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            (root / "SHA256SUMS.txt").write_text(f"{digest}  artifact.bin\n", encoding="utf-8")
            ok, detail = control_center.ControlCenter._verify_directory(root)
            self.assertTrue(ok, detail)
            self.assertIn("Verified 1 files", detail)

    def test_parent_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "artifact"
            root.mkdir()
            outside = Path(tmp) / "outside.txt"
            outside.write_text("must not be read", encoding="utf-8")
            digest = hashlib.sha256(b"must not be read").hexdigest()
            (root / "SHA256SUMS.txt").write_text(f"{digest}  ../outside.txt\n", encoding="utf-8")
            ok, detail = control_center.ControlCenter._verify_directory(root)
            self.assertFalse(ok)
            self.assertIn("unsafe or invalid", detail)

    def test_malformed_digest_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "artifact.bin").write_bytes(b"x")
            (root / "SHA256SUMS.txt").write_text("not-a-digest  artifact.bin\n", encoding="utf-8")
            ok, detail = control_center.ControlCenter._verify_directory(root)
            self.assertFalse(ok)
            self.assertIn("unsafe or invalid", detail)


class ImportedProjectOAuthSafetyTests(unittest.TestCase):
    class FakeVar:
        def __init__(self, value):
            self.value = value

        def get(self):
            return self.value

        def set(self, value):
            self.value = value

    def make_app(self, oauth_path="old-oauth.json", credential_path="old-token.json", oauth_project="shift-calendar-engine"):
        app = object.__new__(control_center.ControlCenter)
        app.config_data = control_center.AppConfig(
            google_cloud_project_id="shift-calendar-engine",
            oauth_client_path=oauth_path,
            credential_path=credential_path,
        )
        app.oauth_client_var = self.FakeVar(oauth_path)
        app.cred_var = self.FakeVar(credential_path)
        app._oauth_project_id = lambda: oauth_project
        app.audit = lambda *args, **kwargs: None
        return app

    def test_imported_project_change_detaches_old_oauth_and_token_paths(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "my-custom-project-123",
                "drive_folder_ids": {"root": "custom_root_folder_123"},
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showwarning") as warning,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.google_cloud_project_id, "my-custom-project-123")
        self.assertEqual(app.config_data.oauth_client_path, "")
        self.assertEqual(app.config_data.credential_path, "")
        self.assertEqual(app.oauth_client_var.get(), "")
        self.assertEqual(app.cred_var.get(), "")
        warning.assert_called_once()

    def test_invalid_imported_folder_id_does_not_clear_oauth_state(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "my-custom-project-123",
                "drive_folder_ids": {"root": "../invalid"},
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch("control_center.messagebox.showerror") as error,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.google_cloud_project_id, "shift-calendar-engine")
        self.assertEqual(app.oauth_client_var.get(), "old-oauth.json")
        self.assertEqual(app.cred_var.get(), "old-token.json")
        error.assert_called_once()

    def test_import_without_active_oauth_still_rejects_stale_imported_client(self):
        app = self.make_app(oauth_path="", credential_path="", oauth_project="")
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "id", "client_secret": "secret", "project_id": "old-project-123"},
            }), encoding="utf-8")
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "my-custom-project-123",
                "oauth_client_path": str(client),
                "credential_path": "old-token.json",
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showwarning") as warning,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.oauth_client_path, "")
        self.assertEqual(app.config_data.credential_path, "")
        self.assertEqual(app.oauth_client_var.get(), "")
        self.assertEqual(app.cred_var.get(), "")
        warning.assert_called_once()

    def test_import_keeps_matching_client_but_always_clears_old_project_token(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "id", "client_secret": "secret", "project_id": "my-custom-project-123"},
            }), encoding="utf-8")
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "my-custom-project-123",
                "oauth_client_path": str(client),
                "credential_path": "old-token.json",
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showwarning") as warning,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.oauth_client_path, str(client))
        self.assertEqual(app.config_data.credential_path, "")
        self.assertEqual(app.oauth_client_var.get(), str(client))
        self.assertEqual(app.cred_var.get(), "")
        warning.assert_called_once()

    def test_import_same_project_rejects_client_from_another_project(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "foreign-client", "client_secret": "secret", "project_id": "foreign-project-999"},
            }), encoding="utf-8")
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "shift-calendar-engine",
                "oauth_client_path": str(client),
                "credential_path": "foreign-token.json",
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showwarning") as warning,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.oauth_client_path, "")
        self.assertEqual(app.config_data.credential_path, "")
        self.assertEqual(app.oauth_client_var.get(), "")
        self.assertEqual(app.cred_var.get(), "")
        warning.assert_called_once()

    def test_import_same_project_rejects_token_bound_to_another_client(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            token = Path(tmp) / "token.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "selected-client", "client_secret": "selected-secret", "project_id": "shift-calendar-engine"},
            }), encoding="utf-8")
            token.write_text(json.dumps({
                "client_id": "stale-client", "client_secret": "stale-secret", "refresh_token": "refresh",
            }), encoding="utf-8")
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "shift-calendar-engine",
                "oauth_client_path": str(client),
                "credential_path": str(token),
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showwarning") as warning,
            ):
                app.import_settings()
        self.assertEqual(app.config_data.oauth_client_path, str(client))
        self.assertEqual(app.config_data.credential_path, "")
        self.assertEqual(app.oauth_client_var.get(), str(client))
        self.assertEqual(app.cred_var.get(), "")
        warning.assert_called_once()

    def test_import_same_project_keeps_matching_client_and_token(self):
        app = self.make_app()
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            token = Path(tmp) / "token.json"
            client.write_text(json.dumps({
                "installed": {"client_id": "selected-client", "client_secret": "selected-secret", "project_id": "shift-calendar-engine"},
            }), encoding="utf-8")
            token.write_text(json.dumps({
                "client_id": "selected-client", "client_secret": "selected-secret", "refresh_token": "refresh",
            }), encoding="utf-8")
            source = Path(tmp) / "settings.json"
            source.write_text(json.dumps({
                "google_cloud_project_id": "shift-calendar-engine",
                "oauth_client_path": str(client),
                "credential_path": str(token),
            }), encoding="utf-8")
            with (
                patch("control_center.filedialog.askopenfilename", return_value=str(source)),
                patch.object(control_center.AppConfig, "save"),
                patch("control_center.messagebox.showinfo"),
            ):
                app.import_settings()
        self.assertEqual(app.config_data.oauth_client_path, str(client))
        self.assertEqual(app.config_data.credential_path, str(token))
        self.assertEqual(app.oauth_client_var.get(), str(client))
        self.assertEqual(app.cred_var.get(), str(token))

    def test_oauth_client_readiness_requires_matching_project(self):
        app = self.make_app(oauth_path="", credential_path="")
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            client.write_text(json.dumps({
                "installed": {
                    "client_id": "selected-client",
                    "client_secret": "selected-secret",
                    "project_id": "shift-calendar-engine",
                },
            }), encoding="utf-8")
            app.oauth_client_var.set(str(client))
            self.assertTrue(app._oauth_client_ready())
            client.write_text(json.dumps({
                "installed": {
                    "client_id": "foreign-client",
                    "client_secret": "foreign-secret",
                    "project_id": "foreign-project-999",
                },
            }), encoding="utf-8")
            self.assertFalse(app._oauth_client_ready())

    def test_drive_oauth_readiness_requires_matching_project_and_client(self):
        app = self.make_app(oauth_path="", credential_path="")
        with tempfile.TemporaryDirectory() as tmp:
            client = Path(tmp) / "oauth.json"
            token = Path(tmp) / "token.json"
            client.write_text(json.dumps({
                "installed": {
                    "client_id": "selected-client",
                    "client_secret": "selected-secret",
                    "project_id": "shift-calendar-engine",
                },
            }), encoding="utf-8")
            token.write_text(json.dumps({
                "client_id": "selected-client",
                "client_secret": "selected-secret",
                "refresh_token": "refresh",
            }), encoding="utf-8")
            app.oauth_client_var.set(str(client))
            app.cred_var.set(str(token))
            self.assertTrue(app._drive_oauth_ready())
            token.write_text(json.dumps({
                "client_id": "foreign-client",
                "client_secret": "foreign-secret",
                "refresh_token": "refresh",
            }), encoding="utf-8")
            self.assertFalse(app._drive_oauth_ready())

    def test_folder_override_validation_rejects_invalid_values_before_application(self):
        with self.assertRaisesRegex(ValueError, "Invalid Google Drive folder ID"):
            control_center.validated_drive_folder_overrides({
                "root": "valid_folder_id_123",
                "receipts": "../invalid",
            })
        self.assertEqual(
            control_center.validated_drive_folder_overrides({
                "root": "valid_folder_id_123",
                "receipts": control_center.DEFAULT_DRIVE_FOLDER_IDS["receipts"],
            }),
            {"root": "valid_folder_id_123"},
        )


if __name__ == "__main__":
    unittest.main()
