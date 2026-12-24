# Micro Blogger — Requirements (Phase 1)

**Status:** Draft for review  
**Source of vision and scope:** the root `README.md`  
**This file:** `docs/requirements.md`  
**Scope of this document:** Functional and non-functional requirements for the Phase 1 proof of concept, including data and configuration contracts for the Story Generator and the Blogger.

Decisions previously marked **Proposed** that were not commented on in review are treated as **accepted**. Section 11 records confirmed decisions, including answers given in the last revision.

**Revision 4 (multi-character blogging).** Several characters of one story can now blog from one project, on one shared account or on one account each, and react to each other's posts. The new requirements are in section 15. Where an earlier section says "the character" or "the account", read "each character" and "that character's account". `generation-request.yaml` is merged into `project.yaml` (sections 4 and 7.3).

**Revision 5 (Project Manager and schedule catch-up).** A GUI app, the Project Manager (`mb-gui`), becomes the main way to use the tools: section 16. The Blogger no longer lets late posts shift the story; missed entries are caught up (BL-11, BL-12, BL-30, BL-32, BL-33). New core features: a character can be disabled (MC-35), the posts can be written in the language of the source (SG-27), the generator suggests a check interval (SG-28), and the cost estimate uses an operator price file (SG-29). The changes are listed in section 14.

---

## 1. Purpose

Micro Blogger is a Python application that automatically publishes short blog posts on social media. Posts describe events from a predefined story, written from the perspective of a character.

Phase 1 exists to experiment with automated storytelling through microblogging and to observe how audiences interact with a character and that character’s story.

Stories and posts are defined or generated in advance. The application publishes them according to a predefined schedule.

---

## 2. Scope

### 2.1 In scope (Phase 1)

- One or more characters per story (section 15).
- One manually created Bluesky account per character, or one account shared by all characters (story modes, section 15.1).
- Story content and relative publication offsets generated in advance (not invented at publish time).
- Automatic publishing according to the predefined schedule, once the operator sets a publication origin. The Blogger is invoked periodically (by the Project Manager, by `scripts/publish_until_done.py`, or by the OS) and must exit when it is too early to publish. The Blogger itself has no wait loop; the periodic checks live in the Project Manager and the script (revision 5).
- A local GUI app, the **Project Manager**, that lists several project folders, shows their status, edits their configuration in forms, offers the operator features of the tools as buttons, and runs projects (section 16).
- Python as the primary language.
- Two independent utilities: Story Generator and Blogger.
- A platform-independent publishing interface, with Bluesky as the first adapter.
- Structured YAML files for generation requests, generated posts, publishing configuration, publication status, and generator **cache** (saved AI analysis per stage).
- One dedicated **project folder** per blog project, holding all of that project’s files.

### 2.2 Out of scope (Phase 1)

The following must not be required or implemented in Phase 1:

- Several stories in one project folder. (Several project folders running at the same time, each with its own story, are in scope through the Project Manager, section 16.)
- Replies to the audience (people who are not story characters), and any reaction generated at the moment of publication. Reactions between story characters are generated in advance (section 15).
- Additional publishing platforms (Threads, Tumblr, Mastodon, Micro.blog, and others).
- Audience analytics (followers, likes, replies, reposts).
- Generating posts at the moment of publication.
- A hosted service, a web UI reachable from other machines, or an always-on cloud architecture. The Project Manager is a local app: its browser page is served on `127.0.0.1` only (section 16). Publishing while the Project Manager is closed is left to the operator (cron job, scheduled task, cloud service).
- A “brief only” generation mode with no source document (source is always a dedicated file).

Future ideas in the root `README.md` (section "Future possibilities") are recorded only as context. They must not expand Phase 1 unless this requirements document is updated and approved.

Repeating a completed blog after a delay is a desired **future** capability. Phase 1 must support it with relative offsets in the Story Chronicle and a ledger **reset**, without implementing a full “replay campaign” product.

### 2.3 Goals

| ID | Goal |
| --- | --- |
| G-1 | Produce a chronological series of original microblog posts in the voice of one character, from a dedicated source document. |
| G-2 | Publish those posts on Bluesky at (or as close as practical to) their scheduled times, without duplicates under normal ledger operation. |
| G-3 | Keep story content, operational configuration, and credentials separate. |
| G-4 | Keep the proof of concept simple; prefer small design choices that avoid later rework over unused abstraction. |

---

## 3. Users and usage

Phase 1 has a single operator: the person who prepares the story and runs the utilities.

Typical workflow:

1. The operator creates a **project folder** containing a source document and a **Project Configuration** (`project.yaml`): the story, the characters and their accounts, the schedule and the generation settings.
2. The operator runs the **Story Generator** on that folder, which produces a **Story Chronicle**.
3. The operator reviews and may edit the Story Chronicle by hand.
4. The operator completes the publishing settings of the Project Configuration (publication origin, dry run).
5. The operator runs the **Blogger** on that folder, which publishes due entries and records publication status in the **Publication Ledger**.

The two utilities must be usable independently. Regenerating or editing a chronicle must not require the Blogger. Publishing must not require the Story Generator to be present or to call an AI service.

---

## 4. Official names and artifacts

Each blog project lives in its own directory. That directory contains all project files listed here (plus the source document and log files). Standard names:

| Artifact | Official name | File name | Role |
| --- | --- | --- | --- |
| Input of both utilities | Project Configuration | `project.yaml` | The story, the source, the characters and their accounts, the story mode, the schedule, the content and generation settings, and the publishing settings. Since revision 4 it also holds what the Generation Request (`generation-request.yaml`) held; that file no longer exists. |
| Source text | Source Document | path given in the Project Configuration (file in the project folder) | Dedicated source file the generator reads: plain text (`.txt`) or EPUB (`.epub`), detected by file extension. Always required. |
| Story Generator output / Blogger story input | **Story Chronicle** | `chronicle.yaml` | Generated posts, reactions between characters, and relative publication offsets. Data contract between the two utilities. |
| Blogger runtime state | Publication Ledger | `publication-ledger.yaml` | Which chronicle entries have been published or failed, or were reset to unpublished. |
| Generator log | Generator log | `generator.log` | File log for Story Generator runs on this project. |
| Blogger log | Blogger log | `blogger.log` | File log for Blogger runs on this project. |
| Generation prompts | Prompt files | `prompts/` in the application repository (not the blog project folder) | One editable file per generator stage (see section 5.1). |
| Stage 1 cache | Chapter analysis cache | `cache-chapter-analysis.yaml` | Saved AI return from stage 1. Reuse on later generator runs. |
| Stage 2 cache | Story planning cache | `cache-story-planning.yaml` | Saved AI return from stage 2. Reuse on later generator runs. |
| Stage 3 cache | Blog generation cache | `cache-blog-generation.yaml` | Saved AI return from stage 3. Reuse on later generator runs. |

YAML is required for the structured artifacts above because comments are allowed in the file (operator notes, warnings, disabled options).

The Publication Ledger is a separate file from the Story Chronicle so that regenerating or editing posts does not erase publication history, and so story content stays free of operational state.

Example layout (also used for tests):

```text
test_data/the_gift_of_the_magi/
  TheGiftOfTheMagi.txt
  chronicle.yaml
  project.yaml
  publication-ledger.yaml
  cache-chapter-analysis.yaml   # created by the Story Generator (stage 1)
  cache-story-planning.yaml     # created by the Story Generator (stage 2)
  cache-blog-generation.yaml    # created by the Story Generator (stage 3)
  generator.log                 # created at runtime by the Story Generator
  blogger.log                   # created at runtime by the Blogger
```

Utilities take the project folder as their primary path argument. They resolve the standard file names inside that folder.

---

## 5. Story Generator

### 5.1 Purpose

A Python utility that uses an AI agent (OpenAI Agent SDK) to analyze a source document and produce original posts from the selected character’s perspective, plus a relative publishing schedule.

Implement this as **one** command-line utility (one pipeline: read request → generate → write chronicle). Do not split into multiple programs in Phase 1.

Internal work is three sequential **stages**. Each stage has its own prompt file and its own model id so cost and quality can be controlled separately:

| Stage | Name | Purpose | Default model | Recommended when more analysis is needed |
| --- | --- | --- | --- | --- |
| 1 | Chapter analysis | Process the source (for example chapter by chapter). Extract significant events. Record characters, locations, relationships, and chronology. Update a running story summary. | `gpt-4o` | `gpt-6.2-sol` |
| 2 | Story planning | Review the overall story. Identify major narrative arcs. Decide how many posts to generate and when (offsets, frequency, `allowed_hours`). Ensure a coherent progression. | `gpt-4o` | `gpt-6.2-astra` |
| 3 | Blog generation | Generate individual posts. Maintain the character’s voice. Respect what the character knows at each point in time. Write structured Story Chronicle entries. | `gpt-4o` | `gpt-6.2-sol` |

`gpt-4o` is the default for tests and ordinary runs. The operator may choose other models per stage (examples: `gpt-5.5`, `gpt-5.6-sol`, `gpt-6-luna`, `gpt-6.2-sol`, `gpt-6.2-astra`).

Prompt text for each stage lives in a **dedicated file** in the application repository (easy to open, read, and edit). Prompts must not be buried only inside Python strings.

Each stage’s AI return (the analysis it produced) **must be saved to a cache file** in the project folder (section 4). These files are cache data for future re-runs: if the cache file for a stage already exists, that stage’s AI call is skipped and the file is reused. To force a stage to run again, the operator deletes that stage’s cache file. The Story Chronicle is not a cache; it remains the Blogger data contract and is written at the end of a successful generator run from stage 3’s result (live or cached).

### 5.2 Inputs

