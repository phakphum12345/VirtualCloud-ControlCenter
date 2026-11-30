# Project Documentation — Virtual Cloud Control Center

**Documentation status:** Baseline documentation complete; implementation follow-ups tracked separately  
**Applies to:** the Virtual Cloud Control Center source package and repositories provisioned from it  
**Status convention:** repository-specific branch, commit, PR, CI, and deployment facts must be recorded in that repository's own audit record; they are not portable between source and target repositories.

This page is the navigation and truth-source guide for the project documentation. It separates implemented behavior, CI-verified behavior, pending pull requests, live integration evidence, and owner-only actions. A merged source change or successful CI run does not prove that Google OAuth, Drive, runner dispatch, or the interactive desktop application works in a real user environment.

## 1. Document map

| Document | Purpose | Authority |
|---|---|---|
| [README](../README.md) | Repository overview, high-level workflow, setup prerequisites and safety boundary | User entry point |
| [Control Center guide](../CONTROL_CENTER_README.md) | Desktop installation, Google authorization, features and operational steps | User operation guide |
| [Audit report](../AUDIT_REPORT.md) | Source repository: chronological evidence log. Bootstrap targets: initialized from the neutral `docs/AUDIT_REPORT_TEMPLATE.md` and then maintained with target-specific evidence | Evidence and audit record |
| This document | Navigation, terminology, lifecycle and status interpretation | Documentation index |

When two documents disagree, prefer the newest dated, exact-commit evidence in AUDIT_REPORT.md for repository/CI status; prefer the implementation and tests at the named commit for technical behavior. Historical release notes must not be presented as current-head validation.

## 2. What the system does

Virtual Cloud Control Center is a Windows desktop control application for a GitHub Actions-based Windows/macOS execution plane with Google Drive artifact storage.

Conceptual flow:

`Control Center → GitHub Actions dispatch → Windows/macOS runner → build output/logs/metadata/checksums → Drive Sync → receipt and history`

Main components in the source package (Bootstrap may place these at different paths in a generated target repository):

- `control_center.py`: Tkinter desktop application at the repository root, including configuration, GitHub/Drive integrations, monitoring and user workflows.
- `bridge_worker.py`: artifact/log retrieval, validation, checksum processing, Drive upload and sync receipt handling at the repository root.
- `bootstrap-control-plane.ps1`: safe Bootstrap planning and target-repository validation at the repository root. The documented safe path is plan-only; do not infer that it provisions infrastructure.
- `virtual-cloud-runners.yml`: manual Windows/macOS runner dispatch template at the repository root.
- `virtual-cloud-drive-sync.yml`: post-run synchronization and manual retry template at the repository root.
- `build-control-center.yml`: manual Windows executable workflow template at the repository root; Bootstrap maps it into the target repository's `.github/workflows/` directory.
- `run-control-center.bat`: Windows source launcher at the repository root.
- `build-control-center.ps1`: local executable build script at the repository root.
- `tests/`: Python contract/unit tests and PowerShell static/parse audits.

The repository contains source templates at the repository root: `virtual-cloud-runners.yml`, `virtual-cloud-drive-sync.yml`, and `build-control-center.yml`. Bootstrap copies/publishes templates into the target repository's `.github/workflows/` directory; that target path is not the source path in this repository. Their presence does not mean a target repository has been provisioned or that a live runner is available.

## 3. Prerequisites and installation

The supported primary user environment is Windows desktop. The repository has CI evidence for building a Windows executable; that is not equivalent to a successful interactive launch on every machine.

Expected tools for source-mode operation include:

- Windows 10/11 desktop session.
- Git.
- GitHub CLI (`gh`) authenticated to an account with the required repository access.
- Python compatible with the dependencies declared in `requirements.txt`.
- Network access to GitHub and Google authorization/Drive endpoints.

Source launch: run `run-control-center.bat` from the repository directory. Packaged launch: use the generated `VirtualCloudControlCenter.exe` artifact when available. Build instructions are in `build-control-center.ps1`. The repository-quality workflow invokes this script and its exact-head CI run is the authoritative automated EXE-build evidence for that workflow run. The root-level `build-control-center.yml` is a template for the provisioned target repository, not a workflow intended to run directly from this source repository: Bootstrap maps it to `.github/workflows/build-control-center.yml` and maps `control_center.py` to `app/control_center.py`, plus `requirements.txt` and supporting scripts to `tools/virtual-cloud/`. Its referenced paths are therefore consistent with the generated target layout. The target-repository workflow still requires a separate exact-head run before it can be called operationally verified.

