# generator

The Story Generator, the `mb-generate` command. It reads a project folder's `generation-request.yaml` and source document, runs three stages on one part of the source, and appends the part to `chronicle.yaml`. Each stage's result for a part is kept in a cache file so that later runs can skip the AI call. A run writes one part and records its position in `generation-progress.yaml`; the next run continues there until the story is complete.

This readme is the summary for the folder. The design details are in the section at the end of this file, and the root README's Design section links here.

## Modules

| Module | Responsibility |
| --- | --- |
| `cli.py` | Command line (`mb-generate PROJECT_DIR [-v] [--redo-from N] [--allow-mixed-settings]`). Loads `.env`, sets up logging, runs one part, turns errors into exit codes. |
| `pipeline.py` | Runs one part: request, source, progress, the guards, stages 1 to 3 (cache hit or AI call), validation, chronicle append, progress write. Writes the chronicle before the progress file. |
| `batching.py` | Cuts the source text into parts: at most `batch_source_chars`, cut at a line break. Pure functions, no I/O. |
| `usage.py` | The usage log (`generation-usage.yaml`): one record per AI call, the price table, the estimate, and the run totals. |
| `stages.py` | The three `StageSpec` records (name, payload model, model setting key, prompt file) and the payload models `ChapterAnalysis`, `StoryPlan`, `BlogGeneration`. |
| `cache.py` | Reads and writes `cache-*.yaml`. A corrupt or mismatched file stops the run with a message that says how to recover. It is never overwritten automatically. |
| `agent_runner.py` | The only module that imports the OpenAI Agents SDK. `OpenAIStageRunner` runs each stage as one agent call. The `StageRunner` protocol and `StageResult` are the interface that tests fake. |
| `prompts/` (folder at the repository root) | The three stage prompts and their readme. The drafts need operator review before a real run. |
| `chronicle_builder.py` | Builds the chronicle data from the request and the stage 3 output of a part, appended to the chronicle so far. It gives the entries the next free ids and moves their offsets after the last entry. The request supplies the story id, title, character, and content limits. |
| `validation.py` | Turns the chronicle rules (unique ids, first offset `0s`, non-decreasing offsets, length limit) into a `GenerationError` that names the problem. |

## How they interact

```text
cli.main
  -> pipeline.run_generator(project_dir, runner, redo_from, allow_mixed_settings)
       -> common.files (paths, request)  -> common.source (source text)
       -> progress: load generation-progress.yaml (or start), check story id and source hash
       -> [redo_from] rewind: delete caches of later parts, cut chronicle, rewind offset
       -> guards: chronicle and progress agree (or repair a part the progress missed);
                  model and prompt unchanged (unless allowed)
       -> batching.next_part_end -> the part's source text
       -> chronicle.yaml re-read and format-checked (before any AI call)
       -> for stage in stages.STAGES:
            cache.load_cache(part)  -> hit: use payload
                                    -> miss: runner.run_stage -> usage.append_usage -> cache.write_cache
       -> chronicle_builder.merge_part -> validation.validate_chronicle
       -> common.files.save_yaml_atomic(chronicle.yaml)     (written first)
       -> save_yaml_atomic(generation-progress.yaml)         (then the record of the part)
```

The pipeline takes the runner as a parameter, so tests pass a fake runner and make no AI call.
The Blogger calls the same `run_generator` for auto-continue (`blogger/cli.py`).

## Behaviour

- A stage of a part with a valid cache file never calls the runner (SG-26). A finished story makes no AI call at all.
- A failed stage leaves no partial cache file (SG-25), and an earlier successful stage keeps its cache, so the next run resumes at the failed stage.
- The chronicle is appended only after every stage and every check of the part succeeded. A failure keeps the previous `chronicle.yaml` (ERR-3).
- The parts follow each other: the second part sees the running summary, the previous plan and the last posts ("story so far"). Entry ids and offsets are continued by the tool.
- Hand edits to `chronicle.yaml` are kept. The file is re-read and format-checked before any AI call.
- A model or prompt that differs from the last part stops the run, unless `--allow-mixed-settings` is given. `--redo-from N` regenerates part N and later.
- Every AI call is written to `generation-usage.yaml`, before its cache is written, so a paid call is never lost.
- Logs record each stage's cache hit or miss and, for each AI call, the model and settings used (SG-12). The `-v` flag adds debug details. API keys and other secrets are masked.

## Status

Phase 5 is code-complete. The real `OpenAIStageRunner` is the default. The prompt drafts in `prompts/` are not reviewed yet, so they must be reviewed before a real run. A run without `OPENAI_API_KEY` works only when the caches of the next part exist (or the story is complete). Web research (`allow_research: true`) is refused until it is built.

