# Repository Audit Report

> This file is generated from a neutral template by Bootstrap. Replace every placeholder with evidence from the repository receiving this file. Do not copy source-repository PR numbers, commit SHAs, CI results, branch-protection state, or deployment claims into this report.

## Repository identity

- Repository URL: `<owner/repository>`
- Default branch: `<branch>`
- Audited base SHA: `<full SHA>`
- Audited head SHA: `<full SHA>`
- Audit date/time (UTC): `<timestamp>`
- Working tree: `<clean / dirty / not applicable>`

## Pull requests and dependency order

| PR | Base SHA | Head SHA | Review receipt | CI exact-head status | Merge SHA | Notes |
|---|---|---|---|---|---|---|
| <PR number> | <SHA> | <SHA> | <pending / clean / findings> | <run IDs and conclusions> | <SHA or not merged> | <dependency / risk> |

Never infer a pass from a missing, skipped, pending, cancelled, or unknown check. Do not merge a stacked PR until its dependency is merged and its base/diff has been revalidated.

## Security and quality findings

| Finding | Severity | Affected commit | Remediation | Verification evidence | Status |
|---|---|---|---|---|---|
| <finding> | <P0-P3> | <SHA> | <change> | <test/review/run> | <open / resolved / accepted> |

## Runtime and live integration acceptance

| Capability | Evidence required | Result | Evidence reference | Owner action |
|---|---|---|---|---|
| Desktop application launch | Interactive launch and basic UI actions | Not verified | <link/log> | <owner action> |
| OAuth authorization | User consent and callback completed | Not verified | <redacted evidence> | <owner action> |
| Google Drive | Read/write against disposable folder | Not verified | <redacted evidence> | <owner action> |
| Runner dispatch | Authorized Windows/macOS test run | Not verified | <run ID> | <owner action> |
| Artifact integrity | Download, archive checks and SHA-256 | Not verified | <run ID> | <owner action> |
| Sync receipt and retry | Upload, receipt, failure and recovery | Not verified | <run ID> | <owner action> |
| Bootstrap apply | Explicitly authorized disposable target | Not verified | <run ID> | <owner action> |

## Branch protection and release readiness

- Branch protection: `<enabled / disabled / unknown>`
- Required status checks: `<exact check names>`
- Required review policy: `<policy>`
- Owner/admin actions: `<list>`
- Release decision: **NOT ACCEPTED** until every applicable required gate has evidence.

## Append-only audit history

Add dated entries below. Preserve previous evidence; correct mistakes with a new entry that names the superseded claim and the exact commit.

### <YYYY-MM-DD> — <change or audit event>

- Commit / PR:
- Evidence:
- Findings:
- Remaining risks:
