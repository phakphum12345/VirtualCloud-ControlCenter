# Virtual Cloud Control Center v3.3 — audit summary

## Scope checked

- Control Center GUI and setup flow
- Google Drive OAuth (Desktop + Web clients)
- Google Drive API readiness verification
- GitHub Control Plane bootstrap
- Windows/macOS runner dispatch and runtime state
- Drive Sync, checksum, receipts and retry
- Artifact manager, live monitor, multi-repo, audit and settings
- EXE build package

## v3.3 changes

- Added **Drive API** to System Health.
- Added **Enable Google Drive API** button to Dashboard and Settings.
- Button opens `drive.googleapis.com` API Library; when OAuth JSON is imported, the page is scoped to the OAuth client's `project_id`.
- Added a strict readiness rule: Drive API becomes **Ready** only after a real Drive v3 `about.get` request succeeds.
- Added detection for common API-disabled errors and reports **Disabled** instead of falsely reporting OAuth as Ready.
- Renumbered guided setup: Enable Drive API -> OAuth Client -> Authorize -> Bootstrap.
- `Setup Everything` now opens the required Google Cloud pages when configuration is missing and pauses for the user's explicit Enable/Allow actions.
- After OAuth, Setup Everything verifies Drive API before Bootstrap.
- No `gcloud` dependency was reintroduced.

## Security observations

- The application cannot and should not silently click Google's **Enable** or **Allow** controls on behalf of the account owner.
- OAuth client/token JSON stays out of the package and Git repository.
- Drive credentials remain in user AppData; the current safe Bootstrap does not write GitHub Secrets.
- Health checks reveal status only; they never display secret values.

## Validation performed in the v3.3 release cycle

- Python compile check for `control_center.py` and `bridge_worker.py`.
- YAML parse check for all workflow files.
- GUI smoke test verifies the main window starts and the expected tabs/buttons exist.
- Package ZIP integrity and SHA-256 manifest regenerated.

These are historical release-cycle notes, not evidence that the current repository head has been re-tested. Current CI evidence is recorded in GitHub Actions for the exact commit under test.

## Safety and integrity follow-up

- The current Bootstrap implementation is plan-only by default and performs no remote repository, workflow, commit, push, or GitHub Secret writes.
- Control Center Bootstrap arguments must match the current PowerShell script parameter contract.
- Artifact checksum failures must fail the Drive sync receipt; unsafe manifest paths must never be followed outside the extracted artifact directory.


## Bound Google Cloud project

This build is pinned to Google Cloud project `shift-calendar-engine` for Drive API enablement and OAuth Client creation. OAuth JSON from a different project is rejected to prevent accidental cross-project credentials.

## Repository-wide audit — 2026-11-22

**Canonical repository:** `phakphum12345/VirtualCloud-ControlCenter`  
**Audited base branch:** `feature/virtual-cloud-control-center`  
**Audited commit:** `b469f9f443730d0b753e7b7f78b3895706a80d54`

This section supersedes the historical v3.3 validation notes above for the current repository head.

### Work completed and merged

