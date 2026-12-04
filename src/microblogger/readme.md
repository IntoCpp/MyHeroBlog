# microblogger (package)

The Python package behind both command-line utilities.

| Sub-folder | Purpose |
| --- | --- |
| [common/](common/readme.md) | Shared models, file I/O, durations, source reader, logging, errors. |
| [generator/](generator/readme.md) | Story Generator (`mb-generate`): AI stages, cache, chronicle. |
| [blogger/](blogger/readme.md) | Blogger (`mb-blog`): scheduling, ledger, publish loop. |
| [publishing/](publishing/readme.md) | Publisher interface and platform adapters (Bluesky in Phase 1). |

Details of the design are in the design document (`design.md`, replaced by a Design section in the root README at the end of the coding phase).

Status: `common/` and `generator/` are complete for Phase 2 (the generator runs with cache files and a fake runner; the AI call comes in Phase 5). `blogger/` and `publishing/` are still stubs.