Do not assume the launcher, installed dependencies, executable, or GUI has been verified on a particular workstation merely because CI completed. Record the machine, Python version, command, result, and relevant log when performing a desktop smoke test.

## 4. Google Cloud and Drive authorization

The user must own and explicitly approve Google Cloud project selection, Drive API enablement, OAuth consent, and access to the target Drive folder.

Documented authorization sequence:

1. Select the Google Cloud project intended for this installation.
2. Enable Google Drive API for that project.
3. Create an OAuth client (Desktop is recommended; Web requires a localhost redirect URI supported by the app).
4. Import the downloaded OAuth client JSON through the application.
5. Complete the browser consent flow.
6. Refresh health status and verify a real Drive API request succeeds.
7. Use a disposable/non-production Drive folder for end-to-end tests.

Opening the Cloud Console or consent page is not proof that API enablement or authorization succeeded. A Ready state must be backed by a successful API request.

OAuth client JSON and generated user credentials are private. Keep them in the application's private local data directory; do not commit them, paste them into chat, or place them in documentation. Never include token values, private keys, or credential JSON in issue/PR comments or logs.

### Per-user Google Cloud and Drive configuration

The current source release supports optional per-user Google Cloud project IDs and Drive folder-ID overrides while retaining historical defaults when an override is blank or absent. The OAuth Client JSON must include a project_id matching the effective project. A refresh-token file is accepted only when its client_id and client_secret match the selected OAuth client and the client belongs to the effective project. Project changes detach stale or unverified credential paths; settings import requires fresh authorization when switching projects. Runtime Drive readiness and Drive service creation repeat the identity check before API use. Older installed packages may differ, so verify the exact installed version before relying on these controls.

## 5. GitHub Actions secrets and privilege boundaries

The safe Bootstrap workflow is plan-only by default. It must not be described as creating repositories, publishing workflows, pushing commits, or writing secrets.

Drive Actions secrets are configured separately by an authorized repository administrator in GitHub repository Settings → Secrets and variables → Actions. The documented names are:

- `GDRIVE_USER_CREDENTIALS_JSON`
- `GDRIVE_ARTIFACTS_FOLDER_ID`
- `GDRIVE_LOGS_FOLDER_ID`
- `GDRIVE_RUN_METADATA_FOLDER_ID`
- `GDRIVE_CHECKSUMS_FOLDER_ID`
- `GDRIVE_RECEIPTS_FOLDER_ID`
- `GDRIVE_SYNC_PENDING_FOLDER_ID`
- `GDRIVE_SYNC_COMPLETED_FOLDER_ID`
- `GDRIVE_SYNC_FAILED_FOLDER_ID`

Optional private cross-repository access uses `MULTI_REPO_TOKEN`. The desktop application's separately named, explicitly confirmed setup action may write the active GitHub CLI token to that one secret. This is distinct from safe Bootstrap and does not configure the Drive secrets. Never display or store the token in local settings. The desktop per-user project/folder settings and local OAuth token do not change the Actions runner's identity or destination. GitHub Actions uses its own administrator-managed GDRIVE_USER_CREDENTIALS_JSON and folder-ID secrets. If desktop and automation must target the same project, an authorized repository administrator must update and validate the Actions secrets separately; never couple a local user's setting to shared runner secrets automatically.

Use least privilege and a disposable target repository for operational acceptance. Secret creation or replacement is a privileged action and must be separately approved.

## 6. Artifact integrity and resource limits

The documented bridge safety contract includes:

- Maximum 512 MiB per GitHub artifact/job-log response.
- Maximum 1 GiB total uncompressed content per ZIP.
- Maximum 10,000 ZIP members.
- Maximum 4 MiB checksum manifest.
- Maximum 100 GitHub API pages and 100 Google Drive pages per operation; repeated GitHub pagination URLs and Drive page tokens are rejected.
- Incremental SHA-256 processing.
- Rejection of duplicate ZIP member names and ambiguous checksum manifests.
- Safe local temporary filenames derived from validated artifact identifiers/names.
- Failed or unsafe verification must not produce a successful sync receipt.

