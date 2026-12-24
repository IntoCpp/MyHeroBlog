# scripts

Helper scripts for the operator. They are not part of the installed package and no test imports them.

| File | Purpose |
| --- | --- |
| [publish_until_done.py](publish_until_done.py) | Runs `mb-blog` repeatedly until every entry of a project's chronicle is posted. Used for real-life tests against a live service. |
| [convert_revision3.py](convert_revision3.py) | One-off: converts a revision-3 project folder (`generation-request.yaml` + `project.yaml` schema 1, chronicle and progress) to the revision-4 format, as an SS project with one character. Backs up the originals first. |

## publish_until_done.py

Runs one publish step (`blogger/step.py`, the same step the GUI uses) again and again, waiting `--interval MINUTES` between runs (default 10). At start it prints the chronicle's suggested check interval, and warns when the interval is longer than `catch_up_after`. When the project lock is held (by the GUI or another script) a step prints a busy line and the script waits for the next run. It stops when:

- every entry is published (exit 0);
- an entry failed permanently and needs the operator (exit 1). It stops at once, prints the entry, the error and the ledger file, and does not wait for the next run;
- a run stopped for a reason the next run would repeat, such as missing credentials (exit 1, with the reason printed).

At start, if the next entry has a permanent failure from an earlier run, it prints the error and the ledger file and asks: `[S]top the operation (please do a manual reset) or [R]eset the file now (by this script) and continue?`. With S (or no answer, for example when input is not a console) it exits 1 and changes nothing. With R it sets that entry back to `unpublished` in the ledger (the attempt count is kept, the error is cleared) and goes on. Answer R only after fixing the cause, or the entry fails again.

It refuses to start when `project.yaml` has `publishing.dry_run: true`, so it cannot run by accident in dry-run mode.
With `auto_continue: true` in `project.yaml`, the step also generates the next part of the story (`mb-generate`, which costs money) when the queue runs low, the same as `mb-blog`. It checks again when no entries are left, so it does not stop before a new part is generated.
It reads the same files and follows the same retry and ledger rules as `mb-blog`. It posts only what `mb-blog` would post (with several characters, on each character's account). It prints nothing of its own between runs: `mb-blog` already logs one line per run.

Usage: see the root README's User Manual, section "Publish until done (real-life test)".

## convert_revision3.py

Revision 4 has no backward compatibility: the tools refuse a project in the revision-3 format. This script converts one, so a story in progress can go on:

```powershell
uv run python scripts/convert_revision3.py PROJECT_DIR            # shows the new project.yaml, writes nothing
uv run python scripts/convert_revision3.py PROJECT_DIR --write    # backs up, converts, removes generation-request.yaml
```

- The character id is made from the name (`D'Artagnan` → `dartagnan`); `--character-id` sets another one.
- With `--write`, the four original files are first copied to `revision-3-backup/` in the project folder. The new files are checked with the same models as the tools before anything is written.
- `publication-ledger.yaml`, the caches and the usage file need no change.
- YAML comments are not kept; copy back the ones you want from the backup.
- The prompts changed in revision 4, so the next `mb-generate` stops with "settings differ from the last part". Run it once with `--allow-mixed-settings` (auto-continue cannot pass that flag, so do it by hand before the queue runs low).

Checked by hand on a copy of the Musketeers project (dry run lists all 40 entries; the generator guards pass). No automated test imports it.
