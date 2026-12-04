# microblogger (package)

The Python package behind both command-line utilities.

| Sub-folder | Purpose |
| --- | --- |
| [common/](common/readme.md) | Shared models, file I/O, durations, source reader, logging, errors. |
| [generator/](generator/readme.md) | Story Generator (`mb-generate`): AI stages, cache, chronicle. |
| [blogger/](blogger/readme.md) | Blogger (`mb-blog`): scheduling, ledger, publish loop. |
| [publishing/](publishing/readme.md) | Publisher interface and platform adapters (Bluesky in Phase 1). |

Details of the design are in the design document (`design.md`, replaced by a Design section in the root README at the end of the coding phase).

Phase 0 status: skeleton only. `__version__` is `0.1.0`. Both `cli.py` modules are stubs.
