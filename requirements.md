# Micro Blogger — Requirements (Phase 1)

**Status:** Draft for review  
**Source of vision and scope:** `readme.md`  
**This file:** `requirements.md`  
**Scope of this document:** Functional and non-functional requirements for the Phase 1 proof of concept, including data and configuration contracts for the Story Generator and the Blogger.

Decisions previously marked **Proposed** that were not commented on in review are treated as **accepted**. Section 11 records confirmed decisions, including answers given in the last revision.

---

## 1. Purpose

Micro Blogger is a Python application that automatically publishes short blog posts on social media. Posts describe events from a predefined story, written from the perspective of a character.

Phase 1 exists to experiment with automated storytelling through microblogging and to observe how audiences interact with a character and that character’s story.

Stories and posts are defined or generated in advance. The application publishes them according to a predefined schedule.

---

## 2. Scope

### 2.1 In scope (Phase 1)

- One character per story run.
- One manually created Bluesky account.
- Story content and relative publication offsets generated in advance (not invented at publish time).
- Automatic publishing according to the predefined schedule, once the operator sets a publication origin. The Blogger is invoked periodically by the OS and must exit when it is too early to publish (no built-in wait loop).
- Python as the primary language.
- Two independent utilities: Story Generator and Blogger.
- A platform-independent publishing interface, with Bluesky as the first adapter.
- Structured YAML files for generation requests, generated posts, publishing configuration, publication status, and generator **cache** (saved AI analysis per stage).
- One dedicated **project folder** per blog project, holding all of that project’s files.

### 2.2 Out of scope (Phase 1)

The following must not be required or implemented in Phase 1:

- Multiple characters posting as distinct identities.
- Multiple social accounts.
- Multiple stories running at the same time.
- Live replies, mentions, or other audience interaction by the character.
- Additional publishing platforms (Threads, Tumblr, Mastodon, Micro.blog, and others).
- Audience analytics (followers, likes, replies, reposts).
- Generating posts at the moment of publication.
- A web UI, hosted service, or always-on cloud architecture, unless a later design phase explicitly requires a simple scheduler process.
- A “brief only” generation mode with no source document (source is always a dedicated file).

Future ideas in `readme.md` section 7 are recorded only as context. They must not expand Phase 1 unless this requirements document is updated and approved.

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

1. The operator creates a **project folder** containing a source document and a **Generation Request**.
2. The operator runs the **Story Generator** on that folder, which produces a **Story Chronicle**.
3. The operator reviews and may edit the Story Chronicle by hand.
4. The operator completes **Project Configuration** in the same folder (platform, credentials reference, publication origin).
5. The operator runs the **Blogger** on that folder, which publishes due entries and records publication status in the **Publication Ledger**.

The two utilities must be usable independently. Regenerating or editing a chronicle must not require the Blogger. Publishing must not require the Story Generator to be present or to call an AI service.

---

## 4. Official names and artifacts

Each blog project lives in its own directory. That directory contains all project files listed here (plus the source document and log files). Standard names:

| Artifact | Official name | File name | Role |
| --- | --- | --- | --- |
| Story Generator input | Generation Request | `generation-request.yaml` | Describes what to generate. |
| Source text | Source Document | path given in the Generation Request (file in the project folder) | Dedicated source file the generator reads: plain text (`.txt`) or EPUB (`.epub`), detected by file extension. Always required. |
| Story Generator output / Blogger story input | **Story Chronicle** | `chronicle.yaml` | Generated posts and relative publication offsets. Data contract between the two utilities. |
| Blogger input | Project Configuration | `project.yaml` | Platform, account, publication origin, operational settings. |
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
  generation-request.yaml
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
| SG-22 | Research tools (web search or equivalent) are allowed only when `generation.allow_research` is true, and only as needed to clarify public facts or chronology related to the source. |
| SG-23 | The operator must be able to run generation without publishing anything. |
| SG-24 | Each of the three stages loads its instructions from a dedicated prompt file. Changing a prompt must not require editing Python except to point at a new path if the file is moved. |

---

## 6. Blogger

### 6.1 Purpose

A Python utility that reads a Story Chronicle and publishes entries when their scheduled time is reached. Phase 1 target platform: Bluesky.

Implement as one command-line utility **invoked periodically by the OS** (for example once per minute). The process must **exit** when it is too early to publish (no unpublished entry is due yet). It must not sleep until the next due time. Phase 1 does not include a built-in wait loop or a distributed worker system.

### 6.2 Inputs

The Blogger shall accept the path to the **project folder**. It reads Project Configuration, Story Chronicle, and Publication Ledger from that folder (see section 8.1).

### 6.3 Functional requirements

