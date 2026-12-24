# gui/views

The NiceGUI views of the Project Manager (design §17.6). They import NiceGUI and the logic modules of [gui/](../readme.md); they hold no rule of their own beyond what is shown and asked.

| Module | Responsibility |
| --- | --- |
| `context.py` | `Manager`: the saved app state, one `ProjectRunner` per project, the selection, the refresh hooks, `status(entry)`; `guarded()` shows a refusal or an error as a notification; `open_in_os()` (`os.startfile` on Windows, `xdg-open` on Linux). |
| `tree.py` | The project tree: status dot, title, badge and reason tooltip per project (the project node opens the overview); Configuration, Characters (the list, then a dot per character, Add character), Chronicle, Cost, Logs. The selected node stays marked across refreshes (`selected_id`). Leaving a form with unsaved changes asks first. |
| `overview.py` | The overview (GUI-8 to GUI-13) and the actions (GUI-14 to GUI-20): Run/Stop, interval and Use suggested, Publish now, Test connection, Verbose for one run, Generate next part, Allow mixed settings once, Regenerate from part N, Restart story, Delete story posts (typed story id), Reset ledger with the reset path, Set origin, Reset failed entry, Shift the story, Create project.yaml from template, Convert from revision 3, Remove from list. |
| `config_form.py` | The configuration form: a tab per section, the widgets of §17.6, help texts, Save (validated, file-changed warning, change warnings) and Cancel. |
| `characters.py` | The characters list: name, short identity, Enabled / Disabled; a click opens the form; Add character. |
| `character_form.py` | The character form: set / missing for the account variables, the link to the public Bluesky page, the id warning, Regenerate character, the name check. No Remove. |
| `chronicle.py` | The read-only chronicle table with filters and marks (held back, missed, not publishable); **Try another origin** recomputes the Due column (GUI-17). |
| `cost.py` | Tokens and estimated USD per model, prices editable in place. |
| `logs.py` | A tab per log file, filters, levels coloured, follows the live log while an action runs, Open in OS, Rotate log; opening it acknowledges the new lines. |
| `folder_browser.py` | The Add project dialog: folder browser or pasted path. |
| `dialogs.py` | `page_dialog()`: every dialog is created in the page layout, outside the refreshed tree and view, so the 10-second refresh does not close it (removed once closed). Confirmation, typed story id, choice, output dialogs. |
| `restart_wizard.py` | Restart story: steps with progress; retry, Reset anyway or Stop here on a failed step; done steps are not run again. |
