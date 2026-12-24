# microblogger (package)

The Python package behind both command-line utilities and the Project Manager.

| Sub-folder | Purpose |
| --- | --- |
| [common/](common/readme.md) | Shared models, the `project.yaml` loader, mention placeholders, file I/O, durations, source reader, logging, errors. |
| [generator/](generator/readme.md) | Story Generator (`mb-generate`): AI stages, cache, chronicle, character knowledge, reactions, regeneration. |
| [blogger/](blogger/readme.md) | Blogger (`mb-blog`): scheduling, ledger, publish loop, one account per character, rendered text. |
| [gui/](gui/readme.md) | Project Manager (`mb-gui`): the local browser app; imports the core, never imported by it. |
| [publishing/](publishing/readme.md) | Publisher interface and platform adapters (Bluesky in Phase 1). |

The design overview is in [docs/design.md](../../docs/design.md). The details for each sub-folder are in that sub-folder's readme.

Status: Phase 5 is code-complete. `common/`, `generator/` (with the real `OpenAIStageRunner`), `blogger/` (with the Bluesky publisher through `publishing/`), and `publishing/` are all in place. Revision 4 (multi-character blogging, design §16) is code-complete. Revision 5 (core changes §18, Project Manager `gui/` §17) is built. Manual acceptance runs are the operator's.
