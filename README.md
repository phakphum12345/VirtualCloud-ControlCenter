# DRIVE_VIRTUAL_CLOUD Control Plane v3.3

> Documentation index: [Complete Project Documentation](docs/PROJECT_DOCUMENTATION.md). This guide distinguishes implemented features, exact-commit CI evidence, pending PRs, and live integration acceptance.

This package connects a Google Drive-backed Virtual Cloud to GitHub-hosted Windows/macOS runners.

## Flow

`Control Center -> Enable Drive API -> OAuth browser authorization -> GitHub Actions -> Windows/macOS runner -> artifact/log/metadata/checksum -> Drive Sync -> receipt`

## Google Cloud setup

The Control Center includes buttons for the full Google setup sequence:

- **Enable Google Drive API** opens the API Library page for `drive.googleapis.com`; when an OAuth JSON is already imported, the page is scoped to that JSON's `project_id`.
- **Create / Manage OAuth Client** opens Google Auth Platform / credentials.
- **Authorize Google Drive** opens the browser consent flow and creates refreshable user credentials.

The `Drive API` health status is verified with a real Drive v3 request after OAuth. Opening the Cloud Console alone does not mark it Ready.

Desktop OAuth client is recommended. Web OAuth client is also supported when it includes a localhost redirect URI, recommended:

`http://localhost:8765/oauth2callback`

## Workflow templates

The workflow YAML files are root-level templates in this source repository:

- `virtual-cloud-runners.yml` — manual Windows/macOS runner dispatch.
- `virtual-cloud-drive-sync.yml` — automatic post-run sync plus manual retry.
- `build-control-center.yml` — builds `VirtualCloudControlCenter.exe` on `windows-latest`.

Bootstrap maps these templates into the target Control Plane repository under `.github/workflows/`. They are not themselves active workflows in this template repository. Runner dispatch fails if no project build hook is present. A runner-only smoke test is available only through the explicit `allow_noop=true` workflow input and is clearly labelled as a no-op.

## Bootstrap safety contract

`bootstrap-control-plane.ps1` is deliberately plan-only by default. It verifies the configured target repository and prepares a local review plan; it does not create repositories, write GitHub Secrets, stage files, commit, push, or publish workflows. The Control Center's **Prepare Safe Bootstrap Plan** action uses only the script's supported `-Repo` argument. Separately, the desktop app offers **Configure Private Multi-Repo Access**: only after explicit in-app confirmation, it reads the current `gh auth token` and writes it as `MULTI_REPO_TOKEN` to the configured control repository. This optional action is not part of Bootstrap; it does not display the token or save it in local settings. No other GitHub Secret is written by the app.

The workflow YAML files and application files in this source repository are package templates. Bootstrap maps them into the target Control Plane layout under `.github/workflows/`, `tools/virtual-cloud/`, and `app/`.

## Bridge

`bridge_worker.py` is idempotent. It updates same-name files, verifies SHA-256 manifests and writes Drive sync receipts plus pending/completed/failed status records. A failed or unsafe checksum manifest causes the sync to be marked failed rather than reporting a successful receipt. Drive folder IDs are validated before any Drive API operation. GitHub and Drive pagination is bounded to 100 pages; repeated pagination cursors/URLs and external GitHub pagination URLs fail closed.

## Required GitHub Secrets

Configure these values separately in the repository's **Settings → Secrets and variables → Actions**.
The safe Bootstrap never creates or updates GitHub Secrets. The optional **Configure Private Multi-Repo Access** action is the sole exception: after explicit confirmation, it writes the current GitHub CLI token only to `MULTI_REPO_TOKEN`. The Drive secrets listed below must be configured separately by an authorized repository administrator. The local OAuth authorization flow stores user credentials in the local application data directory; it does not transfer them to GitHub. Do not commit OAuth JSON or credential files.

- `GDRIVE_USER_CREDENTIALS_JSON`
- `GDRIVE_ARTIFACTS_FOLDER_ID`
- `GDRIVE_LOGS_FOLDER_ID`
- `GDRIVE_RUN_METADATA_FOLDER_ID`
- `GDRIVE_CHECKSUMS_FOLDER_ID`
- `GDRIVE_RECEIPTS_FOLDER_ID`
- `GDRIVE_SYNC_PENDING_FOLDER_ID`
- `GDRIVE_SYNC_COMPLETED_FOLDER_ID`
- `GDRIVE_SYNC_FAILED_FOLDER_ID`

Optional for private cross-repository checkout:

- `MULTI_REPO_TOKEN`


## Per-user Google Cloud and Drive configuration

The default Google Cloud project and Drive folder IDs remain available as compatibility defaults for existing installations. They are no longer the only supported configuration: open **Settings → Configure Google Project / Drive Folders** to set the project ID and the nine Drive folder IDs for the current Windows user.

- The configured Google Cloud project ID must match the `project_id` in the imported OAuth client JSON.
- Folder IDs are validated as identifiers before saving; they are non-secret configuration values.
- Existing `config.json` files without these optional keys continue to use the historical defaults. The settings backup/export and restore/import flow includes the new fields.
- Clearing a field restores its historical default. Changing an ID does not move, copy, or delete any Drive data; it only changes the folder the app addresses.
- If the Google Cloud project changes and the currently selected OAuth client belongs to another project (or cannot be verified), the app clears the OAuth client and Drive credential paths from settings so stale credentials cannot be reused. The files themselves are preserved; import a client for the new project and authorize Drive again.
- The GitHub Actions Drive secrets remain a separate administrator-managed configuration and are not automatically rewritten by this desktop setting. The runner uses its own GDRIVE_USER_CREDENTIALS_JSON and folder-ID secrets; changing this desktop user's project or folders does not change the Actions identity or destination. If both environments must use the same project, an authorized repository administrator must update and validate the Actions secrets separately.

OAuth client secrets and refresh tokens remain in the private app-data directory and are never included in the settings export.