| PR | Change | Merge commit |
|---|---|---|
| [#5](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/5) | Coalesce duplicate background refreshes and report unknown runtime state when the Jobs API fails | `9be1093` |
| [#6](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/6) | Validate Actions run IDs and paginate Drive file lookup | `cf0df6c` |
| [#7](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/7) | Correct Windows first-run dependency installation and launcher exit codes | `532808f` |
| [#8](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/8) | Clarify manual GitHub Secret configuration and local OAuth credential handling | `af232b1` |
| [#9](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/9) | Reject duplicate ZIP member names and multiple checksum manifests | `5e44f98` |
| [#10](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/10) | Bound downloads, ZIP expansion, manifest size and incremental checksum processing | `625b2da` |
| [#11](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/11) | Paginate GitHub Actions jobs and artifacts, validating next-page URLs | `b469f9f` |

### Repository validation evidence

For exact PR head `e521acd77ebde8af177450bd901bf2de417339c4`:

- **53/53 Python unit and contract tests passed** on Windows / Python 3.12.
- Python compile check passed.
- Windows Control Center EXE build passed.
- All **8 YAML files** parsed successfully.
- Bootstrap static audit passed with Windows PowerShell 5.1 and PowerShell 7.
- All repository PowerShell scripts parsed with both Windows PowerShell 5.1 and PowerShell 7.

CI evidence:

- [Repository Quality — PR #11](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45021233535)
- [Bootstrap Safety Audit — PR #11](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45021233540)
- [Post-merge Repository Quality — commit b469f9f](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45021391722)

### Files changed in this work cycle

Modified:

- `control_center.py`
- `bridge_worker.py`
- `run-control-center.bat`
- `README.md`
- `CONTROL_CENTER_README.md`
- `tests/test_bridge_worker.py`
- `tests/test_control_center_contract.py`

No files were deleted and no new source files were required. Existing workflow files were validated; this work cycle did not modify CI workflow definitions.

### Security and operational findings

- Background task coalescing prevents overlapping refresh requests for the same task key.
- GitHub Actions run IDs are validated before API/Drive work; GitHub jobs and artifacts and Google Drive name lookups now follow pagination.
- Artifact verification rejects ambiguous manifests and duplicate ZIP member names. Downloads are capped at **512 MiB per response**, ZIP expansion at **1 GiB**, archive entries at **10,000**, and checksum manifests at **4 MiB**. Oversized or ambiguous inputs fail closed.
- The Windows launcher now returns failure codes rather than exiting after a successful first-run dependency installation.
- The safe Bootstrap never writes GitHub Secrets. The desktop app has one separate, explicitly confirmed operation that writes only `MULTI_REPO_TOKEN`; the required Drive Actions secrets remain separately configured by an authorized repository administrator. No secret-write operation was executed during this audit; OAuth authorization remains local.
- Targeted source searches for common private-key and GitHub-token patterns returned no matches. This is not a substitute for a formal GitHub secret-scanning review.
- The safe Bootstrap remains plan-only by default. No live Bootstrap apply, repository provisioning, deployment, production service change, Google Drive data access, or secret operation was performed.

### Remaining risks, limitations and approvals

1. **Branch protection is disabled on the base branch.** GitHub reports `protected: false` and required-status-check enforcement `off`. The PRs in this work cycle were manually merged only after their CI workflows passed, but GitHub does not enforce that policy for future merges. Enabling branch protection and required checks requires repository-owner approval.
2. **Drive folder IDs and the Google Cloud project identifier remain configured in source.** These are identifiers, not OAuth tokens, but they disclose integration metadata. Moving them to per-user configuration requires a backward-compatible migration plan.
3. **Live integration remains unverified.** Real Google OAuth, Google Drive reads/writes, external Control Plane operations and Bootstrap `-Apply` were intentionally not executed under the safety restrictions. CI uses isolated fixtures and static audits.
4. **Interactive GUI startup was not exercised in CI.** The Windows EXE was built successfully; this does not establish a live desktop-session startup or end-to-end OAuth flow.
5. **Artifact size ceilings are intentional compatibility limits.** Artifacts exceeding the documented caps fail closed and would require an explicitly reviewed limit change.
6. The Control Center's configured runtime target repository remains separate from this canonical source repository. It was not used as a development workspace or modified during this audit.

**Audit conclusion:** The merged code changes and CI evidence above are verified for the audited commit. The repository is not certified for live production provisioning or Google Drive operation until the remaining approvals and integration tests are completed.

## Follow-up security review — 2026-11-23

### Finding: artifact names used as local temporary paths

The Drive bridge previously interpolated the GitHub Actions artifact `name` directly into temporary ZIP and checksum-manifest paths. Artifact names are externally supplied workflow metadata, so path separators and traversal segments could escape the intended temporary directory on the runner.

### Remediation

- Added `safe_artifact_file_stem`, which validates artifact IDs as ASCII digits and sanitizes artifact names into bounded filesystem-safe stems.
- Added the artifact ID to each local stem to prevent collisions when artifact names repeat.
- ZIP and checksum-manifest temporary files now use only the safe stem; the original artifact name remains in receipt metadata.
- Duplicate artifact names receive distinct verification-map keys.
- Added regression coverage for POSIX and Windows traversal strings, separators, empty/dot names, invalid IDs, and ID-based uniqueness.

### Scope and validation

- Changed files: `bridge_worker.py`, `tests/test_bridge_worker.py`.
- No external services, Google Drive data, secrets, repository permissions, or infrastructure were changed.
- The PR's initial code head `da16fcc19ac7de04848eaaae21d9bed83e82a900` passed Python compile, all unit/contract tests, Windows EXE build, YAML parsing, Windows PowerShell 5.1/7 Bootstrap audit, and repository-wide PowerShell parsing in GitHub Actions:
  - [Repository Quality — PR #13](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45119994153)
  - [Bootstrap Safety Audit — PR #13](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45119994145)

This is a static/isolated security remediation. No live Google Drive integration was exercised.

## Follow-up security review — 2026-11-23 (workflow input logging)

### Finding: workflow-dispatch input values could enter local logs

The Repositories tab accepts arbitrary workflow-dispatch JSON inputs. Those values were passed to the foreground command logger and serialized into the local audit log. A user who supplied a token, password, credential, or other sensitive workflow input could therefore persist that value in the Control Center console/log/audit files.

### Remediation

- `CommandRunner.display_cmd` now redacts values supplied after GitHub CLI field flags (`-f`, `-F`, `--field`, and `--raw-field`) while retaining the field name for troubleshooting.
- Workflow-dispatch audit records now record only the number of supplied inputs; input names and values are omitted.
- Regression tests assert that representative secret and non-secret field values are absent from the rendered command.
- Updated module and user documentation to distinguish the plan-only Bootstrap (which never writes secrets) from the optional, explicitly confirmed `MULTI_REPO_TOKEN` setup action. No secret operation was performed as part of this code change.

### Validation and merge evidence

- Exact PR head: `c3309a8b149ecbcdf6a9f323bfb28b9ba36cfdac`.
- **58/58 Python unit and contract tests passed**; Python compile check passed; Windows Control Center EXE build passed; all **8 YAML files** parsed; Windows PowerShell 5.1 and PowerShell 7 Bootstrap audits and repository-wide PowerShell parsing passed.
- [Repository Quality — PR #14](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45120791527)
- [Bootstrap Safety Audit — PR #14](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45120791525)
- PR [#14](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/14) merged as `fb9ff1230d45cbeda3f3c55a2967d21b7ce80a19`.
- [Post-merge Repository Quality](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45120967618) completed successfully.
- No secret-writing action, Google Drive data operation, or live external integration was performed.


## Historical repository snapshot — 2026-11-30 (before PRs #19, #17 and #18 merged)

This section records the repository state observed before the later PR merges. It is retained as history and is superseded by the latest repository reconciliation at the end of this report. It does not claim local-worktree or live-service access.

### Repository state

- Repository: `phakphum12345/VirtualCloud-ControlCenter` (public, not archived).
- Default branch: `feature/virtual-cloud-control-center` (the repository does not currently report `main` as its default branch).
- Audited default-branch HEAD: `0a3915bbe51fe703c504c2c75734cb464862b7f2`.
- HEAD commit message: `Record workflow-input redaction validation evidence`.
- Branch inventory: 16 branches were returned by the repository branch listing. Every returned branch reported `protected: false`.
- Pull requests: PRs #1–#15 were returned as merged; the open-PR search returned zero results.
- Working tree: not observable through the GitHub API connection; no claim is made about any developer's local uncommitted files.
- Repository tree: 21 tracked blob paths were returned in the recursive tree, including the two GitHub Actions workflows, three user-facing Markdown documents, Python application/bridge, tests, PowerShell scripts, and workflow templates.

### Current-head CI evidence

For exact default-branch HEAD `0a3915bbe51fe703c504c2c75734cb464862b7f2`:

- [Post-merge Repository Quality run #45121446855](https://github.com/phakphum12345/VirtualCloud-ControlCenter/actions/runs/45121446855) completed with conclusion `success`.
- Its `windows-quality` job completed successfully. The reported successful steps include Python setup/dependency installation, Python compilation, unit and contract tests, Windows EXE build, YAML parsing, Bootstrap audits under Windows PowerShell 5.1 and PowerShell 7, and repository-wide PowerShell parsing under both shells.
- The GitHub combined commit-status endpoint returned an empty `statuses` array for this SHA. The successful Actions run above is the positive CI evidence; the empty status array is not counted as a separate check pass.
- The Actions run inventory returned 115 historical workflow runs. Historical PR runs are not substituted for current-head evidence.

### PR #15 merge reconciliation

- PR [#15 — Record workflow-input redaction validation evidence](https://github.com/phakphum12345/VirtualCloud-ControlCenter/pull/15) is merged.
- PR #15 head: `4ef1f4a12b5d1b98e635cd81716d47d2970d3b2a`.
- PR #15 merge commit: `0a3915bbe51fe703c504c2c75734cb464862b7f2`, which matches the audited default-branch HEAD.
- PR #15 was documentation-only and recorded PR #14's 58/58 unit/contract test result and its PR/post-merge workflow evidence. Those 58 tests belong to PR #14's exact tested head, not a separately counted test total for every subsequent commit.

### Master work register

| Work ID | Work package / evidence | Status | Remaining risk or dependency |
|---|---|---|---|
| VCC-001 | Repository identity, default branch, HEAD, branch and PR inventory | Verified snapshot | Recheck before each release; local working tree is not visible remotely |
| VCC-002 | Existing application, bridge, OAuth callback, config validation and atomic writes | Implemented in merged source; covered by historical unit/contract CI | Full independent source review and desktop-session E2E remain outstanding |
| VCC-003 | Artifact path safety, ZIP/checksum validation, bounded downloads and pagination | Implemented in merged source; PR CI evidence recorded | Live hostile-artifact and production Drive transfer test not performed |
| VCC-004 | Workflow-input log redaction | Implemented and merged in PR #14; PR #15 records evidence | No additional blocker identified from the reviewed change summary |
| VCC-005 | Current default-branch Repository Quality workflow | CI Verified for HEAD `0a3915b` | Only the reported Windows quality job is established by the inspected run |
| VCC-006 | Branch protection / required status checks | Not enforced according to branch metadata (`protected: false`) | Owner must enable branch protection and required checks; detailed protection endpoint was not readable by this integration (HTTP 403) |
| VCC-007 | Google OAuth, real Drive read/write, receipt lifecycle and recovery | Not Live Integration Verified | Requires authorized user consent, configured Actions secrets/folders and a safe test Drive target |
| VCC-008 | Windows/macOS runner dispatch and artifact pipeline | Workflow templates implemented; live pipeline not verified | Requires available runners, authorized dispatch and a non-production test build |
| VCC-009 | Interactive GUI launch and full desktop OAuth flow | EXE build CI Verified; desktop E2E not verified | Requires an interactive Windows desktop session and owner-operated OAuth consent |
| VCC-010 | Hard-coded Drive folder identifiers and Google Cloud project identifier | Known configuration debt | Backward-compatible per-user configuration migration needs design, migration tests and rollback before changing behavior |
| VCC-011 | Bootstrap Control Plane apply / repository provisioning | Plan-only safety behavior implemented; live apply not verified | Explicit owner authorization and a disposable target repository are required |
| VCC-012 | Production release acceptance | Not accepted | Must close or formally accept VCC-006 through VCC-011 with evidence |

### Current limitations and owner actions

1. Enable branch protection on `feature/virtual-cloud-control-center` and require the applicable successful quality workflows before merge. Branch listing reports all 16 branches as unprotected. The detailed branch-protection endpoint returned HTTP 403 to the connected integration, so no additional settings are inferred.
2. Configure and verify the Google Actions secrets and Drive folder IDs in an authorized non-production test repository. Do not place OAuth credentials or tokens in source code or audit logs.
3. Run an owner-authorized live integration test using a disposable Drive folder and a harmless test workflow. Verify OAuth consent, Drive API read/write, runner dispatch, artifact download, SHA-256 verification, upload, receipt and retry/recovery. Record each stage independently.
4. Exercise the packaged application in an interactive Windows session; a successful EXE build is not proof of desktop startup or live OAuth.
5. Design a migration for the source-pinned Drive folder IDs and Google Cloud project identifier. Preserve existing defaults for users who have not migrated, validate IDs, and provide rollback before removing constants.
6. Keep Bootstrap `-Apply` and any external repository/secret mutation behind explicit owner approval and a disposable target.

### Acceptance decision

**Release readiness: NOT ACCEPTED for production live integration.** The default-branch HEAD and its Repository Quality run are verified as described above. Source-level features and historical PR tests are not equivalent to a live Google OAuth/Drive/runner E2E. No live external integration, production provisioning, secret write, or Bootstrap `-Apply` was executed for this audit.


## Historical documentation snapshot — 2026-11-30 (before PRs #19, #17 and #18 merged)

This section records the documentation state before the later PRs were integrated. The canonical guide and target audit template are now merged; the latest exact merge and CI evidence is recorded at the end of this report.

### Current PR reconciliation

- PR #17 remains open and unmerged. Its description records exact-head Repository Quality run #81 and Bootstrap Safety Audit run #69 as successful, and Code Review as complete with no findings. A completed exact-head Security Review receipt was not visible; it remains a merge gate.
- PR #18 remains open and unmerged, stacked on PR #17. The PR metadata head is `6412b02e490d85aca4c81b42639b32da1c004c35`, while its description still cites `2842e367faa9c47e3b61a522446bd26ae86a921b`. Its description states that no PR #18 CI result is claimed. Reconcile the branch/description and retarget/retest after PR #17 is resolved.
- Do not treat proposed PR #17 per-user configuration or PR #18 bridge hardening as merged default-branch behavior.
- Default branch remains `feature/virtual-cloud-control-center` at `a4161d02f38a4b9422ae894fdc7c983608e75ede` in this snapshot. Branch protection is reported disabled.
- Live Google OAuth/Drive, Windows/macOS runner E2E, interactive GUI startup, Bootstrap apply and production acceptance remain unverified.

This entry is a documentation-state snapshot, not a new runtime test result. The exact current branch and commit must be rechecked before merging this documentation PR or making a release decision.


## Documentation source and target-workflow layout reconciliation — 2026-11-30

Official reference material has been added to `docs/PROJECT_DOCUMENTATION.md` and `CONTROL_CENTER_README.md` (Google Drive API Python quickstart and scope guidance, installed-app OAuth guidance, GitHub Actions secure-use guidance, Python Tkinter documentation, and PyInstaller usage documentation). External quickstarts are explanatory references only; repository source and tests remain authoritative for actual product behavior.

### Verified source-to-target mapping

The source repository intentionally stores the application files and workflow templates at its root. Inspection of `bootstrap-control-plane.ps1` confirms that its `$copies` mapping prepares the target repository layout:

| Source repository path | Target repository path |
|---|---|
| `virtual-cloud-runners.yml` | `.github/workflows/virtual-cloud-runners.yml` |
| `virtual-cloud-drive-sync.yml` | `.github/workflows/virtual-cloud-drive-sync.yml` |
| `build-control-center.yml` | `.github/workflows/build-control-center.yml` |
| `control_center.py` | `app/control_center.py` |
| `bridge_worker.py` | `tools/virtual-cloud/bridge_worker.py` |
| `requirements.txt` | `tools/virtual-cloud/requirements.txt` |
| `build-control-center.ps1` | `tools/virtual-cloud/build-control-center.ps1` |
| `run-control-center.bat` | `tools/virtual-cloud/run-control-center.bat` |
| `authorize-gdrive-user.ps1` | `tools/virtual-cloud/authorize-gdrive-user.ps1` |
| `bootstrap-control-plane.ps1` | `tools/virtual-cloud/bootstrap-control-plane.ps1` |

**Correction to the preceding audit interpretation:** the references to `tools/virtual-cloud/...` and `app/control_center.py` inside `build-control-center.yml` (and the bridge path in `virtual-cloud-drive-sync.yml`) are target-repository paths created by Bootstrap. They are not evidence of a stale path or a defect in the workflow template. The templates are not expected to run directly from this source repository before Bootstrap has prepared the target layout.

The repository-quality workflow separately builds this source repository through the root-level `build-control-center.ps1`. Its successful CI run validates that source-build path only; it does not prove that Bootstrap successfully prepared a target repository or that the generated target workflows have completed a live run.

### Remaining verification

- Keep target-repository workflow execution as an explicit operational acceptance item.
- Do not perform Bootstrap apply or remote repository mutation without owner approval and a disposable target.
- PR #18's folder-ID validation and pagination-bound changes were subsequently merged as `9b7e46cb202bec6a596c8aa4c348ba68d973b589`; see the latest reconciliation at the end of this report.
- Continue to distinguish source-template static validation, source-repository CI, target-repository workflow execution and live Google Drive integration as separate evidence classes.

## Latest repository reconciliation — 2026-11-30 (after PR #18)

This section supersedes earlier current-head and documentation snapshots above. Evidence was re-read from GitHub after all three current PRs merged. It records source-repository CI and merge state only; it does not claim local GUI, live OAuth/Drive, runner dispatch, target Bootstrap apply, or production acceptance.

### Repository state

- Repository: `phakphum12345/VirtualCloud-ControlCenter`.
- Default branch: `feature/virtual-cloud-control-center`.
- Exact default-branch HEAD: `9b7e46cb202bec6a596c8aa4c348ba68d973b589`.
- All PRs #1–#19 are merged; the open-PR query returned zero open PRs.
- The latest branch inventory returned 20 branches; every returned branch reports `protected: false`. Branch protection and required checks remain an owner/admin action.
- The GitHub API does not expose any developer's local working tree; no claim is made about uncommitted local files.

### PR merge and exact-head CI evidence

| PR | Exact PR head | Merge commit | Exact-head CI | Post-merge CI |
|---|---|---|---|---|
| #19 — portable project documentation and Bootstrap target audit template | `20a0ee797e7c8541ed89a878f5680492c7795739` | `0422dd1194236935c507ea32e134b22333ff50b1` | Repository Quality #95 (`46383909815`) and Bootstrap Safety Audit #83 (`46383909833`) — success | Repository Quality push run `46385731660` — success |
| #17 — per-user Google project and Drive folder configuration | `39167392def900fcaf781c9472d9ade12bcd361e` | `bc9b028ffa4903066517835facf760ccc643622e` | Repository Quality #103 (`46386362007`) and Bootstrap Safety Audit #90 (`46386361998`) — success | Repository Quality push run `46387313903` — success |
| #18 — Drive folder-ID validation and bounded bridge pagination | `284ba856d4ed70899b34ffbdf7dfc5a71c72ca5e` | `9b7e46cb202bec6a596c8aa4c348ba68d973b589` | Repository Quality #105 (`46387860833`) and Bootstrap Safety Audit #92 (`46387860917`) — success | Repository Quality push run `46388256757` — success |

The three PRs were merged by squash in dependency order: documentation/Bootstrap foundation, per-user project/OAuth configuration, then bridge folder/pagination hardening. PR #18 was rebased onto the merged default branch and its exact diff was verified to contain only `README.md`, `bridge_worker.py`, and `tests/test_bridge_worker.py`.

### Current implementation state

- Portable documentation: `docs/PROJECT_DOCUMENTATION.md` is linked from the user-facing guides and copied by Bootstrap. A neutral `docs/AUDIT_REPORT_TEMPLATE.md` is installed as target `AUDIT_REPORT.md`; the source repository's historical audit log is not copied to a target.
- Per-user configuration: optional Google Cloud project and Drive folder overrides retain historical defaults when absent or blank.
- OAuth identity binding: client JSON must identify the configured project; refresh-token client_id/client_secret must match the selected OAuth client before readiness or Drive service creation. Project changes detach stale or unverified credential paths.
- Trust boundary: desktop per-user settings do not modify GitHub Actions secrets. The runner uses its own administrator-managed Drive credential and folder-ID secrets.
- Bridge safety: all eight Drive folder IDs used by the bridge are validated before Drive client creation and before folder queries; GitHub pagination is HTTPS `api.github.com` only; GitHub and Drive pagination are each bounded at 100 pages, with repeated URLs/tokens rejected.
- The current source branch is CI-verified through the post-merge Windows build, unit/contract tests, YAML parsing and PowerShell 5.1/7 checks recorded above.

### Remaining work and explicit acceptance limits

| Work ID | Current status | Remaining evidence or owner action |
|---|---|---|
| VCC-001 — repository identity and branch/PR reconciliation | Verified for HEAD `9b7e46c` | Recheck before each release |
| VCC-002 — desktop application, settings and OAuth code | Implemented and source CI-verified | Interactive GUI startup and real OAuth consent/callback still require an owner-operated Windows session |
| VCC-003 — artifact integrity and bridge safety | Implemented and source CI-verified | Live Drive transfer, receipt, retry and recovery against a disposable Drive folder remain unverified |
| VCC-004 — workflow-input redaction | Implemented and merged in PR #14 | No additional blocker identified in the reviewed change |
| VCC-005 — current Repository Quality | Post-merge CI success on HEAD `9b7e46c` | Recheck on future commits |
| VCC-006 — branch protection and required checks | Not enforced; all 20 returned branches report unprotected | Owner/admin must enable branch protection and require applicable checks |
| VCC-007 — Google OAuth and real Drive operations | Not Live Integration Verified | Requires user consent, correct OAuth client, admin-managed Actions secrets and disposable Drive target |
| VCC-008 — Windows/macOS runner dispatch and artifact pipeline | Source workflows/build are CI-verified; live pipeline not verified | Requires authorized runner dispatch and non-production artifact round-trip |
| VCC-009 — interactive desktop GUI | EXE build CI-verified; GUI not verified | Requires interactive Windows desktop session and owner smoke test |
| VCC-010 — per-user project/folder configuration | Implemented and merged in PR #17 | Verify upgrade behavior on existing user profiles |
| VCC-011 — Bootstrap apply / repository provisioning | Plan-only safety behavior implemented; live apply not verified | Explicit owner approval and disposable target repository required |
| VCC-012 — production release acceptance | **NOT ACCEPTED** | Close or formally accept VCC-006 through VCC-011 with evidence |

### OAuth callback report requiring attribution

A user-reported callback URL contained the scope `https://www.googleapis.com/auth/flexible-api`. The Control Center's Drive flow uses `https://www.googleapis.com/auth/drive`; the scopes do not match. The originating application has not been confirmed, so this error is not attributed to the Control Center and no claim is made that it is fixed. Do not retain or share callback URLs containing authorization codes or state values. Re-run authorization from the originating application after identifying it.

### Review evidence limitation

The independent Codex review service reported its usage limit during the latest PR #17/#18 review requests. Existing inline findings were addressed or resolved, and a manual source review was performed, but no new independent exact-head Codex security-review receipt is claimed for those final heads. This limitation does not change the CI results above and must be considered in future high-risk changes.

### Release decision

**Source repository: all tracked PR work #1–#19 is merged and the latest default-branch Repository Quality push run is successful. Production/live-integration readiness remains NOT ACCEPTED.** Source CI is not equivalent to interactive GUI startup, live Google OAuth/Drive, runner dispatch, target-repository Bootstrap apply, or production acceptance. No live external integration, production provisioning, secret write, or Bootstrap `-Apply` was executed in this reconciliation.