| ID | Requirement |
| --- | --- |
| BL-1 | Read and validate Project Configuration (section 7.3). Fail fast on invalid config. |
| BL-2 | Read and validate the Story Chronicle (section 7.2). Fail fast if the chronicle is missing or invalid. |
| BL-3 | Load the Publication Ledger if it exists; create it if it does not. |
| BL-4 | Never publish credentials, the Generation Request, or internal notes as posts. |
| BL-5 | Compute each entry’s due time as `effective origin + publish_after`, where effective origin = `publishing.origin` + ledger `time_adjustment` (BL-30). `origin` is exact time zero; do not shift to `allowed_hours`. Select entries whose due time is less than or equal to the current UTC time and that are not `published`, in order (BL-6, BL-11–BL-13). If none are due, log that it is too early and exit successfully without publishing. |
| BL-6 | Publish eligible entries in chronicle order (`publish_after`, then `entry_id`). |
| BL-7 | After a confirmed successful publish, record the entry in the Publication Ledger with platform post identifier, UTC timestamp, and status `published`. |
| BL-8 | Do not publish an entry that the ledger already marks `published` for the same chronicle identity and `entry_id`. |
| BL-9 | Use a publishing interface that does not embed Bluesky-specific types in the core loop. Bluesky is an adapter behind that interface. |
| BL-10 | Support exactly one platform adapter in Phase 1: Bluesky. Selecting any other platform in config must fail with a clear error. |

### 6.4 Missed times, delays, retries, duplicates

| ID | Requirement |
| --- | --- |
| BL-11 | If the Blogger is not running at a scheduled time, the entry remains eligible and is published on the next run, in order. Its lateness is handled by BL-30. |
| BL-12 | Entries are never skipped. Overdue entries are published in order, and their lateness is applied as a time adjustment (BL-30). There is no `max_lateness` setting. |
| BL-13 | Do not reorder posts to “skip ahead” in the story. Catch-up still publishes in schedule order. |
| BL-14 | Transient publish failures (network, rate limit, 5xx) shall be retried: up to 3 attempts per run, waiting 5 s before the second attempt and 15 s before the third; if still failing, record `failed` with the error summary and retry on a later run until success or operator intervention. Every error must be shown on the console and written to the project log file. |
| BL-15 | Permanent failures (authentication rejected, post too long, invalid content) shall be recorded as `failed` with a reason and **not** retried indefinitely without a change. Do not retry the same payload more than once per run after a permanent error; operator must fix content or config. Show and log the error as in BL-14. |
| BL-16 | Duplicate prevention is the Publication Ledger only. A crash after a successful post but before the ledger write may cause a duplicate. That is acceptable for Phase 1 (it can happen in ordinary social posting). Do not implement API idempotency keys or timeline scraping. |
| BL-17 | Stop the run after a publish failure so story order is preserved; retry from the failed entry next time. |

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
| BL-29 | Reset is a Blogger option `--reset-ledger`. It is not the default publish run. It **must** also be given `--yes`; without `--yes` the Blogger must refuse to reset and exit with an error. |
| BL-30 | **Time adjustment (no skipping).** Entries are never skipped. Each entry is due at `effective origin + publish_after`, where effective origin = `publishing.origin` + ledger `time_adjustment`. When an entry is published late, `time_adjustment` increases by its lateness (actual publish time minus its due time). The spacing between consecutive entries is therefore kept, measured from the actual publish time of the previous entry. Before each publish, the entry is re-checked against the current effective origin, so one run never publishes entries the schedule has not yet reached. `publishing.origin` in `project.yaml` is never changed. `time_adjustment` starts at `0s` and is reset by BL-27. |
| BL-31 | **Accelerated dry run.** `--dry-run` (or `dry_run: true`) processes the chronicle without the timeline: every entry is listed in chronicle order, regardless of ledger status, and processed one after another with no waiting and no backoff. It validates the chronicle, config, and ledger as a normal run does. It calls no platform API and writes nothing (no ledger changes, no `time_adjustment`; the ledger is not created if missing). It writes each entry's would-be text to the console and `blogger.log`. It does not require `publishing.origin` or credentials. |

---

## 7. Data and configuration contracts

Conventions:

- Encoding: UTF-8.
- Durations: human-readable strings such as `0s`, `12h`, `1d`, `48h`.
- Wall-clock timestamps (origin, log lines, `published_at`): ISO 8601 with timezone, stored in UTC with a `Z` suffix.
- Unknown fields: consumers should ignore unknown fields so the schema can extend later.
- Version: each file has `schema_version` (integer). Phase 1 uses `1`.

### 7.1 Generation Request (`generation-request.yaml`)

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

