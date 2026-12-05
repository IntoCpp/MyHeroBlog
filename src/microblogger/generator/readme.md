# generator

The Story Generator, the `mb-generate` command. It reads a project folder's `generation-request.yaml` and source document, runs three stages, and writes `chronicle.yaml`. Each stage's result is kept in a cache file so that later runs can skip the AI call.

This readme is the summary for the folder. The design details are in the section at the end of this file, and the root README's Design section links here.

## Modules

| Module | Responsibility |
| --- | --- |
| `cli.py` | Command line (`mb-generate PROJECT_DIR [-v]`). Loads `.env`, sets up logging, runs the pipeline, turns errors into exit codes. |
| `pipeline.py` | Runs the flow: request, source, stages 1 to 3 (cache hit or AI call), validation, chronicle write. Writes the chronicle last. |
| `stages.py` | The three `StageSpec` records (name, payload model, model setting key, prompt file) and the payload models `ChapterAnalysis`, `StoryPlan`, `BlogGeneration`. |
| `cache.py` | Reads and writes `cache-*.yaml`. A corrupt or mismatched file stops the run with a message that says how to recover. It is never overwritten automatically. |
| `agent_runner.py` | The only module that imports the OpenAI Agents SDK. `OpenAIStageRunner` runs each stage as one agent call. The `StageRunner` protocol and `StageResult` are the interface that tests fake. |
| `prompts/` (folder at the repository root) | The three stage prompts and their readme. The drafts need operator review before a real run. |
| `chronicle_builder.py` | Builds the chronicle data from the request and the stage 3 output. The request supplies the story id, title, character, and content limits. |
| `validation.py` | Turns the chronicle rules (unique ids, first offset `0s`, non-decreasing offsets, length limit) into a `GenerationError` that names the problem. |

## How they interact

```text
cli.main
  -> pipeline.run_generator(project_dir, runner)
       -> common.files (paths, request)  -> common.source (source text)
       -> for stage in stages.STAGES:
            cache.load_cache  -> hit: use payload
                              -> miss: runner.run_stage -> cache.write_cache
       -> chronicle_builder.build_chronicle_data
       -> validation.validate_chronicle
       -> common.files.save_yaml_atomic(chronicle.yaml)
```

The pipeline takes the runner as a parameter, so tests pass a fake runner and make no AI call.

## Behaviour

- A stage with a valid cache file never calls the runner (SG-26). Delete the cache file to rerun that stage.
- A failed stage leaves no partial cache file (SG-25), and an earlier successful stage keeps its cache, so the next run resumes at the failed stage.
- The chronicle is written only after every stage and every check succeeded. A failure keeps the previous `chronicle.yaml` (ERR-3).
- Logs record each stage's cache hit or miss and, for each AI call, the model and settings used (SG-12). The `-v` flag adds debug details. API keys and other secrets are masked.

## Status

Phase 5 is code-complete. The real `OpenAIStageRunner` is the default. The prompt drafts in `prompts/` are not reviewed yet, so they must be reviewed before a real run. A run without `OPENAI_API_KEY` works only when all three cache files exist. Web research (`allow_research: true`) is refused until it is built.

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

### 5.2 Pipeline

```text
load + validate generation-request.yaml          (SG-1)
read source document (.txt or .epub)             (SG-2, §5.5)
for stage in [chapter_analysis, story_planning, blog_generation]:
    if cache-<stage>.yaml exists:
        load and validate it -> payload           (SG-26; invalid -> GenerationError, no overwrite)
        log "cache hit"
    else:
        build stage input (request incl. schedule and writing style + source (stage 1) + previous payloads)
        payload = agent_runner.run_stage(stage, input, model)   # single AI call
        save cache-<stage>.yaml atomically                       (SG-25)
        log "cache miss, AI call made"
entries = build chronicle entries from stage 3 payload
validation.check(chronicle)                      (§5.6)
save chronicle.yaml atomically                   (SG-10, SG-11, ERR-3)
```

The chronicle is written only after all stages and all checks succeed. A failure at any stage leaves the chronicle untouched (ERR-3). Cache files written by earlier successful stages are kept, so a re-run can resume from the failed stage.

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

Stage 1 processes the extracted text chapter by chapter. Chapter boundaries are found by a simple regex on heading lines (for example `^(CHAPTER|Chapter)\b` or a Roman numeral line). If no chapter markers are found, the whole text is one chunk. The stage-1 prompt receives the current `running_summary` with each chunk. One AI call covers the whole stage, so the chunk loop is internal to the call.

Stage 1 is one agent call in Phase 1. Chunking within the prompt keeps the call count, and therefore cost, predictable.

### 5.6 Post-generation validation (`generator/validation.py`)

Deterministic checks run on the assembled chronicle before the write. Any failure raises `GenerationError` naming the entry and the rule (ERR-3):

- `entry_id` values are unique.
- `text` is non-empty and its length is at most `max_post_length` (default 300, SG-5).
- The first `publish_after` is zero; offsets are non-decreasing in order (SG-7, SG-8).
- `entries` must not be empty. An empty chronicle is refused, because a chronicle needs at least one entry (Phase 2 review decision).
- `story.id` and `character_name` are copied from the request, not from the AI output.

Checks the model does not perform reliably (for example the exact count of posts per calendar day) are checked in code only where the rule is precise. Otherwise they are recorded as warnings in `generator.notes`. `allowed_hours` is a soft hint only (§14).

### 5.7 Chronicle output

`chronicle_builder.py` builds the `Chronicle` model from the request metadata and the stage-3 payload. It sets `generated_at` to the current UTC time, copies `content.language` and `max_post_length`, and sets `generator.notes`. The Blogger ignores `notes`, `in_story_time`, and `generator` (§7.2).

---

