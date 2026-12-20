# Manual tests by the operator

**Status:** The development work is done. This file lists only the manual acceptance runs that are left. They use real accounts and cost money, so they are not in the automated tests. Record the result of each run here (date, project, outcome), then remove its row. When the table is empty, delete this file.

Done so far: a first real post (e-0001) to the Bluesky test account, and the Musketeers chronicle generated from the EPUB.

| Check | How | Acceptance |
| --- | --- | --- |
| A second generation makes no AI calls | Run `uv run mb-generate test_data/the_gift_of_the_magi` twice. The second run reports cache hits only. | 1 |
| A hand edit is used as written | Edit one entry's text in `chronicle.yaml`, run `uv run mb-blog <project> --dry-run`, and see the edited text. | 2 |
| Publish and reset | With the test account and a short origin: publish a few entries, check the posts, delete one of them by hand on Bluesky, then run `--delete-posts --yes`. The account is empty afterwards (it deletes every post of the account, and the post deleted by hand does not stop it). Then run `--reset-ledger --yes`. | 3, 6 |
| MM run on the two test accounts | `test_data/the_gift_of_the_magi` (Della on TES_A, Jim on TES_B). First `uv run mb-blog <project> --delete-posts --yes` and `--reset-ledger --yes` if the accounts still hold old posts (TES_A has posts from the revision-3 runs). Set `dry_run: false` and an origin a few minutes ahead, then run `publish_until_done.py` with a short interval. Check on Bluesky: posts on the right accounts, mention links, replies in the right thread, likes, follows. | MC-24 to MC-28 |
| SM run | Copy the project, set `story_mode: SM` and give Jim the TES_A variables. `mb-generate --redo-from 1`, then a dry run: every post starts with "Della: " or "Jim: ", no reactions. Optionally publish a few. | MC-1, MC-13 |
| Adding and regenerating a character | In a copy, add a third character (e.g. Mme. Sofronie) without a label and run `mb-generate`: no change to the finished story (it is complete); give her `regenerate: "v1"`: she is written into the existing part; run again: nothing more. | MC-21 to MC-23 |
| Delete and unfollow in MM | After the MM run, `--delete-posts --yes`: both accounts are empty, the likes and reposts between them are gone, Della and Jim no longer follow each other; follows of other accounts are kept. | MC-30 |
| Short log | With nothing due, run `mb-blog <project>` a few times: `blogger.log` gains one line per run and no header. | MC-32 |
| Real-life run to the end | `uv run python scripts/publish_until_done.py <project>` with `dry_run: false` and a short frequency, until every entry is posted. Check the posts on the service. With `auto_continue: true` on the Musketeers, check that the next part is generated when the queue runs low. | — |

## Results

(none recorded yet)
