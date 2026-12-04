# generator

The Story Generator, the `mb-generate` command. It reads a project folder's `generation-request.yaml` and source document, runs three stages, and writes `chronicle.yaml`. Each stage's result is kept in a cache file so that later runs can skip the AI call.

Full design: [design.md](../../../design.md) §5. This readme is the summary for the folder.

## Modules

| Module | Responsibility |
| --- | --- |
| `cli.py` | Command line (`mb-generate PROJECT_DIR [-v]`). Loads `.env`, sets up logging, runs the pipeline, turns errors into exit codes. |
| `pipeline.py` | Runs the flow: request, source, stages 1 to 3 (cache hit or AI call), validation, chronicle write. Writes the chronicle last. |
| `stages.py` | The three `StageSpec` records (name, payload model, model setting key, prompt file) and the payload models `ChapterAnalysis`, `StoryPlan`, `BlogGeneration`. |
| `cache.py` | Reads and writes `cache-*.yaml`. A corrupt or mismatched file stops the run with a message that says how to recover. It is never overwritten automatically. |
| `agent_runner.py` | The `StageRunner` protocol and `StageResult`. `UnavailableRunner` is the default until Phase 5, when the OpenAI implementation is added. |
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

Phase 2 (without AI) is complete: everything above works with a fake runner, and with cache files already present. The real AI stages (`OpenAIStageRunner`, prompt files) are added in Phase 5.