The utility shall accept (see also section 8.1):

- Path to the **project folder** (required).
- Generation Request, Source Document, and output chronicle resolved from that folder.

It shall not require network access to a publishing platform. It may use the network for the AI provider, and for research only when `allow_research` is true.

### 5.3 Source material

Phase 1 always uses a **dedicated source file**. There is no brief-only mode and no embedded full story in the Generation Request.

The Generation Request points at that file (`source.document_path`, relative to the project folder). The agent analyzes that text plus the request metadata. Supported formats: plain text (`.txt`) and EPUB (`.epub`). For EPUB, the generator extracts the text of the book's content documents in reading order before stage 1. The EPUB file is the source; no extracted copy is stored in the project folder.

If `generation.allow_research` is true, the agent may also use web research. That can introduce facts that are not in the source file; the request file must warn the operator (see section 7.1).

### 5.4 Functional requirements

| ID | Requirement |
| --- | --- |
| SG-1 | Read a Generation Request file and validate it against the schema in section 7.1. Reject invalid requests with a clear error; do not generate a partial chronicle. |
| SG-2 | Read the referenced source document (plain text or EPUB, §5.3) and ground posts in that material. |
| SG-3 | Use the source document (and research only if `allow_research` is true) to establish a coherent event sequence. |
| SG-4 | Produce **original** posts. Posts are written from the character’s first-person (or otherwise specified) perspective. They must not be long verbatim excerpts of copyrighted or source text. Short attributed quotes are allowed only if the request’s content guidelines permit them. |
| SG-5 | Limit each post to a maximum of 300 characters unless the request specifies a different `max_post_length`. This keeps posts suitable for microblogging; Bluesky’s limit is higher, but Phase 1 should stay concise. |
| SG-6 | Assign each post a unique stable identifier within the chronicle (`entry_id`). |
| SG-7 | Assign each post a **relative** publication offset from time zero (the first published item is offset zero). Offsets must respect frequency and scheduling constraints from the request, including `allowed_hours` when set. Wall-clock datetimes are not stored in the chronicle. |
| SG-8 | Order posts so that in-story chronology is consistent: later events must not receive an earlier offset than earlier events. |
| SG-9 | Cover the source narrative at the requested **frequency** (and `max_posts_per_calendar_day` / `allowed_hours` when set) as closely as practical. `allowed_hours` applies **only during generation**, as a hint for choosing offsets (human posting hours). The Blogger does not shift due times to those hours. There is no separate “maximum total posts” quota. If the source cannot support a post at the next scheduled slot without inventing events, skip that slot, generate fewer posts, and record the shortfall in chronicle metadata. |
| SG-10 | Write a Story Chronicle file that conforms to the schema in section 7.2. |
| SG-11 | Be idempotent at the file level: a successful run overwrites the chronicle at the standard path; it does not append to an existing chronicle. |
| SG-12 | Log progress (stage, errors, cache hit or miss, and for each AI call the model and the settings used) to the console and to `generator.log` in the project folder. Do not log API keys or secrets. |
| SG-25 | After a successful AI call for a stage, write the returned analysis to that stage’s cache file (section 7.5). Do not leave a partial cache file on failure. |
| SG-26 | If a stage’s cache file exists, skip the AI call for that stage and load the file. If the cache file exists but is invalid, fail with a clear error (the operator may delete it and re-run). |
| SG-27 | **Language of the source (revision 5).** `content.language` accepts a language code (for example `en`, `fr`) or the value `source`. With `source`, every stage is told to write every post and every reaction in the language of the source text; the model detects the language and the code does not check it. A `project.yaml` without the field keeps the default `en`, so existing projects do not change. The project template uses `source`. |
| SG-28 | **Suggested check interval (revision 5).** When the generator writes the chronicle, it also writes `suggested_check_interval` (whole minutes) in the chronicle's `generator` block: half of the 10th percentile of the gaps between consecutive entries of kind `post` (reactions ignored), rounded down to a multiple of 5 minutes, then limited to 5–60 minutes. With fewer than two posts it is 60. The Blogger ignores it. The Project Manager and `publish_until_done.py` show it limited to the project's current `publishing.catch_up_after` in whole minutes (30 by default; at least 1, section 7.3), so that following the suggestion never makes on-time entries count as missed (BL-32). The limit is applied when the value is shown, not stored, because a publishing setting never changes generated content (MC-5). A chronicle without the field (written before revision 5) shows no suggestion until the generator writes the chronicle again. |
| SG-29 | **Price file (revision 5).** The cost estimate (`estimated_usd` in `generation-usage.yaml` and the end-of-run line of `mb-generate`) uses the operator's price file `ongoing_blog/prices.yaml` in the repository folder: per model, input and output price in USD per million tokens. It replaces the price table in the code. A missing file, an invalid file (with a warning) or a model without a price gives no estimate (null), never an error. The file is not committed (git-ignored). |

### 5.5 Chronology, gaps, conflicts, and consistency

| ID | Requirement |
| --- | --- |
| SG-13 | Treat the Generation Request’s scheduling constraints (`frequency`, optional `max_posts_per_calendar_day`, optional `allowed_hours`) as the authority for **offsets at generation time**. Optional in-story dates in the request or source are narrative context only; they do not set wall-clock publish times. The Blogger treats `publishing.origin` as exact time zero and does not re-apply `allowed_hours`. |
| SG-14 | If the source gives a sequence of events, assign increasing offsets that respect frequency constraints. Do not invent dates or events to fill the calendar. |
| SG-15 | If information is missing, do not fabricate plot facts and do not write a post from “what the character would reasonably know.” Omit the event, compress the schedule, and record the gap in `generation_notes` on the chronicle or on individual entries. |
| SG-16 | If the source and optional research conflict, prefer: (1) constraints in the Generation Request, then (2) the source document, then (3) a primary source named in the request if any. Record the conflict and the choice in `generation_notes`. Do not blend conflicting facts into a single invented version. |
| SG-17 | Maintain character consistency: voice, knowledge, and attitude must match `character` in the request. The character must not refer to events that have not yet occurred in the chronicle’s in-story timeline. Knowledge is limited to the source (and allowed research), not to speculation. |
| SG-18 | The character must not break the fourth wall about being a bot or an AI unless the content guidelines explicitly allow it. |
| SG-19 | Stages 1–2 produce analysis that is stored in cache files (SG-25). The Story Chronicle remains the only data contract with the Blogger. Cache files are generator artifacts, not Blogger input. |

### 5.6 AI usage

| ID | Requirement |
| --- | --- |
| SG-20 | Use the OpenAI Agent SDK for analysis and content generation. |
| SG-21 | API base and credentials for the AI provider come from the environment or a local secrets mechanism, not from the Story Chronicle. The Generation Request **must** name a model id for each stage (`generation.models`). Missing stage keys default to `gpt-4o`. Files must not contain API keys. |
| SG-22 | Research tools (web search or equivalent) are allowed only when `generation.allow_research` is true, and only as needed to clarify public facts or chronology related to the source. Not built yet: the generator refuses `allow_research: true` (design §14, item 9). |
| SG-23 | The operator must be able to run generation without publishing anything. |
| SG-24 | Each of the three stages loads its instructions from a dedicated prompt file. Changing a prompt must not require editing Python except to point at a new path if the file is moved. |

---

## 6. Blogger

### 6.1 Purpose

A Python utility that reads a Story Chronicle and publishes entries when their scheduled time is reached. Phase 1 target platform: Bluesky.

Implement as one command-line utility **invoked periodically**: by the Project Manager (section 16), by `scripts/publish_until_done.py`, or by the OS. The process must **exit** when it is too early to publish (no unpublished entry is due yet). It must not sleep until the next due time. The Blogger has no built-in wait loop and no distributed worker system; the periodic checks belong to its callers.

### 6.2 Inputs

The Blogger shall accept the path to the **project folder**. It reads Project Configuration, Story Chronicle, and Publication Ledger from that folder (see section 8.1).

### 6.3 Functional requirements

| ID | Requirement |
| --- | --- |
| BL-1 | Read and validate Project Configuration (section 7.3). Fail fast on invalid config. |
| BL-2 | Read and validate the Story Chronicle (section 7.2). Fail fast if the chronicle is missing or invalid. |
| BL-3 | Load the Publication Ledger if it exists; create it if it does not. |
| BL-4 | Never publish credentials, the Generation Request, or internal notes as posts. |
| BL-5 | Compute each entry’s due time as `effective origin + publish_after`, where effective origin = `publishing.origin` + ledger `time_adjustment` (BL-30). `origin` is exact time zero; do not shift to `allowed_hours`. Select entries whose due time is less than or equal to the current UTC time and that are not `published`, in order (BL-6, BL-11–BL-13), with the spacing of missed entries (BL-32). If none are due, log that it is too early and exit successfully without publishing. |
| BL-6 | Publish eligible entries in chronicle order (`publish_after`, then `entry_id`). |
| BL-7 | After a confirmed successful publish, record the entry in the Publication Ledger with platform post identifier, UTC timestamp, and status `published`. |
| BL-8 | Do not publish an entry that the ledger already marks `published` for the same chronicle identity and `entry_id`. |
| BL-9 | Use a publishing interface that does not embed Bluesky-specific types in the core loop. Bluesky is an adapter behind that interface. |
| BL-10 | Support exactly one platform adapter in Phase 1: Bluesky. Selecting any other platform in config must fail with a clear error. |

### 6.4 Missed times, delays, retries, duplicates

