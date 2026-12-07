# scripts

Helper scripts for the operator. They are not part of the installed package and no test imports them.

| File | Purpose |
| --- | --- |
| [publish_until_done.py](publish_until_done.py) | Runs `mb-blog` repeatedly until every entry of a project's chronicle is posted. Used for real-life tests against a live service. |

## publish_until_done.py

Runs the normal publish path (the same code as `mb-blog PROJECT_DIR`) again and again, waiting between runs. It stops when:

- every entry is published (exit 0);
- an entry failed permanently and needs the operator (exit 1);
- a run stopped for a reason the next run would repeat, such as missing credentials (exit 1, with the reason printed).

It refuses to start when `project.yaml` has `publishing.dry_run: true`, so it cannot run by accident in dry-run mode.
It reads the same files and follows the same retry and ledger rules as `mb-blog`. It posts only what `mb-blog` would post.

Usage: see the root README's User Manual, section "Real-life test: publish until done".
