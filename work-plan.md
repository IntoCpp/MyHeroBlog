# Work plan: open items

**Status:** Initial development (Phases 0 to 5) and adjustments A1 to A8 are done. This file now lists only the work that is left. When an item is done, remove it. When the file is empty, delete it. The full plan and the record of the phases are in the git history (last full version: commit `ee962dd`).

## Rules for new items

- Give each item an ID (`A9`, `A10`, and so on) and a status: `open`, `in progress`, or `done`.
- Tests with the change, readmes updated in the same change, a suggested commit message, and no commit without a request.
- Line endings follow `.claude/rules/line-endings.md`.
- A new feature starts with `requirements.md` and `design.md`, then code. Ideas not yet approved go in the README's "Future possibilities", not here.

---

## 1. Commit the work since the cut — open, operator

The cut (`ee962dd`) is pushed to `origin/dev`. Everything after it is not committed yet:

- A6 to A8: `scripts/publish_until_done.py`, long sources built in parts (`batching.py`, `usage.py`, progress file, `--redo-from`, auto-continue), the temperature rule, the model comparison and the regenerated Musketeers chronicle.
- The documentation cleanup: the rewritten `README.md`, the new `design.md`, this file.

Suggested commit message: `Long sources in parts, auto-continue, model choice, README and design cleanup`.

Optional: tag the cut commit (for example `initial-development-complete`) to have a named point to return to. No tag exists yet.

## 2. Manual acceptance runs — open, operator

These runs use real accounts and cost money, so they are not in the automated tests. Done so far: a first real post (e-0001) to the Bluesky test account, and the Musketeers chronicle generated from the EPUB. Still to run and record:

| Check | How | Acceptance |
| --- | --- | --- |
| A second generation makes no AI calls | Run `uv run mb-generate test_data/the_gift_of_the_magi` twice. The second run reports cache hits only. | 1 |
| A hand edit is used as written | Edit one entry's text in `chronicle.yaml`, run `uv run mb-blog <project> --dry-run`, and see the edited text. | 2 |
| Publish and reset | With the test account and a short origin: publish one entry, check the post, delete it with `--delete-posts --yes`, then `--reset-ledger --yes`. | 3, 6 |
| Real-life run to the end | `uv run python scripts/publish_until_done.py <project>` with `dry_run: false` and a short frequency, until every entry is posted. Check the posts on the service. With `auto_continue: true` on the Musketeers, check that the next part is generated when the queue runs low. | — |

Record the result of each run here (date, project, outcome), then remove the row.

## 3. Known gaps — open, decide whether to make them items

- **Post deleted by hand.** If the operator deletes a post on Bluesky by hand, `--delete-posts` stops at that entry, and the operator fixes the ledger by hand.
- **Tracked run file.** `test_data/the_gift_of_the_magi/publication-ledger.yaml` was committed before run files were ignored, so it is still tracked. To untrack it without deleting it, run `git rm --cached` on it in a separate, deliberate change.
- **Generator crash window.** A crash between writing the chronicle and writing `generation-progress.yaml` makes the next run append the same part again (see `design.md` §9). A stronger startup check was offered and not yet decided.
- **Prices for new models.** The price table in `generator/usage.py` has `gpt-4o` only, so the usage log shows no cost for `gpt-6-luna` and the other GPT-6 models.

## 4. Documentation rule — open, operator decision

`.claude/rules/project-documentation.md` (item 5) says the design moves into a "Design" section of the root `README.md`. The design is now in `design.md`, and the README's Design section only points to it. Either update the rule to allow a separate design document, or accept the current layout as meeting it.