| ID | Requirement |
| --- | --- |
| BL-11 | If the Blogger is not running at a scheduled time, the entry remains eligible and is published on a later run, in order. Its lateness does not move the schedule (BL-30); a missed entry is caught up (BL-32). |
| BL-12 | Entries are never skipped and never published out of order. An overdue entry is published on the next run; when it is missed (BL-32), it is caught up with a spacing. Lateness is never added to the time adjustment by itself (BL-30); only `--shift-missed` moves the schedule (BL-33). There is no `max_lateness` setting. Entries placed before the last published entry are held back (MC-29). |
| BL-13 | Do not reorder posts to “skip ahead” in the story. Catch-up still publishes in schedule order. |
| BL-14 | Transient publish failures (network, rate limit, 5xx) shall be retried: up to 3 attempts per run, waiting 5 s before the second attempt and 15 s before the third; if still failing, record `failed` with the error summary and retry on a later run until success or operator intervention. Every error must be shown on the console and written to the project log file. |
| BL-15 | Permanent failures (authentication rejected, post too long, invalid content) shall be recorded as `failed` with a reason and **not** retried indefinitely without a change. Do not retry the same payload more than once per run after a permanent error; operator must fix content or config. Show and log the error as in BL-14. |
| BL-16 | Duplicate prevention is the Publication Ledger only. A crash after a successful post but before the ledger write may cause a duplicate. That is acceptable for Phase 1 (it can happen in ordinary social posting). Do not implement API idempotency keys or timeline scraping. |
| BL-17 | Stop the run after a publish failure so story order is preserved; retry from the failed entry next time. |
| BL-32 | **Catch-up of missed entries (revision 5).** An unpublished entry that can be published (its character is listed and enabled, MC-24, MC-35; not held back, MC-29) and whose due time is more than `publishing.catch_up_after` in the past (default `30m`) is **missed**. A run publishes missed entries in order, at most one per `publishing.catch_up_spacing` (default `10m`), counted from the last publish time recorded in the ledger (at once when the ledger records no publish yet), until no entry is missed any more; then normal publishing (BL-5) resumes. After a run publishes a missed entry it stops; the next run continues (so with a check interval longer than `catch_up_spacing`, one missed entry goes out per check). In MM mode reactions are spaced like any missed entry. An entry that is due but not missed (late by less than `catch_up_after`, the normal delay between two checks) is published at once, as before. Both settings are durations in `project.yaml` (section 7.3). |
| BL-33 | **Shift instead of catch-up (revision 5).** `mb-blog PROJECT_DIR --shift-missed` adds the lateness of the first missed entry to the ledger's `time_adjustment` once, so the rest of the story moves by that time and nothing is posted in quick succession. It publishes nothing. When no entry is missed, it changes nothing and says so. It is refused in a dry run. |

### 6.5 Publishing interface (requirements, not class design)

The core Blogger must depend on this behavior, not on Bluesky APIs:

| ID | Requirement |
| --- | --- |
| BL-18 | `publish(text) -> PublishResult` with at least: success flag, platform post id, error code/message. |
| BL-19 | `healthcheck()` or equivalent: verify credentials and connectivity **without posting**. Exposed to the operator as `--testconn` (section 8.1). |
| BL-20 | The Bluesky adapter is responsible for: session/auth, mapping text to a Bluesky post, calling the Bluesky API, translating API errors into the common result. |
| BL-21 | The adapter must not decide scheduling, catch-up, or ledger updates. |

### 6.6 Authentication and secrets

| ID | Requirement |
| --- | --- |
| BL-22 | Credentials must not appear in the Story Chronicle. |
| BL-23 | Credentials must not be committed to source control. |
| BL-24 | Project Configuration references environment variable names (or a local secrets file path ignored by git), for example Bluesky handle plus app password via `BLUESKY_HANDLE` and `BLUESKY_APP_PASSWORD`. |
| BL-25 | The Blogger must refuse to start a publish run if required credentials are missing. `--testconn` may run in order to report that they are missing. |
| BL-26 | Logs and error messages must not print secrets. Diagnostic dumps from `--testconn` must redact passwords, tokens, and app passwords. |

### 6.7 Ledger reset

| ID | Requirement |
| --- | --- |
| BL-27 | A command-line **reset** restores the ledger to a first-run state: every entry becomes `unpublished`, including those that were `published` or `failed`. Clears `published_at`, `platform_post_id`, `attempts`, and `last_error` as appropriate, and sets `time_adjustment` to `0s`. Used for tests and for restarting a blog after completion. |
| BL-28 | Reset does not modify the Story Chronicle or the source document. |
| BL-29 | Reset is a Blogger option `--reset-ledger`. It is not the default publish run. It **must** also be given `--yes`; without `--yes` the Blogger must refuse to reset and exit with an error. It also refuses while the ledger records posts still on the platform (not marked deleted by `--delete-posts`, MC-30), because the next run would publish them a second time. |
| BL-30 | **Time adjustment (revision 5: a fixed shift).** Entries are never skipped. Each entry is due at `effective origin + publish_after`, where effective origin = `publishing.origin` + ledger `time_adjustment`. The schedule never moves by itself: a late publish does **not** change `time_adjustment` (until revision 4 it added its lateness). `time_adjustment` changes only through `--shift-missed` (BL-33) and `--reset-ledger` (BL-27). An existing ledger keeps its current value as a fixed shift. Before each publish, the entry is re-checked against the schedule, so one run never publishes entries the schedule has not yet reached. `publishing.origin` in `project.yaml` is never changed by the Blogger. `time_adjustment` starts at `0s`. |
| BL-31 | **Accelerated dry run.** `--dry-run` (or `dry_run: true`) processes the chronicle without the timeline: every entry is listed in chronicle order, regardless of ledger status, and processed one after another with no waiting and no backoff. It validates the chronicle, config, and ledger as a normal run does. It calls no platform API and writes nothing (no ledger changes, no `time_adjustment`; the ledger is not created if missing). It writes each entry's would-be text to the console and `blogger.log`. It does not require `publishing.origin` or credentials. |

---

## 7. Data and configuration contracts

Conventions:

- Encoding: UTF-8.
- Durations: human-readable strings such as `0s`, `12h`, `1d`, `48h`.
- Wall-clock timestamps (origin, log lines, `published_at`): ISO 8601 with timezone, stored in UTC with a `Z` suffix.
- Unknown fields: consumers should ignore unknown fields so the schema can extend later.
- Version: each file has `schema_version` (integer). Phase 1 uses `1`.

### 7.1 Generation Request (merged into `project.yaml` in revision 4)

Revision 4 merges this file into the Project Configuration (section 7.3, section 15.2). The settings below keep their meaning and their names, as sections of `project.yaml`; `character` is replaced by the `characters` list. The example is kept as the reference for the settings.

```yaml
schema_version: 1
story:
  id: "gift-of-the-magi-della"   # stable slug; used in chronicle metadata
  title: "The Gift of the Magi"
  description: "Della's Christmas Eve in the $8 flat."
source:
  document_path: "./TheGiftOfTheMagi.txt"  # required; dedicated file in the project folder; .txt or .epub
character:
  name: "Della"
  identity: "Della Dillingham Young; young wife in a poor New York flat, Christmas Eve."
  perspective: "first_person"
schedule:
  # Offsets in the chronicle, not wall-clock dates. Time zero = first post.
  # allowed_hours is used only by the Generator when choosing offsets.
  timezone: "UTC"
  frequency: "12h"                      # duration between slots, e.g. 12h, 1d
  max_posts_per_calendar_day: 3         # optional cap per calendar day of the offset timeline
  allowed_hours: [8, 12, 18]            # optional; hours in timezone; generation only
content:
  language: "en"
  writing_style: "Warm, impulsive, intimate; period flavor of O. Henry without pastiche overload."
  guidelines:
    - "Do not spoil events beyond the current in-story moment."
    - "Do not invent facts absent from the source document."
  max_post_length: 300
generation:
  # One model per stage (cost and quality control). Omitted keys default to gpt-4o.
  models:
    chapter_analysis: "gpt-4o"          # recommended for heavier analysis: gpt-6.2-sol
    story_planning: "gpt-4o"            # recommended for heavier analysis: gpt-6.2-astra
    blog_generation: "gpt-4o"           # recommended for heavier analysis: gpt-6.2-sol
  # If true, the agent may use the internet. That can mix in facts that are
  # not in the source document. Prefer false unless you intend that.
  allow_research: false
```

Validation rules:

- `story.id` is required, URL-safe, unique for the operator’s project.
- `source.document_path` is required and must be a readable file (typically inside the project folder). Its extension must be `.txt` or `.epub`; other extensions are rejected (ERR-1).
- `generation.models` may omit keys; each missing stage defaults to `gpt-4o`. If the `models` map is present, every specified value must be non-empty.
- At least one of `frequency` or `max_posts_per_calendar_day` is required.
- `allow_research` defaults to false. It may be true while still using a source document.

### 7.2 Story Chronicle (`chronicle.yaml`)

This is the **data contract** between Story Generator and Blogger.

Publication times are **deltas from a starting point**. The first item to publish is time zero (`publish_after: 0s`). The Blogger adds these offsets to `publishing.origin` in Project Configuration. Origin is exact; the Blogger does not snap times to `allowed_hours`. Generation does not know when the operator will start (or restart) the blog.

```yaml
schema_version: 1
story:
  id: "gift-of-the-magi-della"
  title: "The Gift of the Magi"
  character_name: "Della"
generated_at: "2026-12-02T18:00:00Z"
content:
  language: "en"
  max_post_length: 300
generator:
  notes: "Covered the full short story. No invented scenes."
entries:
  - entry_id: "e-0001"
    publish_after: "0s"                 # time zero; first post
    text: "One dollar and eighty-seven cents. Tomorrow is Christmas, and I still have nothing worthy of Jim."
    in_story_time: "Christmas Eve, afternoon"   # optional, free text
    notes: null                                 # generation notes; Blogger must ignore
  - entry_id: "e-0002"
    publish_after: "12h"
    text: "Madame Sofronie counted my hair like grocery. Twenty dollars. I did not let myself think until I was back on the stair."
    in_story_time: "Christmas Eve, after the sale"
    notes: null
```

