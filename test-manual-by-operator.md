# Manual tests by the operator

**Status:** The development work is done. This file lists only the manual acceptance runs that are left. They use real accounts and cost money, so they are not in the automated tests. Record the result of each run here (date, project, outcome), then remove its row. When the table is empty, delete this file.

Done so far: a first real post (e-0001) to the Bluesky test account, and the Musketeers chronicle generated from the EPUB.

| Check | How | Acceptance |
| --- | --- | --- |
| A second generation makes no AI calls | Run `uv run mb-generate test_data/the_gift_of_the_magi` twice. The second run reports cache hits only. | 1 |
| A hand edit is used as written | Edit one entry's text in `chronicle.yaml`, run `uv run mb-blog <project> --dry-run`, and see the edited text. | 2 |
| Publish and reset | With the test account and a short origin: publish a few entries, check the posts, delete one of them by hand on Bluesky, then run `--delete-posts --yes`. The account is empty afterwards (it deletes every post of the account, and the post deleted by hand does not stop it). Then run `--reset-ledger --yes`. | 3, 6 |
| Real-life run to the end | `uv run python scripts/publish_until_done.py <project>` with `dry_run: false` and a short frequency, until every entry is posted. Check the posts on the service. With `auto_continue: true` on the Musketeers, check that the next part is generated when the queue runs low. | — |

## Results

(none recorded yet)