### 7.3 Project Configuration (`project.yaml`)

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
```

Validation rules:

- `platform` must be `bluesky` in Phase 1.
- `chronicle.yaml` must exist in the project folder at runtime except for `--testconn`, which may run without a chronicle.
- `publishing.origin` is required for a publish run. If it is missing or empty, the Blogger fails the run with a clear error. It does not default to “now” and does not write origin back into `project.yaml`.
- `dry_run: true` (or `--dry-run`) runs the accelerated dry run (BL-31): nothing is published and nothing is written to the ledger. The would-be posts are written to the console and `blogger.log`. A dry run does not require `publishing.origin`.

### 7.4 Publication Ledger (`publication-ledger.yaml`)

```yaml
schema_version: 1
story_id: "gift-of-the-magi-della"
time_adjustment: "0s"          # cumulative; written only by the Blogger (BL-30)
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
- `time_adjustment` is cumulative (default `0s`) and is written only by the Blogger under BL-30.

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
| NFR-2 | Dependencies should stay few: OpenAI Agent SDK, a Bluesky client library, a YAML parser, a schema validation library (pydantic), an EPUB reader (`ebooklib`), a `.env` loader (`python-dotenv`), pytest, and the Python standard library. Do not add a web framework, database, or message queue in Phase 1. |
| NFR-3 | Both utilities must run locally on the operator’s machine (Windows is a supported environment). |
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
| T-6 | Test thoroughly but not trivially. Required coverage includes: substantial classes and functions; each user-facing feature (generate, validate files, schedule/offset computation, dry-run (`--dry-run`, writes nothing), `--testconn` without a chronicle, `--reset-ledger --yes`, refuse reset without `--yes`, ledger duplicate skip, catch-up and time adjustment (BL-30), accelerated dry run (BL-31), EPUB source extraction, early exit when nothing is due, cache hit skips the AI call, invalid cache fails clearly, argparse options including `--verbose`). Do not add tests whose only purpose is getters, setters, or other trivial wrappers. |
| T-7 | Tests must not require live OpenAI or Bluesky credentials. External services are faked or skipped with an explicit, documented reason. |

---

## 11. Confirmed decisions

The following are accepted and are specified in the sections above. Kept here so they can be revisited later.

1. Official artifact names: Story Chronicle, Generation Request, Project Configuration, Publication Ledger.
2. YAML (so files can contain comments).
3. Single Story Generator process, with three internal stages (chapter analysis, story planning, blog generation).
4. Separate ledger file (not status inside the chronicle).
5. Default max post length 300 characters.
6. Catch-up of missed posts with time adjustment (BL-30). No entry is skipped.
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
21. Blogger is invoked periodically by the OS (for example once per minute) and exits when it is too early to publish. No built-in sleep loop.
22. `--reset-ledger` restores a first-run ledger, including former `failed` entries, and resets `time_adjustment`.
23. Agent prompts live in dedicated files, one per generator stage, easy to open and edit.
24. Each generator stage writes its AI return to a YAML cache file in the project folder. If that file exists, the AI call for that stage is skipped. Delete the file to regenerate. Chronicle is not a cache.
25. EPUB is accepted as a source format in addition to plain text. The format is detected by file extension.
26. `--dry-run` on the Blogger (accelerated, writes nothing), in addition to `dry_run: true` in `project.yaml`.
27. Late entries are never skipped. Lateness is applied as a time adjustment stored in the ledger (BL-30).
28. Documentation: a `project-documentation` rule requires a `readme.md` hierarchy. It is applied during the coding phase.
29. Blogger backoff for transient publish failures: 5 s, then 15 s (3 attempts per run).
---

## 12. Acceptance criteria (Phase 1)

The proof of concept is acceptable when all of the following are true:

1. An operator can put a source document (`.txt` or `.epub`) and a Generation Request in a project folder and obtain a valid Story Chronicle of original character posts with relative `publish_after` offsets, first entry at time zero. A second generator run with cache files present does not call the AI for those cached stages.
2. The operator can edit the chronicle by hand (text or offset) and the Blogger honors the edited file.
3. With valid Bluesky credentials, config, and `publishing.origin`, the Blogger publishes due posts to the configured account.
4. Re-running the Blogger does not duplicate already published `entry_id`s when the ledger was written successfully.
5. Stopping the Blogger across a due time and starting it later publishes overdue posts in order, with the time adjustment applied (BL-30). No entry is skipped.
6. `--reset-ledger --yes` returns all ledger entries to unpublished (including failed entries) so the same chronicle can be published again from a new (or same) origin. Reset without `--yes` does not change the ledger.
7. `--testconn` reports connectivity without posting and without requiring a chronicle.
8. `dry_run: true` and automated tests never post to the live service; they write the would-be posts to console and log. `--dry-run` runs accelerated and writes nothing.
9. Credentials are not stored in the chronicle or in git-tracked example files that contain real secrets.
10. Swapping in a second publishing adapter later would not require changing the Story Chronicle schema—only configuration and a new adapter behind the same publish interface.
11. pytest for the phase passes before the next phase starts.

---

## 13. Traceability to `readme.md`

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

## 14. Changes in this revision (delete after review)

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