Batching (one part per run) is built. The live measurement on the Musketeers EPUB is pending the operator's review of its project files.

---

## Design details (moved from design.md in Phase 5)

### 5. Story Generator

### 5.1 CLI

```text
mb-generate PROJECT_DIR [-v]
```

- `PROJECT_DIR` (required, positional): the project folder (CLI-2).
- `-v` / `--verbose`: enables verbose output (CLI-3).
- `--help` describes every option (CLI-1).

No other options. Per-stage models come from the request file, not from the command line (§7.1).

### 5.2 Pipeline (one part per run)

```text
load + validate generation-request.yaml          (SG-1)
read source document (.txt or .epub)             (SG-2, §5.5)
load generation-progress.yaml, or start one      (refuse another story id or a changed source hash)
[--redo-from N]: rewind to part N                (delete caches of parts >= N, cut chronicle, offset)
check chronicle.yaml against the progress       (generator.last_part one part ahead: cut that part,
                                                 it is made again from its caches; other differences,
                                                 or progress without chronicle: refuse)
if the source is used up: mark complete, print the notice, exit 0 (no AI call)
refuse a changed model or prompt unless allowed  (mixed-settings guard)
existing = validate chronicle.yaml if it exists  (before any AI call; hand edits are kept)
part = parts done + 1; source text = batching.next_part_end(offset, batch_source_chars)
for stage in [chapter_analysis, story_planning, blog_generation]:
    if cache-part-<NNN>-<stage>.yaml exists:
        load and validate it -> payload           (SG-26; invalid -> GenerationError, no overwrite)
        log "cache hit"
    else:
        build stage input (request, part target, story so far, source text (stage 1), earlier output)
        payload = agent_runner.run_stage(stage, input, model)   # single AI call
        append the call to generation-usage.yaml                 (token counts, estimated cost)
        save cache-part-<NNN>-<stage>.yaml atomically            (SG-25)
        log "cache miss, AI call made"
entries = merge_part(existing, request, stage 3 output)  # ids e-NNNN continue; offsets continue
validation.check(chronicle)                      (§5.6)
save chronicle.yaml atomically                   (SG-10, SG-11, ERR-3)
save generation-progress.yaml atomically         (offset, part record, rolling state)
```

The chronicle is written only after all stages and all checks of the part succeed. A failure at any stage leaves the chronicle untouched (ERR-3). Cache files of earlier successful stages are kept, so a re-run resumes from the failed stage. The chronicle is written before the progress file. If a crash falls between the two writes, the chronicle holds a part that the progress file does not record. The chronicle's `generator.last_part` (§5.7) shows it: the next run removes that part from the chronicle (from its first entry on, with its notes line), logs a warning, and makes the part again from its caches at no AI cost. The part is never appended twice. When the chronicle is ahead by more than one part, or behind, the run stops and names both counts; `--redo-from N` is the way out. A chronicle made before `last_part` existed gets the record with its next part.

### 5.3 Stages (`generator/stages.py`)

Each stage is a small record:

```python
@dataclass(frozen=True)
class StageSpec:
    name: str            # "chapter_analysis" | "story_planning" | "blog_generation"
    prompt_path: Path    # prompts/<name>.md
    payload_model: type  # pydantic model for the stage output
    model_key: str       # key under generation.models
    default_model: str = "gpt-4o"
```

