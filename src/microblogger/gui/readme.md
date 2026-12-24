# gui (Project Manager)

The Project Manager, `mb-gui`: a local app in the browser that lists the operator's project folders, shows each project's status, edits `project.yaml` in forms, runs the publish checks, and offers the tools' operator features as buttons. Requirements: [docs/requirements.md](../../../docs/requirements.md) section 16 (GUI-1 to GUI-38). Design overview: [docs/design.md](../../../docs/design.md) §17. This readme is the design document of the package.

## Rules

- **One-way dependency.** `gui/` imports `common/`, `generator/`, `blogger/`; no core module imports `microblogger.gui` (`tests/test_import_rule.py`, GUI-34).
- **Logic without NiceGUI.** The modules at this level do not import NiceGUI, so they are tested without a browser (GUI-35). Only [views/](views/readme.md) imports NiceGUI.
- **Writes go through the tools.** A publish check, generation, connection test, deletion, ledger reset and shift run the existing tools as subprocesses of the app's own interpreter (`sys.executable -m ...`), from the repository folder, with `PYTHONUTF8=1`, so `.env` is read by the tool as usual. The app never loads `.env` into its own environment; it reads it again for each "set / missing" display. Only three writes are done in-process, under the project lock: Reset failed entry (`LedgerFile.clear_failure`), Reset anyway (`LedgerFile.reset`), Set origin (comment-keeping save).
- **`project.yaml`** is read only through `common/project.py` and written only through `common/project_writer.py` (MC-4). The template is copied for a new project, never over an existing file.

## Modules

| Module | Responsibility |
| --- | --- |
| `app.py` | `main()` (`mb-gui`): the app lock `ongoing_blog/gui.lock` (one app per repository folder; a second start opens a tab on the running one), a free port on `127.0.0.1` (8080 first), `ui.run`. `build_root(manager)` builds the page: top bar (Add project, running count, Settings, Exit), splitter with the tree and the selected view, and a 10-second refresh of the tree and the overview (never of a form). Dialogs are created in the page layout (`views/dialogs.py` `page_dialog`), so the refresh never closes them; the tree marks the selection again after each rebuild. |
| `store.py` | `AppState` (pydantic) of `ongoing_blog/projects.yaml`: settings (default interval, UTC display) and the project list (path, name, running flag, interval, acknowledged log positions, last connection test). `add` refuses a listed folder; `remove` is refused while running and deletes nothing. Atomic save. |
| `status.py` | `load_snapshot` reads the project files once; `project_status(dir, now, running=..., new_warnings=..., last_block=..., env=...)` gives the state of design §17.4 with its reason and every overview value (entries, counts, per character, missed entries and catch-up estimate, generation, credentials, suggested interval limited to `catch_up_after`). `read_env` reads `.env` with the environment winning. `format_time` shows local time or UTC. |
| `logs.py` | Log lines with their level (continuation lines take the level of the line before), tail, new WARNING/ERROR lines after a byte offset, grouping of repeated messages, the badge count, `acknowledge_all`, and `rotate` (`.N` to `.N+1`, the live log to `.1`, positions moved with the files). |
| `cost.py` | Tokens per model from `generation-usage.yaml`, estimated at the current prices of `ongoing_blog/prices.yaml`; `save_price` edits one model's price. |
| `forms.py` | The form fields of each configuration section and of a character, `form_values` / `character_values`, `changes` / `character_changes` (changed keys only; a new character is appended; in SM mode an account edit is applied to every character), `change_warnings` (GUI-23), `name_in_source` (case and apostrophe style ignored), `identity_summary` (characters list), `profile_url` (Bluesky public page), `option_bullets` (story-mode help as bullets), `next_regenerate_label`, and `help_texts` read from the comments of `docs/project_template.yaml` (ruamel.yaml gives the key lines; `help_for` falls back to the parent key). |
| `runner.py` | `ProjectRunner`, one per project: the check loop (an asyncio task, armed again one interval after the check ended), `check()` runs `python -m microblogger.blogger.step DIR --json` and applies the result line (`parse_step`; no line counts as `error`), `run_tool` runs a tool under the project lock (taken by the app, then naming the subprocess's id, removed at the end), the stopped-only and one-action-at-a-time refusals, and the in-process writes. The subprocess call is injected (`Spawn`), so the tests run no process. |
| `folders.py` | The folder listing of the in-app folder browser. |
| [views/](views/readme.md) | The NiceGUI views. |

## Running

```text
start: app lock -> load projects.yaml -> every project with running: true starts its checks
check (per running project):  step subprocess -> result line
  next_entry / nothing_due / error -> next check one interval after this one ended
  busy                              -> "skipped: the project is busy (process N)", keep running
  blocked / done                    -> running off; the status shows Blocked, Dry run, Complete or Ready
Exit / Ctrl+C: timers stop, running flags stay in projects.yaml
```

A "blocked" result's reason is kept (`last_block`) and shown as Blocked until the next Run; all other Blocked causes come from the files and clear when the cause is fixed.

## Deviations from the design text

- The check timer is an asyncio task in `runner.py`, not a NiceGUI `ui.timer`, so that `runner.py` stays free of NiceGUI (§17.2); the timing rule of §17.3 (one interval after the check ended) is the same.
- `views/context.py` holds the page's shared state (`Manager`: app state, runners, selection, refresh hooks), a module not named in §17.2.
- The project actions of the tree's right-click menu (Open folder, Remove from list, Run/Stop) are on the overview: Run/Stop and Open folder as buttons, Remove from list in its "..." menu.