Validation rules:

- `entries` may be empty only if generation found no publishable events; the Blogger then publishes nothing.
- `entry_id` values are unique within the file.
- `text` is non-empty and must not exceed `content.max_post_length` when that field is present (copied from the request so the Blogger can reject oversize posts before calling the API).
- `publish_after` is a duration relative to publication origin. The first entry in publication order must be `0s` (or equivalent zero). Values must be non-decreasing in file order. File order is the publication order.
- Blogger publishes only `text`. It must ignore `notes`, `in_story_time`, and `generator`.
- Revision 4 (`schema_version: 2`) adds the characters, the kind of each entry (post or reaction), and its target. See section 15.3.

### 7.3 Project Configuration (`project.yaml`)

Revision 4: `schema_version: 2`. The file also holds the generation settings of section 7.1 and the characters (section 15.2). `account` is replaced by the account fields of each character. The example below shows the publishing part as in revision 3; the full revision-4 example is in section 15.2.

```yaml
schema_version: 1
platform: bluesky
account:
  handle_env: "BLUESKY_HANDLE"
  app_password_env: "BLUESKY_APP_PASSWORD"
  service_url: "https://bsky.social"    # optional override
publishing:
  # Wall-clock time zero (exact). Entry due time = origin + publish_after.
  # Required for a publish run; the Blogger must not invent or write back an origin.
  origin: "2026-12-10T08:00:00Z"
  dry_run: false                        # if true, same as --dry-run (BL-31)
  catch_up_after: "30m"                 # revision 5: a due entry older than this is missed (BL-32)
  catch_up_spacing: "10m"               # revision 5: at most one missed entry per this time (BL-32)
```

Validation rules:

- `platform` must be `bluesky` in Phase 1.
- `chronicle.yaml` must exist in the project folder at runtime except for `--testconn`, which may run without a chronicle.
- `publishing.origin` is required for a publish run. If it is missing or empty, the Blogger fails the run with a clear error. It does not default to “now” and does not write origin back into `project.yaml`.
- `dry_run: true` (or `--dry-run`) runs the accelerated dry run (BL-31): nothing is published and nothing is written to the ledger. The would-be posts are written to the console and `blogger.log`. A dry run does not require `publishing.origin`.
- Revision 5: `publishing.catch_up_after` must be at least `1m`; the configuration check refuses a shorter value (ERR-1). `publishing.catch_up_spacing` may be `0s`: no spacing beyond one missed entry per check (BL-32).

### 7.4 Publication Ledger (`publication-ledger.yaml`)

```yaml
schema_version: 1
story_id: "gift-of-the-magi-della"
time_adjustment: "0s"          # fixed shift; changed only by --shift-missed and --reset-ledger (BL-30, BL-33)
entries:
  e-0001:
    status: published          # unpublished | failed | published
    published_at: "2026-12-10T08:00:12Z"
    platform: bluesky
    platform_post_id: "at://did:plc:.../app.bsky.feed.post/..."
    attempts: 1
    last_error: null
  e-0002:
    status: unpublished
    published_at: null
    platform: bluesky
    platform_post_id: null
    attempts: 0
    last_error: null
```

Rules:

- Keyed by `entry_id`.
- If `story_id` does not match the chronicle’s `story.id`, the Blogger must stop and report a mismatch (prevents applying the wrong ledger to a new story).
- Status values: `unpublished`, `published`, `failed`. Absence of an `entry_id` is treated as `unpublished`.
- `published` is terminal for duplicate prevention until reset.
- `failed` is retryable unless the error is classified permanent (see BL-15).
- `--reset-ledger --yes` sets all entries to `unpublished` (including former `failed`) without deleting the file, and sets `time_adjustment` to `0s`.
- `time_adjustment` (default `0s`) is written only by the Blogger: `--shift-missed` adds to it (BL-33), `--reset-ledger` sets it to `0s`. A publish never changes it (BL-30, revision 5).
- Revision 4: each entry also records `platform_post_cid` (the content id that replies, quotes, likes and reposts need to point to a post) and `character`. For a like, a repost or a follow, `platform_post_id` is the id of that record on the platform.

### 7.5 Generator cache files

Cache files live in the project folder. Exact `payload` shape is a design concern; Phase 1 requires that each file is YAML, human-readable, and sufficient to skip the corresponding AI call.

```yaml
schema_version: 1
stage: chapter_analysis          # chapter_analysis | story_planning | blog_generation
model: "gpt-4o"                  # model actually used when the cache was written
generated_at: "2026-12-02T21:00:00Z"
parameters: {}                   # model settings used for the AI call (for example temperature, max output tokens, tools)
payload: {}                      # stage-specific analysis; must be enough to continue the pipeline
```

Rules:

- Standard names: `cache-chapter-analysis.yaml`, `cache-story-planning.yaml`, `cache-blog-generation.yaml`.
- `parameters` records every setting passed to the AI call, so a cached result can be compared with a new run.
- Temperature: the generator sends a temperature only to models whose names start with `gpt-4` (for example `gpt-4o`), at the value in `agent_runner.py`. Other models (for example `gpt-6-luna`) reject that setting with HTTP 400, so it is not sent to them and `parameters.temperature` is recorded as `null`. The rule is in `generator/agent_runner.py` (`_temperature_for`), and this note records the decision.
- Existence of a valid file means skip that stage’s AI call.
- The Blogger must ignore cache files.
- Deleting a cache file is the Phase 1 way to regenerate that stage. A later `--refresh-cache` flag is not required.

---

## 8. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-1 | Language: Python. Version to be chosen in design; prefer a currently maintained 3.x release. |
| NFR-2 | Dependencies should stay few: OpenAI Agent SDK, a Bluesky client library, a YAML parser (PyYAML), a comment-keeping YAML writer for `project.yaml` (`ruamel.yaml`, revision 5), a schema validation library (pydantic), an EPUB reader (`ebooklib`), a `.env` loader (`python-dotenv`), the GUI library of the Project Manager (NiceGUI, revision 5), pytest, and the Python standard library. All are normal dependencies, installed by `uv sync`. Do not add a database or message queue. |
| NFR-3 | The utilities and the Project Manager must run locally on the operator’s machine, on Linux and on Windows. |
| NFR-4 | A single Blogger run should finish in seconds to a few minutes for a typical day’s posts, excluding network retries. |
| NFR-5 | Story Generator runtime may be long (minutes) because it uses an AI agent; it must still fail with a readable error rather than hang without output. |
| NFR-6 | Files must be editable in a normal text editor. YAML comments are part of the operator experience. |
| NFR-7 | No requirement for high availability, horizontal scale, or multi-tenant operation. |
| NFR-8 | Use a logging library (prefer the Python standard-library `logging` module). Usage in project code must stay simple and readable (thin wrappers are allowed). The Story Generator writes `generator.log` in the project folder; the Blogger writes `blogger.log`. Both also write to the console. Errors always appear on the screen and in that utility’s log file. No metrics backend in Phase 1. |
| NFR-9 | The operator should be able to test publishing with `dry_run: true` without posting; output goes to the console and the log file. |
| NFR-10 | Keep design proportional to the proof of concept. Platform abstraction is limited to a publishing interface plus one Bluesky adapter. |
| NFR-11 | **uv** is the preferred tool to create and manage the Python virtual environment and to install dependencies. |

### 8.1 Command-line interface

| ID | Requirement |
| --- | --- |
| CLI-1 | Scripts that take command-line parameters must use **argparse** to declare, document, and parse them (`--help` must describe every option). |
| CLI-2 | Both utilities accept the project folder path as a primary argument. |
| CLI-3 | Both utilities support `-v` / `--verbose`. Verbose lines are debug information for the operator. They must be emitted through a dedicated function (`log_verbose(text)`) that writes only when verbose is enabled. Do not scatter raw `print` debug calls. |
| CLI-4 | The Blogger supports `--testconn`: test connectivity and credentials with the configured service, print diagnostic information (timestamps, redacted request/response summaries, errors), then exit without publishing and without changing the ledger. Output must be detailed enough to diagnose problems. A chronicle file is **not** required. |
| CLI-5 | The Blogger supports `--reset-ledger` together with `--yes` (section 6.7). `--reset-ledger` without `--yes` is an error. |
| CLI-6 | `--testconn` and `--reset-ledger` are exclusive of a normal publish run (or argparse must define a clear precedence). |
| CLI-7 | On a normal publish run, if no entry is due yet, the Blogger logs that it is too early and exits with status 0. It must not wait. |
| CLI-8 | The Blogger supports `--dry-run`: an accelerated dry run (BL-31). It publishes nothing and writes nothing. It is exclusive of `--testconn` and `--reset-ledger`. `dry_run: true` in `project.yaml` has the same effect. |
| CLI-9 | The Blogger supports `--shift-missed` (BL-33). It is exclusive of the other run options. |
| CLI-10 | The Project Manager starts with `mb-gui` (section 16). `scripts/publish_until_done.py` takes `--interval` in **minutes** (default 10, minimum 1; it was seconds, default 60) and prints the chronicle's suggested check interval (SG-28) at start, with the same warning as GUI-9 when `--interval` is longer than `catch_up_after`. |

---

## 9. Error handling (both utilities)

