# Campus Apply

An open-source, multi-agent AI assistant for graduate job applications.

[简体中文](README.md)　·　**English**　·　[Roadmap (Chinese)](ROADMAP.md)　·　[Installation](#installation)　·　[Verification](docs/verification.md)　·　[Apache-2.0](LICENSE)

An Agent Skill for graduate recruitment in China. Describe the roles you want in plain language. Campus Apply organizes job leads, checks eligibility, prepares a résumé from verified facts, previews forms and reconciles application receipts.

**v0.4.2-alpha is a pre-release available on GitHub Releases for offline evaluation.** Offline previews are the default. Each write requires personal approval and final confirmation. A public job board was queried anonymously. All writes used synthetic pages and fictional profiles. Signed-in production writes remain unverified. [Verification record in Chinese](docs/verification.md)

**Resume safely** — Ask for progress using the same local directory. A missing, busy or incompatible journal means the history is unknown. Report job IDs, pending checks and verified applications separately. Office hosts cannot unlock online operations through consent.

**Upgrading** — Back up your existing journal and use it first. A conflicting or unreadable known journal blocks live enrollment. Check unresolved applications in the original workspace. Keep the protection markers. Other devices, unregistered legacy paths and manual applications still require your review. Both office packages enforce offline use in the core workflow.

For abbreviated commands in the reference files, add the actual host and environment before the subcommand. For local Codex, use `python -I -B -X utf8 scripts/campus.py --platform codex --environment local status`. Never substitute a different host.

## Pick your assistant

| Host | Install | Evidence |
| --- | --- | --- |
| [Doubao Work](docs/doubao.md) | Extract the doubao ZIP and import the folder containing SKILL.md | A, local offline workflow and session recovery only |
| [WorkBuddy Office](docs/workbuddy.md) | Upload the workbuddy ZIP in Skills | C, bilingual metadata and offline checks |
| [Codex](docs/alpha.md) | Universal package | B, project and user CLI discovery |
| [Qoder CN](docs/developer-agents.md#qoder) | Universal package | B, CLI project discovery |
| [TRAE CN SOLO](docs/developer-agents.md#trae) | Universal package, SOLO mode | C, filesystem layout |
| [CodeBuddy Code](docs/developer-agents.md#codebuddy) | Universal package | C, sign-in required to create a session |
| [Qwen Code](docs/developer-agents.md#qwen) | Universal package | B, registered in a new CLI session |
| [OpenClaw](docs/developer-agents.md#openclaw) | Disposable workspace only | C, experimental |

A covers the agreed local offline workflow in two client sessions. It does not establish support for live applications. B means partial client verification. C covers packaging or offline tests only. The two office packages limit operations to offline tasks. Windows users can run `Install.cmd` from the extracted universal package. Choose one client and an empty project. Ask for an offline demo using fictional data. The standalone HTML works without Python. Hosted conversations may require an account and consume credits. Check the [matrix](docs/compatibility.md) and [guide](docs/quickstart.md) in Chinese.

Use the installer to upgrade, uninstall, restore or roll back the code. Back up data separately. Each platform has its own data directory by default. Only explicitly approved local collaborators can import public jobs and view screening or progress. Grants and browser access stay with the owner. Cloud and unknown environments are limited to fictional demos and basic diagnostics. Model providers may receive tool output. Never paste credentials or real résumés into a chat.

## Continue a search

> Use $campus-apply to show pending receipts first, then the next five roles. Stay offline and do not submit anything.

The `brief` command returns a short handoff without reading résumé contents. Live actions require a complete posting reviewed in the last 24 hours, explicit confirmation that the job is open, a current preview and personal approval.

## Try it first

> Use $campus-apply to run the offline demo and give me a local interactive report. Do not sign in or create my profile.

The demo runs three fictional jobs through the actual screening and preview code. Select a role to see the reason, then expand the six-field form preview. Open `campus-apply-demo-v0.4.2-alpha.html` from the distribution or ask Codex to generate a new report.

| Job | Outcome | Reason |
| --- | --- | --- |
| Data analysis | Preview ready | Degree, major, cohort and CET-4 match. CET-6 is a preference |
| Algorithm research | Excluded | The minimum is a master’s degree. The fictional applicant has a bachelor’s degree |
| Product analysis | Review needed | The listing omits mandatory requirements |

**Actual submissions are zero.** The temporary demo database is discarded. No sign-in or internet access is required for the local scripts to run the demo.

## Installation

The following example targets Codex. Select your host above for platform-specific instructions.
For upgrades, stop the old foreground queue and back up the private data directory. From the new extracted package, `python scripts/setup_skill.py --user --upgrade` accepts only an unmodified v0.2.2, v0.3.0, v0.3.1-alpha, v0.4.0-alpha or v0.4.1-alpha install. It retains the previous copy in `campus-apply-backup-v<version>` beside `skills`. For project installs replace `--user` with `--project PATH`. Only reproducible Python caches are accepted. Use an empty project for other versions and local edits. Load only the new version before reopening the journal. Read-only commands never initialize or upgrade a journal. Have the original owner run `maintain` after a backup. Migration clears previous grants and keeps the application history.

Use a Skills-enabled Codex installation and Python 3.10 or later. The offline core uses the Python standard library. No personal developer account, separate API key, mailbox connection or custom network setup is required.

1. Verify `campus-apply-v0.4.2-alpha.zip` against `SHA256SUMS-v0.4.2-alpha.txt` and extract it. Developers can choose the complete `campus-apply-skill-v0.4.2-alpha.zip` source package instead.
2. Open the folder in Codex and say “Check the archive and its checksum, install campus-apply into my current project, check dependencies and run the demo offline.” Point out the checksum file if it is stored separately. The full source tree also contains a ready-to-discover project skill.
3. Start a new conversation with `$campus-apply` followed by your request. If the skill is missing, reopen the project or restart Codex.

<details>
<summary>Manual installation and optional features</summary>

From the extracted `campus-apply` directory, use your local Python launcher. On some systems that is `python3` or `py -3`.

```sh
python -B -X utf8 scripts/setup_skill.py --user
python -B -X utf8 scripts/campus.py --platform codex --environment local doctor
python -B -X utf8 scripts/campus.py demo
```

Replace `--user` with `--project PATH` to limit installation to one project. Only the reviewed inventory is copied. A different existing installation is left intact. You can also copy the directory to the project’s `.agents/skills/` or the user’s `~/.agents/skills/`. If `CODEX_HOME` is explicitly set, the user installer selects `skills/` under that directory. See [OpenAI's Skills documentation](https://developers.openai.com/codex/skills/).

The following commands download optional packages for PDFs, local encryption and browser operations into a dedicated per-user environment. Ask Codex to handle them if preferred.

```sh
python -I -B -X utf8 scripts/setup_skill.py --platform codex --prepare --feature pdf
python -B -X utf8 scripts/setup_skill.py --platform codex --environment local --run doctor
```

This example prepares PDF support only. Use `--feature encryption` separately. Only non-office hosts can request `--feature browser`, optionally with `--browser` for a Chromium download. Office hosts require local wheels. Basic offline use works without a prepared environment. For offline package installation use `--wheels PATH` with a trusted, complete set of compatible wheels. The desktop editor requires a graphical session and Tk. Some Linux distributions package Tk separately.

Ask for an offline browser startup check or use `doctor --check-browser msedge`. Other choices are `chrome` and `chromium`. This optional check uses a fresh session with a blank local page. A normal environment check does not open a browser.

</details>

## Everyday requests

| Tell Codex | Expected behavior |
| --- | --- |
| “Open the local editor so I can choose a DOCX file without sending contact details to chat.” | Review extracted fields and multiple education, internship and project entries locally |
| “Look for software roles in Shanghai or Hangzhou. No travel and at most two choices per company.” | Update preferences without changing other approved facts. Changes invalidate existing grants |
| “Keep my full history but show only the highest degree. Hide GPA and associate degrees.” | Set visibility on page three. Screening uses the full record. Required disclosures need review. Check original attachments separately |
| “Use the public OfferPai campus page. You may enter Shanghai, bachelor’s degree and software engineering. Check one page, then resume later.” | Read dynamic cards and details in a separate guest session and checkpoint completed pages |
| “Search the public index for Jinli and merge these two permitted result pages.” | Deduplicate sources and flag incomplete or approximate evidence |
| “Review the official posting and prepare a 300-character introduction for the first job.” | Select relevant, complete facts within the confirmed limit |
| “Keep previewing new jobs in the foreground. Leave uncertain receipts for review.” | Process jobs independently, back off when idle and only perform online checks with permission |
| “Stop, revoke outstanding approvals and export the summary to a private location.” | Request a safe stop, clear pending authority and write a new file outside Git |

## Platform support and evidence

- **v0.3.1-alpha** validates the current receipt status, tenant, write operation, endpoint and payload. Pagination preserves checkpoints when completeness is uncertain.
- The skill checks changes to known roles even when a new search would filter them out. Conflicting evidence tied to the same posting invalidates prior approval. Identifiers preserve punctuation and case. Possible legacy collisions require review.
- Preferred majors can remain leads. OfferPai cards without stable links use page-specific caching. Identical titles on consecutive pages do not stop a bounded scan.
- Counsellor and supervisor contacts stay separate. Education fields tied to a degree cannot take another degree’s school. GPA filtering handles full-width and spaced labels. Check free text and original attachments separately.
- A receipt needs completed history, the current role’s identifier, a submitted state and an independent reference. Notes and placeholder values cannot establish success.

- Local keyword and major checks can read the full JD and resume within a page. Changed cards invalidate cached details. Stable date labels allow up to six hours of reuse, other labels up to 15 minutes. Ask for a full refresh when needed.
- Conflicting claims require review and invalidate prior approval. Local and portal choices count together per person and employer. Exact overlaps count once. Loading, partial or ambiguous history requires manual review.
- Foreground offline previews can retry twice after transient interruptions. The remaining budget survives restarts. Site writes never retry automatically.

| Capability | Evidence | Boundaries |
| --- | --- | --- |
| Jinli (锦鲤求职) | Public search index sample and offline files | In line with the [service terms](https://jinliqiuzhi.com/terms/), use indexed summaries or authorized CSV, text, HTML and JSON. A separate callback supports future licensed providers |
| [OfferPai](https://www.offerpai.com.cn/jobs) (Offer派) | Earlier public read in v0.2.0. The visitor list returned HTTP 500 in this round | Explicit opt-in for sharing search terms. Dynamic scroll order can change |
| [Greenhouse](https://docs.greenhouse.io/job-board.html) | Public board GET verified this round | Local keyword and city filters, hosted listing links only, no writes |
| Employer sites | Offline feeds and an earlier public posting read | JSON, JSON-LD and single-posting evidence. Login challenges and unclear rules require review |
| Beisen, Moka and Feishu | Isolated synthetic tests. Sample Feishu detail returned HTTP 404 | Selected controls, steps mounted on one page, coded options, repeated rows, a single in-form résumé file, profile readback and receipt matching. Coverage varies by adapter |
| Local queue | Real local processes and simulated interruptions | SQLite, single-instance locking, heartbeat, incremental work, bounded retries, manual tasks, statistics and export |

## Architecture

```mermaid
flowchart LR
    A[Local agent] --> B[Local editor and approved facts]
    A --> C[Job sources and permitted files]
    C --> D[Deduplication and employer review]
    D --> E[Eligibility and preview]
    B --> E
    E --> F[(SQLite journal and queue)]
    F --> G[Portal adapters]
    G --> H[Read-only reconciliation]
    H --> F
```

```mermaid
flowchart TD
    A[Screen and check history] -->|Incomplete| B[Skip or review]
    A -->|Eligible| C[Review profile and remaining choices]
    C -->|Needs changes| D[Approve save and reopen profile]
    D -->|Matches| E[Preview application]
    C -->|Ready| E
    E --> F{Single-use grant and final confirmation}
    F -->|Declined| G[Stop]
    F -->|Approved| H[Record intent before one request]
    H --> I{Unique official receipt}
    I -->|Confirmed| J[Verified]
    I -->|Uncertain| K[Verify only, never resubmit]
```

## Settings and privacy

- Import a text-based PDF, DOCX, TXT or Markdown document. Review the draft before saving. Preferences include cities, specific locations, industries, roles, employer types, salary, travel, choice limits and exclusion terms. Preferences do not authorize writes.
- Each person should use a private local directory. The Codex default is `~/.campus-apply`. Override it with `CAMPUS_APPLY_HOME` or `--home PATH` before the command. Keep it outside repositories and shared or synchronized folders.
- **Storage starts in plain mode.** Before saving personal data, choose current-user protection on Windows or a cross-platform passphrase in the local editor. Encryption covers profile versions, staged edits, previews, receipt identifiers and new private exports. Job metadata, browser sessions, input documents and older backups remain outside this protection.
- Chat content may be processed by your model provider. Choose private files locally and never paste passwords or verification codes into chat. A site may read data as soon as it is entered. Inspect the employer, account, files and permissions before approving any write.

## FAQ and limitations

**Do I need to program?** Ask Codex to operate the tools. You review facts, resolve uncertain requirements and personally approve writes. The desktop interface and many portal labels are currently in Simplified Chinese.

**Why is the queue empty after screening?** Screening is a read-only query. Run previews to populate the queue and tasks. A new source for an existing role counts as an update. Missing criteria require the full employer posting.

**Does every recruiting portal work?** Arbitrary multi-page navigation, cross-origin sign-in, asynchronous pre-uploads, dynamic security fields and unknown widgets may require manual work. Complete challenges, consents, assessments and signatures yourself. Native macOS and Linux workflows and signed-in production transactions remain unverified.

**What if a request times out?** Ask for the journal and pending checks. After an uncertain write, only reconcile the official record. Never clear protections or resubmit. Revoking authority cannot recall a request already sent. Restart the foreground worker manually after exiting.

## Roadmap and contributions

Priorities include licensed sources, authorized site compatibility checks, more form components and native macOS and Linux tests. Contributions should use synthetic fixtures only. See [contributing](CONTRIBUTING.md), [security](SECURITY.md), [architecture](docs/architecture.md), [release notes](CHANGELOG.md) and [licensing](docs/licensing.md). Supporting technical guides are in Chinese.