Payload models (pydantic, the "AI return" schema, also used as the agent's `output_type`):

- **ChapterAnalysis**: list of chapters, each with significant events (ordered), characters, locations, and relationships; plus a `running_summary` string. Stored so later runs skip the AI call (SG-19).
- **StoryPlan**: list of `planned_posts`, each with `slot_index`, `publish_after` (duration), `event_refs` (ids from ChapterAnalysis), and `in_story_time`; plus `shortfall_notes` (SG-9, SG-15).
- **BlogGeneration**: list of `entries`, each with `entry_id`, `publish_after`, `text`, `in_story_time`, and `notes`; plus `generator_notes` (the body of `generator:` in the chronicle).

These models are the cache payload schema. A cache file is valid only if its payload validates against the stage's model (SG-26).

### 5.4 Agent runner (`generator/agent_runner.py`)

The only module that imports the OpenAI Agents SDK.

```python
@dataclass(frozen=True)
class StageResult:
    payload: BaseModel            # validated against spec.payload_model
    model: str                    # model actually used (logged, cached)
    parameters: dict[str, Any]    # settings used for the call (logged, cached; SG-12, §7.5)
    usage: dict[str, int]         # requests, input_tokens, output_tokens of the call (usage log)

class StageRunner(Protocol):
    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult: ...
```

- Status (Phase 5): `OpenAIStageRunner` is the default for `mb-generate`. A missing `OPENAI_API_KEY` raises `GenerationError` before any call. Stages with a valid cache file never reach the runner.
- Real implementation `OpenAIStageRunner` (Phase 5): builds an `Agent(name=..., model=model, instructions=prompt_text, output_type=spec.payload_model, tools=tools)` and runs it with `Runner.run_sync` (or the async equivalent wrapped in `asyncio.run`).
- `tools`: chosen inside the runner, not passed in. Empty for now. Web research is deferred: the pipeline refuses `generation.allow_research: true` until it is built (SG-22). The research flag and the warning in the request file are the only switch. The exact tool name is finalised in Phase 5 (§14).
- Provider errors (auth, rate limit, network, timeout) are caught and re-raised as `GenerationError` with a readable message, and no secrets are included (NFR-5, SG-8 logging rule).
- Tests inject a `FakeStageRunner` that returns canned payloads and counts calls. The cache-hit test asserts the call count is zero (T-6, T-7).

API key and base URL come from the environment (SG-21). They are never read from or written to YAML.

### 5.5 Source reader and stage 1 chunking (`common/source.py`)

`read_source(path) -> str`:

- `.txt`: the file read as UTF-8.
- `.epub`: `ebooklib` opens the package and the text of its document items is taken in spine (reading) order. Markup is removed with the standard library HTML parser. The result is plain text. No extracted copy is written to the project folder.
- Any other extension is rejected before reading (ERR-1, §7.1).

Stage 1 of a part receives that part's source text only (`batch_source_chars` characters, cut at a line break by `batching.next_part_end`). Chapter boundaries are not used to cut parts. The stage-1 prompt receives the running summary of the previous part. One AI call covers each stage of a part, so the cost of a run is set by `batch_source_chars`.

### 5.6 Post-generation validation (`generator/validation.py`)

Deterministic checks run on the assembled chronicle before the write. Any failure raises `GenerationError` naming the entry and the rule (ERR-3):

- `entry_id` values are unique.
- `text` is non-empty and its length is at most `max_post_length` (default 300, SG-5).
- The first `publish_after` is zero; offsets are non-decreasing in order (SG-7, SG-8).
- `entries` must not be empty. An empty chronicle is refused, because a chronicle needs at least one entry (Phase 2 review decision).
- `story.id` and `character_name` are copied from the request, not from the AI output.

Checks the model does not perform reliably (for example the exact count of posts per calendar day) are checked in code only where the rule is precise. Otherwise they are recorded as warnings in `generator.notes`. `allowed_hours` is a soft hint only (§14).

### 5.7 Chronicle output

`chronicle_builder.py` builds the `Chronicle` model from the request metadata and the stage-3 payload. It sets `generated_at` to the current UTC time, copies `content.language` and `max_post_length`, and sets `generator.notes` (one `part N:` line per part) and `generator.last_part` (`part`: the number of the last part in the chronicle; `first_entry`: the id of its first entry, or null if it added none). `--redo-from` rewrites both when it cuts the chronicle. The Blogger ignores `notes`, `in_story_time`, and `generator` (§7.2).

---

### 5.8 Progress and usage files (batching)

Both files live in the project folder and are written atomically.

**`generation-progress.yaml`** (`GenerationProgress` in `common/models.py`)

| Field | Meaning |
| --- | --- |
| `story_id` | The story it belongs to. A file of another story is refused. |
| `source_sha256`, `source_length` | Hash and length of the source text. A changed source is refused. |
| `source_offset` | Character offset where the next part starts. The authority for resuming. |
| `complete` | True when the source is used up. Later runs print the notice and make no AI call. |
| `running_summary`, `previous_plan`, `recent_texts` | The story so far, for the next part (stage 1 summary, stage 2 plan, last posts). |
| `parts` | One record per finished part: source start and end, entries added, the id of the last entry before the part (`entry_id_before`), the state before the part (for `--redo-from`), the models, and the prompt hashes. |

**`generation-usage.yaml`** (`UsageFile`)

One record per AI call: `timestamp`, `part`, `stage`, `model`, `requests`, `input_tokens`, `output_tokens`, and `estimated_usd` (null when the model has no price in `generator/usage.py`). A call that fails is not recorded, because the SDK reports no usage for it.

**Cache files of a part** are named `cache-part-NNN-<stage>.yaml` (for example `cache-part-001-story-planning.yaml`). They keep the contract of §5.4 (`CacheFile`).

**Entry ids and offsets.** The model numbers each part from `e-0001` and counts offsets from `0s`. The tool gives each new entry the next free `e-NNNN` id after the highest existing one, and moves its `publish_after` to start one `schedule.frequency` after the last entry of the chronicle (or at the last entry when no frequency is set).