| ID | Requirement |
| --- | --- |
| ERR-1 | Invalid files: non-zero exit, message naming the file, field, and problem, on console and in the log file. |
| ERR-2 | Missing files: non-zero exit, path included, console and log file. |
| ERR-3 | AI provider errors: non-zero exit; no chronicle write on failure (no half-written output, or write only after a complete valid chronicle is in memory). |
| ERR-4 | Platform errors: see BL-14–BL-17; non-zero exit if the run ended with unresolved `failed` entries. |
| ERR-5 | Do not delete the chronicle or ledger on failure. |
| ERR-6 | All errors are shown on the screen and appended to that utility’s log file (`generator.log` or `blogger.log`). |

---

## 10. Testing

| ID | Requirement |
| --- | --- |
| T-1 | **pytest** is the test runner for this project. |
| T-2 | Use the folder `test_data` for test source material. The sample project `test_data/the_gift_of_the_magi` (source file `TheGiftOfTheMagi.txt` plus the standard YAML artifacts) is the default fixture. The EPUB source `test_data/the three musketeers/` is for manual runs; automated EPUB tests use a small EPUB generated in the test. |
| T-3 | Each development phase must finish with a successful pytest run. The next phase must not start while tests fail. |
| T-4 | Tests of blog posting must **not** post to real services. They display (or capture) entries on the console and in the log file, as in dry-run. |
| T-5 | Tests of blog posting are **not** real-time. They must not wait on Story Chronicle offsets. Eligible test publishes run immediately so the suite stays fast. |
| T-6 | Test thoroughly but not trivially. Required coverage includes: substantial classes and functions; each user-facing feature (generate, validate files, schedule/offset computation, dry-run (`--dry-run`, writes nothing), `--testconn` without a chronicle, `--reset-ledger --yes`, refuse reset without `--yes`, ledger duplicate skip, catch-up of missed entries and the fixed time adjustment (BL-30, BL-32, BL-33), disabled character (MC-35), suggested check interval (SG-28), price file (SG-29), comment-keeping save of `project.yaml` (GUI-22), publish step and lock (GUI-24, GUI-25), accelerated dry run (BL-31), EPUB source extraction, early exit when nothing is due, cache hit skips the AI call, invalid cache fails clearly, argparse options including `--verbose`). Do not add tests whose only purpose is getters, setters, or other trivial wrappers. |
| T-7 | Tests must not require live OpenAI or Bluesky credentials. External services are faked or skipped with an explicit, documented reason. |

---

## 11. Confirmed decisions

The following are accepted and are specified in the sections above. Kept here so they can be revisited later.

1. Official artifact names: Story Chronicle, Generation Request, Project Configuration, Publication Ledger.
2. YAML (so files can contain comments).
3. Single Story Generator process, with three internal stages (chapter analysis, story planning, blog generation).
4. Separate ledger file (not status inside the chronicle).
5. Default max post length 300 characters.
6. Catch-up of missed posts (BL-32); the time adjustment is a fixed shift (BL-30, revision 5). No entry is skipped.
7. Stop a Blogger run after the first failed publish to preserve order.
8. Dry-run writes nothing (no ledger change); it writes the would-publish plan to console and `blogger.log`.
9. Environment variables for Bluesky handle and app password.
10. `frequency` duration strings; `allowed_hours` is a generation-only scheduling hint.
11. Ledger reset is Blogger `--reset-ledger --yes` (not on the Generator). `--yes` is required.
12. Chronicle uses `publish_after` durations; `publishing.origin` is exact wall-clock time zero. Missing origin fails the publish run (no default to now, no write-back).
13. Logging: stdlib `logging`; `generator.log` and `blogger.log` (one file per utility).
14. **uv** for the virtual environment.
15. Duplicate posts from a crash-after-success are acceptable; no idempotency layer.
16. Source is always a dedicated file; no brief mode. `allow_research` may still be true.
17. Default model per stage is `gpt-4o`. Models are set per stage under `generation.models`. Heavier options include `gpt-5.5`, `gpt-5.6-sol`, `gpt-6-luna`, `gpt-6.2-sol`, `gpt-6.2-astra`. Recommended when more analysis is needed: stage 1 `gpt-6.2-sol`, stage 2 `gpt-6.2-astra`, stage 3 `gpt-6.2-sol`.
18. `--testconn` on the Blogger; a chronicle is not required.
19. argparse; `-v`/`--verbose` via a dedicated verbose function.
20. pytest, `test_data`, no live posts in tests, no real-time waits in tests.
21. Blogger is invoked periodically (by the Project Manager, the script, or the OS) and exits when it is too early to publish. The Blogger has no sleep loop; the Project Manager and the script call it at an interval (revision 5).
22. `--reset-ledger` restores a first-run ledger, including former `failed` entries, and resets `time_adjustment`.
23. Agent prompts live in dedicated files, one per generator stage, easy to open and edit.
24. Each generator stage writes its AI return to a YAML cache file in the project folder. If that file exists, the AI call for that stage is skipped. Delete the file to regenerate. Chronicle is not a cache.
25. EPUB is accepted as a source format in addition to plain text. The format is detected by file extension.
26. `--dry-run` on the Blogger (accelerated, writes nothing), in addition to `dry_run: true` in `project.yaml`.
27. Late entries are never skipped. Lateness does not move the schedule; missed entries are caught up, or the story is shifted once on request (BL-30, BL-32, BL-33; revision 5).
28. Documentation: a `project-documentation` rule requires a `readme.md` hierarchy. It is applied during the coding phase.
29. Blogger backoff for transient publish failures: 5 s, then 15 s (3 attempts per run).
30. Revision 5: a local GUI, the Project Manager, built with NiceGUI in browser mode (section 16). It runs the existing tools as subprocesses; no new publishing or generation logic.
31. Revision 5: catch-up defaults `catch_up_after: 30m`, `catch_up_spacing: 10m`; check interval in minutes, default 10.
---

## 12. Acceptance criteria (Phase 1)

The proof of concept is acceptable when all of the following are true:

1. An operator can put a source document (`.txt` or `.epub`) and a Generation Request in a project folder and obtain a valid Story Chronicle of original character posts with relative `publish_after` offsets, first entry at time zero. A second generator run with cache files present does not call the AI for those cached stages.
2. The operator can edit the chronicle by hand (text or offset) and the Blogger honors the edited file.
3. With valid Bluesky credentials, config, and `publishing.origin`, the Blogger publishes due posts to the configured account.
4. Re-running the Blogger does not duplicate already published `entry_id`s when the ledger was written successfully.
5. Stopping the Blogger across a due time and starting it later publishes the missed posts in order, spaced by `catch_up_spacing`, until the story is on time again; later entries keep their scheduled times (BL-30, BL-32). No entry is skipped.
6. `--reset-ledger --yes` returns all ledger entries to unpublished (including failed entries) so the same chronicle can be published again from a new (or same) origin. Reset without `--yes` does not change the ledger.
7. `--testconn` reports connectivity without posting and without requiring a chronicle.
8. `dry_run: true` and automated tests never post to the live service; they write the would-be posts to console and log. `--dry-run` runs accelerated and writes nothing.
9. Credentials are not stored in the chronicle or in git-tracked example files that contain real secrets.
10. Swapping in a second publishing adapter later would not require changing the Story Chronicle schema—only configuration and a new adapter behind the same publish interface.
11. pytest for the phase passes before the next phase starts.
12. Revision 5: the Project Manager adds a project folder, shows its status, saves a change made in its forms to `project.yaml` with the comments kept, and runs the project until nothing is left to publish; after the app is closed and opened again, the running project resumes and its missed entries are caught up (section 16, BL-32).

---

## 13. Traceability to `README.md`

| README topic | Where specified |
| --- | --- |
| Phase 1 constraints (one character, one Bluesky account, pre-generated content) | Section 2 |
| Story Generator function and source material | Section 5 (document file only; three internal stages) |
| One utility vs. several | Section 5.1 (one utility; per-stage models and prompt files) |
| Input/output schema and official generated-file name | Sections 4 and 7 (Story Chronicle) |
| Chronology, gaps, conflicts, consistency | SG-13–SG-19 |
| Blogger function and config | Sections 6 and 7.3 |
| Publishing interface and Bluesky adapter | BL-9, BL-10, BL-18–BL-21 |
| Publication status | Section 7.4 |
| Errors, retries, duplicates, missed times | BL-11–BL-17, section 9 |
| Credential storage | BL-22–BL-26 |
| YAML, comments, separation of content and secrets | Sections 4 and 7 |
| Out-of-scope future work | Section 2.2 |
| Testing | Section 10 |
| Generator cache (per-stage AI returns) | Sections 4, 5.1, SG-25–SG-26, 7.5 |

---

## 15. Multi-character blogging (revision 4)

Several characters of one story blog from one project folder and one chronicle. Depending on the story mode, they share one account or each have their own. With separate accounts, they follow each other and react to each other's posts in a way that looks natural on social media and fits the story at that point.

### 15.1 Terms and story modes

- **Blogger character**: a character listed in `project.yaml`. Only these characters get entries in the chronicle, and only they take part in linked interactions. Other characters of the story can still be named in the text.
- **Linked interaction**: an action by one character's account on another character's account: follow, unfollow, like, reply, quote or repost.
- **Story mode**: `story_mode` in `project.yaml`, one of:

| Mode | Accounts and characters | Posts |
| --- | --- | --- |
| `SS` | One account, one character. | As before revision 4. Example: "I can't believe Jim did that action alone." |
| `SM` | One account shared by several characters. | Each post starts with the character's name. No linked interactions and no handles. Example: "Joe: I can't believe Jim did that action alone." |
| `MM` | One account per character; no account is shared. | No prefix. A mention of another blogger character whom the writer knows of shows that character's handle. Linked interactions happen only in this mode. Example: "I can't believe Jim (@jim.example) did that action alone." |

