# scripts

Helper scripts for the operator. They are not part of the installed package and no test imports them.

| File | Purpose |
| --- | --- |
| [publish_until_done.py](publish_until_done.py) | Runs `mb-blog` repeatedly until every entry of a project's chronicle is posted. Used for real-life tests against a live service. |

## publish_until_done.py

Runs the normal publish path (the same code as `mb-blog PROJECT_DIR`) again and again, waiting between runs. It stops when:

- every entry is published (exit 0);
- an entry failed permanently and needs the operator (exit 1). It stops at once, prints the entry, the error and the ledger file, and does not wait for the next run;
- a run stopped for a reason the next run would repeat, such as missing credentials (exit 1, with the reason printed).

At start, if the next entry has a permanent failure from an earlier run, it prints the error and the ledger file and asks: `[S]top the operation (please do a manual reset) or [R]eset the file now (by this script) and continue?`. With S (or no answer, for example when input is not a console) it exits 1 and changes nothing. With R it sets that entry back to `unpublished` in the ledger (the attempt count is kept, the error is cleared) and goes on. Answer R only after fixing the cause, or the entry fails again.

It refuses to start when `project.yaml` has `publishing.dry_run: true`, so it cannot run by accident in dry-run mode.
With `auto_continue: true` in `project.yaml`, it also generates the next part of the story (`mb-generate`, which costs money) when the queue runs low, the same as `mb-blog`. It checks again when no entries are left, so it does not stop before a new part is generated.
It reads the same files and follows the same retry and ledger rules as `mb-blog`. It posts only what `mb-blog` would post.

Usage: see the root README's User Manual, section "Publish until done (real-life test)".