These limits are compatibility and safety boundaries. Increasing them requires a reviewed change and regression tests. A sync receipt is evidence of the bridge's recorded result, not independent proof of business acceptance of the artifact.

## 7. Workflow operations

### Dispatch

1. Confirm the target repository, branch, workflow and runner availability.
2. Confirm the workflow has a real project build hook. A no-op smoke path, where explicitly enabled, must remain clearly labelled as a no-op.
3. Dispatch only a harmless non-production build for acceptance.
4. Record workflow run ID, commit SHA, runner OS, job conclusion and artifact names.

### Synchronization

1. Confirm the run and artifact metadata are from the intended repository/run.
2. Retrieve artifacts and logs within configured size limits.
3. Validate archive members and checksum manifest.
4. Upload only to the designated test Drive folder.
5. Verify receipt state and metadata.
6. Test retry/recovery separately; do not convert a failed or partial sync into success by documentation wording.

### Recovery

For failures, preserve the original run ID, artifact ID/name, error category and receipt state. Retry only after checking whether the operation is idempotent and whether a prior upload already exists. Do not delete or overwrite user data as a troubleshooting shortcut.

## 8. Security and data handling

- Never commit OAuth JSON, refresh tokens, GitHub tokens, private keys, or user credentials.
- Do not paste secrets into chat, source, issue comments, workflow inputs, or diagnostic output.
- Workflow-dispatch values may be sensitive; logs should redact values and audit records should avoid persisting supplied input values.
- **Implemented and CI-verified in this source release:** validate run IDs; restrict GitHub next-link URLs to HTTPS `api.github.com`; validate archive paths and checksum manifests; validate all eight Drive folder IDs before creating the Drive API client and again before folder queries; cap GitHub and Drive pagination at 100 pages and reject repeated URLs/tokens.
- These are source-code and automated-test claims, not proof of a live Drive transfer. Verify the exact installed release before relying on them; if a target repository is older, record missing controls as outstanding.
- Keep downloads and archive expansion within the documented size/member limits.
- Treat API failures and unknown states as Unknown/Failed, not as Idle/Ready.
- Use atomic replacement for local configuration/credential writes where implemented.
- Keep Bootstrap plan-only unless an explicitly authorized, separately reviewed apply operation exists.
- Do not perform live Drive mutations or secret writes during ordinary CI.

## 9. Verification vocabulary

Use these terms consistently:

| Term | Meaning |
|---|---|
| Implemented | Code exists in the named commit; not proof of runtime success |
| Unit/contract tested | Automated tests cover the named behavior |
| CI verified | The exact commit has a completed successful relevant workflow |
| Build verified | The executable build completed; not proof the GUI launches |
| GUI verified | Application opened and required UI actions were exercised in an interactive desktop session |
| Live integration verified | Authorized real OAuth/Drive/GitHub/runner flow completed against a non-production target |
| Owner blocked | Requires repository-owner/admin action, credentials, consent, or target resources |
| Not verified | Evidence is absent, incomplete, stale, or tied to another commit |

Never use “passed” for a missing, skipped, pending, cancelled, or unknown check. Always name the exact commit SHA and workflow run when reporting CI.

## 10. Repository-specific release status

This document is copied by Bootstrap and may be used in a different target repository. For that reason, it intentionally does not embed a fixed repository name, default branch, commit SHA, PR number, review receipt, CI run, branch-protection state, or deployment status.

Before accepting or releasing any source or target repository, record the following in that repository's own audit report:

- Repository URL, default branch, exact base/head/deployment SHAs, and working-tree state.
- Open and merged PRs, dependency order, exact-head review receipts, and resolved review threads.
- All required CI workflows and jobs, with run IDs and conclusions for the exact commit being considered.
- Branch protection and required-check configuration, including owner/admin actions still needed.
- Live OAuth/Drive, runner dispatch, artifact transfer, receipt/retry, interactive GUI, Bootstrap apply, and production acceptance evidence.
- Every unverified, skipped, pending, failed, or owner-blocked item; never infer success from missing evidence.