| ID | Requirement |
| --- | --- |
| MC-1 | `story_mode` is required. The configuration check refuses, before any AI call or post: `SS` with other than exactly one character; `SM` with fewer than two characters, or with characters whose account settings (`handle_env`, `app_password_env`, `service_url`) differ; `MM` with fewer than two characters, or with two characters that use the same handle variable. |
| MC-2 | The chronicle depends on the story mode and the character list: entries are generated only for blogger characters, handles (mention placeholders, MC-12) are written only in `MM` mode, and linked interactions are generated only in `MM` mode. Changing the mode means regenerating. |

### 15.2 Project Configuration (one file)

| ID | Requirement |
| --- | --- |
| MC-3 | `project.yaml` holds every setting of the project: what `generation-request.yaml` held (section 7.1) and the publishing settings (section 7.3). `generation-request.yaml` is no longer read. |
| MC-4 | One piece of code reads and checks `project.yaml`. `mb-generate`, `mb-blog` and every other tool use it. |
| MC-5 | Changing a publishing setting (origin, dry run, verbose, auto-continue) never makes the generator treat the chronicle as out of date, and never changes generated content. |
| MC-6 | Each character has: `id` (URL-safe, unique), `name`, `identity`, `perspective`, `handle_env`, `app_password_env`, optional `service_url`, optional `regenerate` (MC-21), optional `knows_at_start` (MC-9) and optional `enabled` (MC-35, revision 5; default `true`). A listed and enabled character blogs. |
| MC-7 | Every listed and enabled character must have its account variables set when a publish run or a connection test starts; every listed character (enabled or not) when a deletion starts, because a disabled character's earlier posts are deleted too. A missing variable is an error before any post (exit 1). |
| MC-8 | No new command-line option is added for multi-character blogging. Its settings live in `project.yaml`: `story_mode`, `characters`, `interaction_level` (`low`, `normal` or `high`; default `normal`), `content.link_buffer` (default 50), and `generation.models.interactions`. |

Example (MM mode):

```yaml
schema_version: 2
story_mode: MM                      # SS | SM | MM
story:
  id: "gift-of-the-magi"
  title: "The Gift of the Magi"
source:
  document_path: "./TheGiftOfTheMagi.txt"
characters:
  - id: della
    name: "Della"
    identity: "Della Dillingham Young; young wife in a poor New York flat, Christmas Eve."
    perspective: "first_person"
    handle_env: BLUESKY_HANDLE_FOR_TES_A
    app_password_env: BLUESKY_APP_PASSWORD_FOR_TES_A
    knows_at_start:
      jim: "her husband; they love each other deeply"
  - id: jim
    name: "Jim"
    identity: "James Dillingham Young; Della's husband, a clerk paid twenty dollars a week."
    perspective: "first_person"
    handle_env: BLUESKY_HANDLE_FOR_TES_B
    app_password_env: BLUESKY_APP_PASSWORD_FOR_TES_B
    regenerate: "v1"                # change the label to regenerate this character once
    knows_at_start:
      della: "his wife; they love each other deeply"
interaction_level: normal           # low | normal | high
schedule: { frequency: "12h", allowed_hours: [8, 12, 18] }
content: { language: "en", max_post_length: 300, link_buffer: 50 }
generation:
  models: { chapter_analysis: "gpt-4o", story_planning: "gpt-4o", blog_generation: "gpt-4o", interactions: "gpt-4o" }
platform: bluesky
publishing: { origin: "2026-12-20T08:00:00Z", dry_run: true }
```

### 15.3 Generation

| ID | Requirement |
| --- | --- |
| MC-9 | Stage 1 records, per part, when a blogger character first learns that another blogger character exists (meeting, briefing, rumour), the relationship between them (ally, friend, family, rival, enemy, neutral, with a short note), and where each character is and with whom. `knows_at_start` gives what is true before the source begins. |
| MC-10 | Stages 2 and 3 plan and write posts for every blogger character on one timeline. The schedule (`frequency`, `max_posts_per_calendar_day`) applies to each character. |
| MC-11 | Stage 3 is asked for posts of at most `max_post_length - link_buffer` characters (for example 300 − 50 = 250), so that a name prefix and handles still fit at publish time. |
| MC-12 | In `MM` mode, a mention of another blogger character is written as a placeholder `@{id}` (for example `@{jim}`), and only when the writer knows of that character at that point. The Blogger replaces it at publish time (MC-26), so a changed handle needs no regeneration. In `SS` and `SM` mode, and for characters who do not blog, the plain name is written. The generator replaces any placeholder that breaks these rules by the plain name. |
| MC-13 | A new stage 4, "interactions", runs in `MM` mode after stage 3. It has its own prompt file, cache file and model setting. It reads the part's posts and the knowledge, relationship and whereabouts state, and returns the reactions of the part: likes, replies, reply threads, quotes, reposts, follows and unfollows. |
| MC-14 | A character follows or reacts to another only when knowing that the other exists at that point of the story. A reply uses only what the replying character knows at that point (no spoilers). The generator drops any reaction that breaks this rule. |
| MC-15 | Reply likelihood, from least to most likely: a reply to a special event; the characters are physically apart; the post mentions the replier; the post says something that may appear negative about the replier. The tone follows the relationship: allies exchange news, rivals and enemies mock each other. `interaction_level` scales how often characters react. |
| MC-16 | A mentioned character likes the post that mentions them (added by the generator when the model did not). |
| MC-17 | Extra interactions: (a) short reply threads, at most 3 replies after the first post; (b) quote posts for big news; (c) reposts of an ally's important post; (d) unfollow on a betrayal or break-up, follow again on reconciliation; (e) no spoilers: a reply uses only what the replier knows, and a character never posts what they hide from another blogger character (a surprise, a plan, a secret), since that character reads the posts; (f) a character may post about another's silence when they are apart. |
| MC-18 | A character who knows another blogger character and does not follow them yet follows them in that part, unless they unfollowed on purpose (MC-17 d). The generator adds missing follows. |
| MC-19 | Reaction timing, set by code: a reaction comes between 2 minutes and 8 hours after the post it reacts to. When the reacting character has an own post in that window, the reaction comes a few minutes after that post; otherwise at a time inside the window. When a post and a reaction have the same offset, the post comes first in the chronicle. Reactions of a part target posts of the same part. |
| MC-20 | Each chronicle entry has a `character` and a `kind`: `post`, `reply`, `quote`, `repost`, `like`, `follow` or `unfollow`. Replies, quotes, reposts and likes name their `target` entry, which comes earlier in the chronicle. Follows and unfollows name their `target_character`. Posts, replies and quotes have a `text`; the others have none. The chronicle lists its characters (`id`, `name`) and the story mode. |

### 15.4 Adding, regenerating and removing characters

| ID | Requirement |
| --- | --- |
| MC-21 | **Regenerate label.** A character's `regenerate` value is a label, for example `"v1"`. The chronicle stores the last label used for each character. When the label in `project.yaml` differs from the stored one, `mb-generate` regenerates that character once, part by part, and then stores the new label. Later runs see the same label and continue the story. To regenerate again, the operator changes the label. The tool never writes to `project.yaml`. |
| MC-22 | Regenerating a character replaces that character's entries, and the reactions that involve them (theirs, and those aimed at them), for every part generated so far. The other characters' posts stay unchanged. A new character with a label gets entries for the whole story so far. As for a normal part, one `mb-generate` run regenerates one part. |
| MC-23 | A character newly added to `project.yaml` without a label gets entries from the next generated part onward. |
| MC-24 | A character removed from `project.yaml` keeps its entries in the chronicle, but they are not published, no new entries are generated for it, and the reactions that involve it are not published either. When the character is added back, publishing resumes; a new `regenerate` label rebuilds it. |
| MC-35 | **Disabled character (revision 5).** `enabled: false` on a character makes it behave exactly like a character that is not listed (MC-24): `mb-generate` makes no new entries for it; `mb-blog` publishes none of its entries and none of the reactions that involve it; in new parts the other characters do not mention, react to or follow it, and `knows_at_start` entries about it are ignored. Only enabled characters count for the story-mode rules (MC-1): for example, `MM` with one enabled character is refused. Its settings stay in the file. Enabled again later, it publishes again; its missed parts are generated only with a new `regenerate` label, as for a new character. |

### 15.5 Publishing

| ID | Requirement |
| --- | --- |
| MC-25 | The Blogger opens one session per account and publishes each entry on its character's account. In `SS` and `SM` mode it publishes only posts; any linked interaction in the chronicle is skipped silently, with no log line. |
| MC-26 | Rendering at publish time: in `SM` mode, each post starts with "Name: ". A placeholder `@{id}` becomes "Name (@handle)" in `MM` mode, with a mention link to that account, and the plain name in `SS` and `SM` mode or when the character is not listed. |
| MC-27 | Length after rendering: when the rendered text is longer than `max_post_length`, it is not an error: the Blogger turns links back into plain names, one at a time from the end, until the text fits, and logs it. If the text is still too long, it is cut to fit, ends with "…", a warning is logged, and it is published. |
| MC-28 | Replies, quotes, likes and reposts point to the published post of their target entry (its id and content id from the ledger). A follow resolves the handle of the target character. An unfollow removes the follow record of that character. |
| MC-29 | **Entries in the past.** An entry that is not published, and that comes before the last published entry in the chronicle (because a character was added or regenerated while the story was running), is held back: it is not published until the story is reset (`--delete-posts --yes`, then `--reset-ledger --yes`). Old posts already on the platform stay there until the reset. |
| MC-30 | `--delete-posts --yes` deletes the posts of every character account, the likes and reposts that point to posts of blogger characters, and the follows of other blogger characters. It never removes a follow of another account. `--reset-ledger` stays ledger-only. |
| MC-31 | The dry run lists every entry that would be published, with its character, its kind, its target and its rendered text. |
| MC-32 | **Short log.** A publish run that publishes nothing and has no warning or error writes one line, for example `entry e-0033 is due at …; nothing is due yet`. The run header (blank line and banner) is written only when the run does something. `scripts/publish_until_done.py` no longer prints its own "Next entry … Waiting …" line. |

### 15.6 Testing

| ID | Requirement |
| --- | --- |
| MC-33 | Automated tests cover the configuration check and the three story modes, adding, removing and regenerating a character, the timing rules, the held-back entries, the follow, unfollow and reaction publishing with a fake publisher, the link removal and the cut on overflow, and the short log. |
| MC-34 | Live tests between the two test accounts (`BLUESKY_HANDLE_FOR_TES_A`, `BLUESKY_HANDLE_FOR_TES_B`) are automated, but excluded from a normal `pytest` run; they run only with `pytest -m live`. They are run only when publishing or Blogger code changes, so the service does not flag the accounts for unusual activity. They clean up what they create. This is an exception to T-7. |

---

## 16. Project Manager (revision 5)

A local GUI app that centralizes the operator's projects. It becomes the main way to use the tools; the command-line tools stay available and unchanged in use. Design: `design.md` §17.

### 16.1 App, platform and project list

| ID | Requirement |
| --- | --- |
| GUI-1 | The app starts with `mb-gui`. It serves its page on `127.0.0.1` only and opens a browser tab on it. It runs on Linux and Windows with only a web browser needed from the OS. Like the other tools, it is started from the repository folder, where `.env` and `ongoing_blog/` are found. Only one app runs per repository folder: a second `mb-gui` finds the running one through an app lock file in `ongoing_blog/` (process id and port), opens a browser tab on it and exits. A stale app lock is taken over, as in GUI-25. |
| GUI-2 | Closing the browser tab does not stop the app: running projects go on. Opening the address again shows the app. The app stops with its **Exit** button or Ctrl+C in its terminal. |
| GUI-3 | The app keeps a saved list of projects in `ongoing_blog/projects.yaml` in the repository folder (the folder is git-ignored). Per project: display name, absolute path, running flag, check interval in minutes, acknowledged log positions, and the last connection-test result. No secret is stored there. |
| GUI-4 | **Add project:** the operator chooses a folder with an in-app folder browser or by pasting a path. A folder already in the list is refused. A folder with a valid `project.yaml` is added; with an invalid one, it is added with status Blocked and the reason (GUI-27). A folder without one is added with status Blocked and the offer **Create project.yaml from template**, which copies `docs/project_template.yaml` into the folder as `project.yaml`, never over an existing file. A folder with a revision-3 `project.yaml` is added with status Blocked and the offer **Convert from revision 3** (`scripts/convert_revision3.py`: preview, then `--write`). |
| GUI-5 | **Remove project** takes the project off the list and never deletes files. It is refused while the project is running. |
| GUI-6 | When the app starts, every listed project is loaded again and every project whose running flag is set resumes its checks. **Exit** (or Ctrl+C) stops the checks and keeps the running flags. |
| GUI-7 | App settings: the default check interval (10 minutes); times shown in local time, UTC on demand. |

### 16.2 Project overview

| ID | Requirement |
| --- | --- |
| GUI-8 | Selecting a project (its node in the tree; there is no separate Overview node) shows its overview, computed from the project's files with the tools' own functions (nothing stored twice): status and its reason in words; folder (with **Open folder**); story title, id, description, story mode, platform; dry-run flag; origin (local and UTC); auto-continue and its threshold; verbose. |
| GUI-9 | Run state: Run / Stop; the check interval and the suggested interval (SG-28) with **Use suggested**, and a warning when the check interval is longer than `catch_up_after` (entries on time would then be treated as missed, BL-32); the last and next check; the last run result (exit code and its one-line reason); the current activity (idle, publishing, generating a part, deleting). |
| GUI-10 | Entries: the next entry (id, character, kind, text, due time in local time) and the last published entry (id, character, kind, text, published time); counts: published, publishable, total, failed (transient or permanent), held back (MC-29), not publishable (character removed or disabled), deleted from the platform; per character: last and next entry, published and still to publish, enabled or disabled. |
| GUI-11 | Schedule: "on time", or the number of missed entries and the estimated end of the catch-up (BL-32); the fixed time shift, if any; the due time of the last publishable entry (story end estimate). |
| GUI-12 | Generation: parts done, source progress in percent, "story complete"; pending regenerations (character, label, next part); "generation blocked" when models or prompts changed since the last part; parts and tokens so far, with a link to the cost view. |
| GUI-13 | Credentials: per account, the variable names with "set" or "missing" (never the values), and whether `OPENAI_API_KEY` is set; the date and result of the last connection test. The app never edits `.env`; it offers **Open .env**. |

### 16.3 Project actions

