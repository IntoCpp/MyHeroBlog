# microblogger (package)

The Python package behind both command-line utilities.

| Sub-folder | Purpose |
| --- | --- |
| [common/](common/readme.md) | Shared models, file I/O, durations, source reader, logging, errors. |
| [generator/](generator/readme.md) | Story Generator (`mb-generate`): AI stages, cache, chronicle. |
| [blogger/](blogger/readme.md) | Blogger (`mb-blog`): scheduling, ledger, publish loop. |
| [publishing/](publishing/readme.md) | Publisher interface and platform adapters (Bluesky in Phase 1). |

The design is in the Design section of the root [README.md](../../README.md). The details for each sub-folder are in that sub-folder's readme.

Status: Phase 5 is code-complete. `common/`, `generator/` (with the real `OpenAIStageRunner`), `blogger/` (with the Bluesky publisher through `publishing/`), and `publishing/` are all in place. Manual acceptance runs are the operator's.