The audit report is the chronological evidence log for that repository. Refresh it immediately before a release decision; historical snapshots must be labelled with their exact commit and date.

## 11. Release acceptance checklist

A production-ready claim requires evidence for every applicable item:

- [ ] Documentation reconciled against the exact release commit.
- [ ] All required CI checks completed successfully for that exact commit.
- [ ] Security review completed for the exact commit; all findings resolved or explicitly accepted.
- [ ] Branch protection and required checks enabled by repository owner.
- [ ] Application launched in an interactive Windows session.
- [ ] OAuth authorization completed with owner consent.
- [ ] Drive read/write tested against a disposable folder.
- [ ] Windows and macOS dispatch tested where both platforms are in scope.
- [ ] Artifact download, archive validation and SHA-256 verification tested.
- [ ] Drive upload, receipt, retry and recovery tested.
- [ ] Bootstrap behavior tested only against an explicitly authorized disposable target.
- [ ] No secrets or user data leaked into logs, source, artifacts or documentation.
- [ ] Final release SHA and post-merge CI evidence recorded.

Until all required checks are evidenced, the release decision remains **NOT ACCEPTED for production live integration**.

## 12. Official external references

Use these primary sources when maintaining setup and security instructions. Repository behavior remains governed by the actual source code and tests, not by a generic quickstart.

- [Google Drive API — Python quickstart](https://developers.google.com/workspace/drive/api/quickstart/python): enabling the API, creating a Desktop OAuth client, installing the Python client libraries, and running an initial API request. Google notes that its quickstart authentication is simplified for testing; production deployments must choose credentials and authorization appropriate to the application.
- [Google Drive API — choose authorization scopes](https://developers.google.com/workspace/drive/api/guides/api-specific-auth): scope categories and permission implications. Request the narrowest scope compatible with the actual product behavior; do not copy broad scopes from examples without checking the code's operations.
- [OAuth 2.0 for installed applications (Google API Python client)](https://github.com/googleapis/google-api-python-client/blob/main/docs/oauth-installed.md): installed desktop apps use the system browser and cannot keep a client secret confidential. Do not describe an embedded desktop client secret as a secure secret.
- [GitHub Actions secure use reference](https://docs.github.com/en/actions/reference/security/secure-use): least privilege, token permissions, and limitations of automatic secret redaction.
- [GitHub Actions workflow policies](https://docs.github.com/en/actions/concepts/about-actions-policies): governance of workflow execution, including manual dispatch protections.
- [Python Tkinter documentation](https://docs.python.org/3/library/tkinter.html): Tkinter availability and a basic `python -m tkinter` GUI smoke test.
- [PyInstaller usage documentation](https://www.pyinstaller.org/en/stable/usage.html): build output and platform-specific packaging. Build each OS executable on that OS; a Windows build is not a macOS build.

### Repository-specific source-template and target-layout mapping

The source repository intentionally keeps application files and workflow templates at the repository root. `bootstrap-control-plane.ps1` defines the target layout mapping: `virtual-cloud-runners.yml`, `virtual-cloud-drive-sync.yml`, and `build-control-center.yml` are copied into `.github/workflows/`; `control_center.py` is copied to `app/control_center.py`; `docs/PROJECT_DOCUMENTATION.md` is copied to the same path under the target repository; and `bridge_worker.py`, `requirements.txt`, Bootstrap/OAuth/build scripts and the launcher are copied into `tools/virtual-cloud/`. The `tools/virtual-cloud/...` and `app/...` references inside the workflow templates are therefore target-repository paths, not missing source files or a confirmed workflow defect. The repository-quality workflow independently builds the source repository using root-level `build-control-center.ps1`. A successful source-repository CI run does not prove the generated target-repository workflows work: that requires a separate Bootstrap/target-repository acceptance run.

## 13. Change control for documentation

Every documentation change should:

1. Name the source commit/PR being documented.
2. Distinguish merged baseline from open PR proposals.
3. Include exact CI run IDs and commit SHAs where applicable.
4. Avoid claiming tests that ran on a different commit.
5. Preserve historical audit entries; append dated corrections rather than silently rewriting history.
6. Update README, Control Center guide, audit report and this index together when behavior or status changes.
7. Be reviewed for secret leakage, stale links, contradictory setup instructions and unchecked acceptance claims.
