# Campus Apply

[简体中文](README.md) · **English**　|　Local candidate `v0.1.0`　|　Python 3.10+　|　Dry run by default

A Codex skill and standalone CLI for graduates managing campus recruitment applications. Review a résumé once, screen listings, select relevant experience for each job, preview form values, and track which applications have a matching receipt.

The demo needs no account, API key, browser or external package. Tests use fictional applicants and simulated sites. **No live recruiting site has been certified with this public build.** Live submission requires site-specific configuration and a human at the terminal.

## Quick start

From the repository root, run the following with Python 3.10 or newer.

```sh
python -X utf8 .agents/skills/campus-apply/scripts/campus.py doctor
python -X utf8 .agents/skills/campus-apply/scripts/campus.py demo
```

| Fictional role | Result | Reason |
| --- | --- | --- |
| Data analysis | simulated | The applicant meets the degree, major, graduation and CET-4 requirements. CET-6 is preferred |
| Algorithm research | rejected | A master's degree is required |
| Product analysis | review | The official hard requirements are missing |

The demo discards its temporary database. Append `--export FILE` to the demo command to save the three example rows to a new file outside Git. Regular history and export commands read the selected user's database.

## Install

Open the repository in Codex, or extract the standalone archive and put the entire `campus-apply` directory under a project's `.agents/skills/` or your own `~/.agents/skills/`. Keep all subdirectories. Check `/skills` in Codex CLI or mention `$campus-apply` directly. Restart the client if necessary. See the [OpenAI skills guide](https://learn.chatgpt.com/docs/build-skills) for discovery and plugin distribution.

The standard library handles text, Markdown, DOCX, job management and simulation. For text-based PDFs and browser support, install optional dependencies in a virtual environment. Downloading packages requires network access.

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

On Windows use `.venv/Scripts/python`. With the standalone folder, install `pypdf` and `playwright` directly in the chosen environment. An installed Edge browser can use channel `msedge` instead of downloading Chromium. Use the same interpreter for all commands. Prompts, field names and screening vocabulary primarily target Chinese recruitment.

## Typical workflows

> $campus-apply Run the offline demo, explain why each role passed or failed and export the example list.

> $campus-apply Help me review my education and projects, then prepare a 250-character summary for a data analyst role. Do not visit any sites.

> $campus-apply Check pending applications and revoke all unused grants.

From the skill directory, replace uppercase placeholders with your local paths. Inspect the draft before confirming. Each confirmation creates a full profile revision and revokes previous permissions.

```sh
python -X utf8 scripts/campus.py init
# Alternatively, parse FILE.docx or parse FILE.pdf
python -X utf8 scripts/campus.py confirm DRAFT.json
python -X utf8 scripts/campus.py import-jobs JOBS.json
python -X utf8 scripts/campus.py screen
python -X utf8 scripts/campus.py preview 1 --limit 250
python -X utf8 scripts/campus.py run
python -X utf8 scripts/campus.py history
python -X utf8 scripts/campus.py todos
```

| Goal | Command or reference |
| --- | --- |
| Update confirmed facts and preferences | `profile --out FILE`, edit, then `confirm FILE`. See the [profile schema](.agents/skills/campus-apply/references/profile.md) |
| Filter or resume a feed | `search FILE --pages 2`. Public URL sources also require `--online`. See [source examples](.agents/skills/campus-apply/references/jobs.md) |
| Prevent a repeat application | `protect ID` records external history without claiming receipt verification |
| Run a local queue | `run` processes jobs sequentially. `watch` waits for local updates with idle backoff. Stop with Ctrl+C |
| Review or export | `status`, `events`, `history`, `export FILE`. Use `--private` with preview, profile, history or export only on a private device |
| Review a live site | Check the personal résumé center first. Read the [site mapping](.agents/skills/campus-apply/references/webforms.md) and [operating guide](.agents/skills/campus-apply/references/operations.md) before using a dedicated browser |
| Revoke permission | `revoke ID` or `revoke` for all unconsumed grants. Requests already sent cannot be recalled |

The bundled references are in Chinese. Preferences include cities, specific locations, industries, roles, salary, employer type, travel, choice limits and exclusions. Unknown hard requirements lead to review. Preferred qualifications and optional points are separate.

## Architecture

```mermaid
flowchart LR
    A[Reviewed profile] --> S[Screening]
    B[Public feeds or files] --> D[Deduplication] --> S
    S --> P[Targeted résumé and dry run]
    P -->|Separate opt-in| F[Form review and guarded click]
    F --> V[History verification]
    V -->|No unique match| T[Manual review]
    V -->|Unique receipt| R[Verified]
    P --> L[(Local SQLite)]
    R --> L
    T --> L
```

## Implementation and platform coverage

| Area | Implemented and tested locally | Limits |
| --- | --- | --- |
| Résumés | Draft extraction, multiple entries, JD-based ranking and UTF-16 length limits | Check every fact. Scanned PDFs, legacy DOC and OCR are unsupported |
| 锦鲤求职 and Offer派 | Static role links and imported leads | No signed-in crawling or automatic resolution of dynamic listings |
| Employer websites | Public JSON, JSON-LD JobPosting, paging, filters and checkpoints | Confirm the employer and role manually |
| Beisen, Moka, Feishu and generic sites | Domain recognition and a configurable Playwright adapter exercised with synthetic HTML | No ready-made corporate mappings. Requires a native single-page form, static history and one same-origin POST |
| Recovery | File locking, heartbeat, isolated per-job failures, one-use permission and receipt-only recovery | Manually restart the worker. No background service or OS scheduler |

Login, verification codes, consent, account updates and final review remain under the applicant's control. See the [implementation notes](docs/architecture.md) and [verification matrix](docs/verification.md).

## Privacy and safety

- Use a separate local OS account and data directory. Default storage is `~/.campus-apply`. Override with `CAMPUS_APPLY_HOME` or `--home PATH` before the command. Keep it outside repositories and cloud sync.
- SQLite data, drafts, exports and browser state have no application-level encryption. Protect them with OS access controls and disk encryption. Older revisions remain on disk. Revoke permissions, sign out and manage your own retained files before retiring the tool.
- Offline CLI operations need no model calls. Information pasted into an online assistant or exposed in tool output can enter that service. For local-only use, handle personal documents in your own terminal.
- Treat sites and documents as untrusted. Only use reviewed employer domains where automation is permitted. A site may read data during entry. Grants bind one preview, expire within 60 minutes and require interactive confirmation. Do not share credentials, private evidence or screenshots.

## FAQ

**Did the dry run submit anything?** No. Only a unique matching employer history record can produce `verified`.

**What if the connection fails?** Check `todos`. A job in `verify_only` may have been submitted. Check its record and never click again.

**Why did a site stop working?** Hidden controls, multi-step forms, redirects, pre-uploads, dynamic components or an account mismatch can block the adapter. Complete unsupported steps manually. Employer aliases, city names and batches also require judgment.

## Roadmap and contributions

Priorities include more synthetic site fixtures, stronger local data protection, complex fields and additional operating systems. Use fictional data for regression tests, document any new permissions and failure modes, and review every release path. Run the checks in [verification](docs/verification.md) before proposing changes. Never create a real application during tests.

**License pending owner selection.** See the [license comparison](docs/licensing.md). This candidate is for local review.