| ID | Requirement |
| --- | --- |
| GUI-14 | Only one action runs at a time per project. **Stopped-only** actions are refused while the project is running, with the message "Stop the project first". |
| GUI-15 | **Run / Stop:** while running, the app runs one publish step per check interval: the same step as `scripts/publish_until_done.py` (GUI-24). Run is refused when the origin is not set or credentials are missing, and is not offered in a dry run. |
| GUI-16 | Buttons that run the existing tools: **Publish now** (one `mb-blog` run; same guards as Run); **Test connection** (`mb-blog --testconn`, result per account); **Generate next part** (`mb-generate`; warns that it costs money; disabled when the story is complete); **Allow mixed settings once** (`mb-generate --allow-mixed-settings`; only when generation is blocked by a changed model or prompt); **Regenerate from part N** (`mb-generate --redo-from N`; stopped only; warns about held-back entries); **Delete story posts** (`mb-blog --delete-posts --yes`; stopped only; the operator types the story id to confirm; explains what is deleted and kept and the daily rate limit; refused in a dry run); **Reset ledger** (`mb-blog --reset-ledger --yes`; stopped only; while posts are still on the platform, the reset path of GUI-19); **Shift the story** (`mb-blog --shift-missed`; stopped only; shown only when entries are missed, next to the catch-up message). |
| GUI-17 | **Try another origin:** the Chronicle view (GUI-31) has an optional field for another origin (local time); the Due column is then computed for it, in the app with the scheduler functions and the ledger's time adjustment. It writes nothing; empty means the current origin. There is no separate Preview. The command-line dry run is not offered in the app. |
| GUI-18 | **Reset failed entry:** when the next entry failed permanently, sets it back to unpublished (the script's "R" answer), with "fix the cause first". |
| GUI-19 | **Restart story:** a wizard (stopped only): delete story posts, reset the ledger, optionally regenerate from part 1, set a new origin. The steps are checkboxes with progress. **Reset path:** a reset leaves no story post on the platform and the project files ready for a re-run. While the ledger records posts still on the platform, the CLI refuses the reset (BL-29), so **Reset ledger** (GUI-16) and the reset step of this wizard offer: **Delete the posts, then reset** (recommended: Delete story posts with its confirmation, then the reset; posts already removed by hand are found and marked by the deletion); **Reset anyway** (typed story id; the app resets the ledger itself under the lock, as for Reset failed entry; the posts left on the platform stay there and the story is published again next to them); or **Stop here** (the operator fixes it by hand). When a step fails, the app shows the cause and again offers a path that fixes it (retry, for example after the daily deletion limit or after fixing credentials; Reset anyway for the reset step) or Stop here; steps already done are not run again when the operator continues. Deleting caches stays a manual last resort. |
| GUI-20 | **Set origin:** a date-time picker in local time with "Now" and "Now + 1 h"; stored as UTC in `publishing.origin`. **Regenerate character:** sets a new `regenerate` label (the next free `vN`) and explains the cost and the held-back effect. **Verbose for one run:** adds `-v` to the next tool run. **Open folder / Open log / Open chronicle / Open .env:** opens the OS file manager or default editor. |

### 16.4 Configuration and character forms

| ID | Requirement |
| --- | --- |
| GUI-21 | `project.yaml` is edited in forms, not as YAML: one form per section, every field of `ProjectConfig` except `schema_version`, each with a short help text taken from the template's comments. A character has its own form (also stored in `project.yaml`), including `enabled` (MC-35). **Add character** opens an empty form; in SM mode the account fields are copied from the other characters. There is no **Remove character**: a character is removed by a hand edit of `project.yaml` (MC-24), and the app offers Disable instead (MC-35), so a character that is still in the chronicle, the ledger and the logs keeps its settings. `allow_research` is shown disabled, "not available yet". `platform` is read-only. `.env` values are never shown: account variables show "set" or "missing". |
| GUI-22 | **Save / Cancel.** Save validates the whole file with the tools' own check (MC-4) before writing; on failure nothing is written and the message names the field. The write keeps the file's comments and key order and is atomic. Cancel reloads the file. Leaving a form with unsaved changes asks first. When the file changed on disk while the form was open, Save warns before overwriting. |
| GUI-23 | Save shows non-blocking warnings: `story_mode` changed (needs regeneration from part 1, MC-2); a model changed (generation stops until "allow mixed settings" or "regenerate from part N"); `story.id` changed (the ledger no longer matches); a character `id` changed (its entries are no longer published). When a character is added or renamed and its name is not found in the source document (case and apostrophe style ignored), a warning is shown. |

### 16.5 Running projects

| ID | Requirement |
| --- | --- |
| GUI-24 | A check runs the existing Blogger as a subprocess, from the repository folder, so `.env` is read as usual. The publish step of `scripts/publish_until_done.py` is one function in the installed package, used by the script (in-process) and by the app (as a subprocess that reports one result line); the script's behaviour does not change except the interval unit and the suggested interval (CLI-10) and the lock (GUI-25). No new publishing or generation logic is added for running. |
| GUI-25 | **Lock file:** the publish step (used by the app and `publish_until_done.py`) and every app action that writes hold a lock file, `.microblogger.lock`, in the project folder while they run, so two runs never publish at the same time on one project. The lock holds the process id and the time it was taken. A lock is stale, and is taken over with a warning, when its process no longer exists or when it was taken before the last start of the machine (a process id reused after a reboot). When the lock is held by a running process, the step publishes nothing and returns *busy*: the app skips that check, keeps the project running and its status, and shows "skipped: the project is busy (process N)" as the last check result; the script prints one line and waits for the next interval. An app action that needs the lock is refused with "The project is busy (process N)". A tool started by hand (`mb-blog`, `mb-generate`) does not take the lock (known limit). |
| GUI-26 | A permanent failure of the next entry stops the checks and shows the Blocked status with **Reset failed entry** (it replaces the script's "[S]top / [R]eset" question in the app). When nothing is left to publish (after auto-continue, if on, had its chance to add a part), running stops by itself, as the script does: the status is Complete when the story is complete, otherwise Ready with the reason "all entries published; generate the next part". |

### 16.6 Status

| ID | Requirement |
| --- | --- |
| GUI-27 | Each project shows one status: **Blocked** (red: `project.yaml` missing, invalid or in the old format; source file missing; no chronicle, no origin or missing credentials for Run, except in a dry run (BL-31); next entry failed permanently; generation blocked while nothing is left to publish; the last run failed for a reason the next run repeats, for example a ledger of another story), **Ready** (green: valid, not running), **Running** (blue, with the next post's local time or "catching up"), **Running with new warnings** (yellow), **Dry run** (grey; Run not offered), **Complete** (check mark). When several apply, the first in this order wins: Blocked, Dry run, Complete, Running with new warnings, Running, Ready (design §17.4). Blocked comes from the project's state and clears when the cause is fixed. A spinner shows while a tool runs. |
| GUI-28 | A badge counts the new WARNING and ERROR lines of the project's logs. Opening the logs or **Acknowledge all** clears it; the app remembers, per log file, the position up to which lines are acknowledged. Identical repeated lines are grouped with a count. |

### 16.7 Logs, chronicle and cost views

| ID | Requirement |
| --- | --- |
| GUI-29 | **Logs:** a tab per log file (`blogger.log`, `generator.log` and their rotated files), the last part of the file, WARNING and ERROR coloured, filters (all, warnings and errors, new since last acknowledged), following the file while a run is active, and **Open in OS**. |
| GUI-30 | **Rotate log** (stopped only): the rotated files move up one number (`.2` to `.3`, then `.1` to `.2`), the log becomes `.1`, and the next run writes a new log. `.1` is always the newest rotated file. The acknowledged positions move with the files (the live log's position becomes that of `.1`); the new live log starts at position 0. |
| GUI-31 | **Chronicle:** a read-only table of the entries (id, character, kind, target, text, due time in local time, ledger status, published time, last error), filtered by character and status; held-back, missed and not-publishable entries are marked. **Try another origin** recomputes the due times (GUI-17). Editing stays a hand edit (**Open chronicle**). |
| GUI-32 | **Cost:** total tokens and estimated USD for the project and per model: the tokens recorded in `generation-usage.yaml` at the current prices of the price file (SG-29), so a price edit updates the view; a model without a price shows no estimate. The prices of the models used are editable in place. Text: "estimate at your prices; your provider's invoice is the reference". |

### 16.8 Rules and testing

| ID | Requirement |
| --- | --- |
| GUI-33 | The app never shows or logs secret values, never overwrites an existing `project.yaml` with the template, and removes or renames project files only through the tools it runs (for example `--redo-from` deletes the caches of the parts it regenerates; the revision-3 conversion removes `generation-request.yaml` after its backup) and through **Rotate log**. It reads and checks `project.yaml` only through the tools' loader (MC-4). |
| GUI-34 | The GUI code is a separate package that imports the core packages; the core never imports the GUI. A test checks this rule. |
| GUI-35 | The GUI's logic (app list, status, due times for another origin, log reader and rotation, cost, form-to-configuration mapping, name check) is tested without a browser, without sleeping and without reading the wall clock. A few view flows use NiceGUI's test client. |
| GUI-36 | Every clickable control (button, toggle, check box, menu item, tree action) has a tooltip that says why or when to use it, not its caption. Form fields explain themselves with the help text under them (GUI-21). |
| GUI-37 | **Characters:** the Characters node shows a list of the story's characters: name, the identity shortened to about three lines, Enabled or Disabled; a click opens the character's form. The character form shows a link to the character's public Bluesky page (`https://bsky.app/profile/<handle>`, new tab, no login needed) when the handle is set and the account is on `bsky.social`. |
| GUI-38 | A dialog stays open until the operator closes it, also while the app refreshes the status. The tree always marks the selected node. |

---

## 14. Changes in this revision (delete after review)

Revision 5:

1. Project Manager GUI: new section 16 (GUI-1 to GUI-38; GUI-17 and GUI-36 to GUI-38 after the operator's first look at the app, 2026-12-23); CLI-10; §2.1 and §2.2 (a local GUI and the periodic checks are in scope; several project folders may run at the same time); §6.1; decisions 21 and 30.
2. Catch-up instead of drift: BL-30 rewritten (the time adjustment is a fixed shift), BL-5, BL-11, BL-12 updated, new BL-32 and BL-33, CLI-9, §7.3 and §7.4 (`catch_up_after`, `catch_up_spacing`, `time_adjustment`), T-6, decisions 6, 27 and 31, acceptance 5.
3. Disabled character: MC-6, MC-7, new MC-35.
4. `content.language: source` (SG-27), suggested check interval (SG-28), price file (SG-29); SG-22 notes that research is not built.
5. NFR-2 (ruamel.yaml, NiceGUI, normal dependencies; the "no web framework" rule is dropped), NFR-3 (Linux and Windows).
6. The documents moved to `docs/`.
7. Requirements review of 2026-12-22: BL-32 (which entries are missed; first catch-up without an earlier publish), SG-28 (older chronicles), SG-29 (invalid price file), T-6, acceptance 12, GUI-1, GUI-4, GUI-6, GUI-24, GUI-26, GUI-27 (dry run, missing chronicle, precedence), GUI-30, GUI-32, GUI-33; references to the root `README.md`.
8. Operator answers of 2026-12-22 (planning, Clarifications 2 to 4): BL-32 (a run stops after a missed entry), GUI-24 (the step is in the installed package), GUI-25 (lock name, scope, known limit).
9. Operator answers to the requirements review (2026-12-22): SG-28, GUI-9, CLI-10 (the suggestion is shown limited to `catch_up_after`, with a warning; RR-1); GUI-25 (busy lock, stale lock after a reboot; RR-2); GUI-1 (one app per repository folder; RR-3); GUI-21 (no Remove character; RR-4); GUI-16, GUI-19 (reset path with a way out; RR-5); BL-29 states the reset guard that is already built.
10. Operator answers to the requirements review, second pass (2026-12-22): §7.3 and SG-28 (`catch_up_after` at least `1m`, `catch_up_spacing` may be `0s`; RR-8). Serving the page to other machines (RR-7) is recorded in the README under "Future possibilities"; GUI-1 and §2.2 are unchanged.

Revision 4:

1. Multi-character blogging: new section 15 (MC-1 to MC-34).
2. `generation-request.yaml` merged into `project.yaml` (sections 3, 4, 7.1, 7.3; MC-3).
3. §2.1 and §2.2: multiple characters, multiple accounts, and interaction between characters are now in scope. Replies to the audience stay out of scope.
4. §7.2 and §7.4: the chronicle and the ledger gain the fields of section 15.


Revision 3:

1. EPUB source format added (§4, §5.3, SG-2, §7.1, §10, acceptance 1).
2. `--dry-run` added to the Blogger (CLI-8, BL-31, §7.3). `dry_run: true` kept.
3. Late entries are never skipped. `max_lateness`, the `too_late` skip, and the `skipped` status are removed (BL-5, BL-11, BL-12, BL-27, §7.4, §11, §12). Lateness is applied as a time adjustment stored in the ledger (BL-30).
4. Blogger backoff set to 5 s, then 15 s (BL-14).
5. §11 decisions 25–29 added; decisions 6, 8, and 22 updated. §12 acceptance updated.
6. NFR-2 lists the EPUB reader and pydantic.

Revision 2 (previous):

1. File renamed from `requirement.md` to `requirements.md` (this document). `README.md` cleaned up: details now specified here were removed from it, and it points to this file.
2. **Cache** — each of the three generator stages saves its AI return in the project folder (`cache-chapter-analysis.yaml`, `cache-story-planning.yaml`, `cache-blog-generation.yaml`). If the file exists, that stage’s AI call is skipped (5.1, SG-25, SG-26, 7.5). Delete the file to regenerate. Invalid cache fails clearly.
3. Chronicle is still always written at the end of a successful run from stage 3 (live or cached). It is not itself a cache.
4. SG-19 updated: stage 1–2 analysis is stored in cache files; chronicle remains the Blogger contract.
5. Tests and acceptance updated for cache hit / invalid cache.
6. Previous section 14 (section 11 Q&A fold-in) removed.
