# Micro Blogger

Micro Blogger publishes a story on social media as a series of short posts, written by one or more of the story's characters.

**Example:** D'Artagnan, from *The Three Musketeers*, posts about his adventures as they happen in the book, several times a day. With several characters on their own accounts, Porthos can answer him, Athos can like his post, and Aramis can follow him once they meet.

It has two command-line tools:

- **`mb-generate`** reads a book (plain text or EPUB) and uses an AI model to write the characters' posts and their reactions to each other, each with a delay from the first post. The result is the **chronicle**, `chronicle.yaml`.
- **`mb-blog`** publishes the chronicle's posts, replies, likes and follows on Bluesky when each one is due, each on its character's account, and remembers what is already out.
- **`mb-gui`**, the **Project Manager**, is the main way to use both: a local app in your browser that lists your project folders, shows their status, edits `project.yaml` in forms, and publishes on schedule (see [Project Manager (GUI)](#project-manager-gui)).
- (+) Test tool: `uv run python scripts/publish_until_done.py ../MyHeroBlogProjects/TheThreeMusketeers/ --interval 30` (minutes)

The posts are written in advance; publishing then follows the schedule. A project folder holds one story, with one or more characters (see [Story modes and characters](#story-modes-and-characters)).

---

## User manual

### Project Manager (GUI)

Start it from the repository folder:

```powershell
uv run mb-gui
```

It opens a browser tab on `http://127.0.0.1:8080` (another free port if 8080 is taken). The page is served on your machine only. Closing the tab does not stop the app: running projects go on, and opening the address again shows them. Stop it with **Exit** (top bar) or Ctrl+C in its terminal; the projects that were running resume at the next start, and the entries missed meanwhile are caught up. A second `mb-gui` in the same folder only opens a tab on the running one. The app keeps its list of projects in `ongoing_blog/projects.yaml` (no secret is stored there) and never edits `.env`.

**Add a project.** **+ Add project**, then browse to the project folder or paste its path. A folder without `project.yaml` offers **Create project.yaml from template** (a copy of [docs/project_template.yaml](docs/project_template.yaml)); a revision-3 file offers **Convert from revision 3**. **Remove from list** (the "..." menu of the overview) never deletes files.

**The tree** shows each project (click it for its overview) with a status dot and a badge with the count of new warnings and errors in its logs. The status, first match wins:

| Status | Meaning |
| --- | --- |
| Blocked (red) | Something must be fixed first: `project.yaml` missing or invalid, source file missing, the next entry failed permanently, generation blocked with nothing left to publish; and, to run, no chronicle, no origin or missing credentials. The reason is shown; the status clears when the cause is fixed. |
| Dry run (grey) | `publishing.dry_run: true`: nothing is ever posted, and Run is not offered. |
| Complete (check mark) | Every entry is published and the story is complete. |
| Running with new warnings (yellow) | Running, with new WARNING or ERROR lines in the logs. **Acknowledge all** or opening the logs clears the badge. |
| Running (blue) | Publishing on schedule; the reason gives the next post's time, or "catching up (N missed)". |
| Ready (green) | Valid and stopped. |

**Overview.** The run state and the check interval (minutes, default 10; **Use suggested** takes the chronicle's suggestion; a warning shows when it is longer than `catch_up_after`), the next and last post, counts, the schedule (on time, or the missed entries and the estimated end of the catch-up, with **Shift the story**), generation progress and tokens, each character, the credentials ("set" or "missing", never the values) and the last connection test.

**Actions.** Only one action runs at a time per project; the destructive ones need the project stopped ("Stop the project first").

| Button | What it does |
| --- | --- |
| Run / Stop | Runs one publish step per interval, like `publish_until_done.py`. Needs an origin and the credentials. Stops by itself when the next entry failed permanently (then **Reset failed entry**, after fixing the cause) or when everything is published. |
| Publish now | One `mb-blog` run. |
| Test connection | `mb-blog --testconn`. |
| Generate next part | `mb-generate` (costs money). **Allow mixed settings once** appears when a model or prompt changed. |
| Regenerate from part N | `mb-generate --redo-from N`. |
| Restart story... | A wizard: delete the story posts, reset the ledger, optionally regenerate from part 1, set a new origin. |
| Delete story posts | `mb-blog --delete-posts --yes`, after you type the story id. |
| Reset ledger | `mb-blog --reset-ledger --yes`; while posts are still on the platform it offers to delete them first, or **Reset anyway**. |
| Set origin | The time of the first post, in local time, with **Now** and **Now + 1 h**; stored in UTC. |
| Verbose for one run | Adds `-v` to the next tool run. |

**Configuration and Characters.** `project.yaml` is edited in forms, one tab per section, with a help text under each field. **Save** checks the whole file with the tools' own check and writes nothing if it fails; your comments in the file are kept. Saving shows warnings for changes with consequences (story mode, a model, the story id, a character id, a character name not found in the book). A character is disabled rather than removed (remove it by hand in `project.yaml` if needed); **Regenerate character** sets its next `regenerate` label.

**Characters.** A list of the story's characters (name, short identity, enabled or disabled); a click opens the character's form, which links to the character's public Bluesky page.

**Chronicle, Cost, Logs.** A read-only table of the entries with their ledger status (**Try another origin** shows the due times for another start time, before **Set origin**; nothing is written); tokens and estimated cost per model, with the prices editable (stored in `ongoing_blog/prices.yaml`; an estimate only, your provider's invoice is the reference); the logs with filters, **Open in OS** and **Rotate log** (the log becomes `.1`, older files move up).

The command-line tools below stay available and work as before.

### Words used in this manual

| Word | Meaning |
| --- | --- |
| Repository folder | The folder that contains `pyproject.toml`. Run every command from here. |
| Project folder | One story. It holds your settings, the source book, and the files the tools write. Example: `test_data/the_gift_of_the_magi`. |
| Chronicle | `chronicle.yaml`: the list of posts (entries), each with its text and its delay (`publish_after`) from the first post. |
| Entry | One post in the chronicle, with an id such as `e-0001`. |
| Part | A slice of the book. `mb-generate` writes one part per run. |

### First-time setup

1. Install [uv](https://docs.astral.sh/uv/), then install the dependencies from the repository folder:

   ```powershell
   uv sync
   ```

2. Copy `.env.example` to `.env` in the repository folder and fill in the values:
   - `OPENAI_API_KEY`, needed by `mb-generate`.
   - A Bluesky handle and app password for each account, needed by `mb-blog`. Use the variable names given in your `project.yaml` (`handle_env` and `app_password_env` of each character). To create the account and the app password, see [docs/bluesky_how.md](docs/bluesky_how.md).

   `.env` is read from the folder you run the command from. Variables already set in your environment take priority. Never commit `.env`.

### The workflow

1. **Create a project folder.** Copy `test_data/the_gift_of_the_magi` as a starting point. Put your book in it and edit `project.yaml`.
2. **Generate the posts:** `uv run mb-generate <project folder>`. Each run adds one part of the book to the chronicle. Run it again for the next part.
3. **Check the posts:** `uv run mb-blog <project folder> --dry-run` lists every post in order, without publishing.
4. **Publish:** set `publishing.origin` (the time of the first post) and `publishing.dry_run: false` in `project.yaml`, then run `uv run mb-blog <project folder>` regularly, or use the publish-until-done script.

### Files in a project folder

| File | Written by | Purpose |
| --- | --- | --- |
| `project.yaml` | you | All the settings: the story, the story mode, the characters and their accounts, the source file, the schedule, the writing style, the AI models, and publishing. Read by both tools. |
| The source document (`.txt` or `.epub`) | you | The book the posts are made from. |
| `chronicle.yaml` | `mb-generate` | The posts. You may edit it by hand; your edits are kept when the next part is added. |
| `generation-progress.yaml` | `mb-generate` | Where the story stopped in the book, and the parts already done. |
| `generation-usage.yaml` | `mb-generate` | One record per AI call, with tokens and an estimated cost (see [Costs](#costs)). |
| `cache-part-NNN-<stage>.yaml` | `mb-generate` | The result of each AI stage for each part, so a stage is never paid for twice. |
| `publication-ledger.yaml` | `mb-blog` | Which entries are published, when, and any errors. |
| `generator.log`, `blogger.log` | both tools | What each run did. |
| `.microblogger.lock` | the publish step | Present while `publish_until_done.py` (or the Project Manager) runs a step on the project, so two runs never publish at the same time. Removed at the end; a lock left by a crash is taken over. |

**A new project.** [docs/project_template.yaml](docs/project_template.yaml) is a `project.yaml` with every setting explained. Copy it into the project folder as `project.yaml` and replace its example values (`my-story`, `./source.txt`, the character `hero`). It starts in dry run, with no origin.

**Projects made before revision 4** (with a `generation-request.yaml`) are refused. Convert them once with `uv run python scripts/convert_revision3.py <project folder> --write` (see [scripts/](scripts/readme.md)).

### Story modes and characters

Every listed character blogs. `story_mode` says how the characters share accounts:

| Mode | Characters | Accounts | What is published |
| --- | --- | --- | --- |
| `SS` | one | one | The character's posts. |
| `SM` | two or more | one, shared | The posts of every character; each post starts with the character's name, for example `Jim: Back from work.` |
| `MM` | two or more | one each | Each character posts on their own account, and the characters react to each other: likes, replies, quote posts, reposts, follows and unfollows. |

The tools check that the mode fits the list: `SS` needs one character, `SM` needs every character on the same account variables, and `MM` needs a different account for each character. The chronicle depends on the mode: after a change of mode, run `mb-generate --redo-from 1`.

**A character in `project.yaml`:**

```yaml
characters:
  - id: jim                       # short id, used in the chronicle and in mentions
    name: "Jim"
    identity: "James Dillingham Young; Della's husband..."
    perspective: "first_person"
    handle_env: BLUESKY_HANDLE_FOR_TES_B      # variable names, never the values
    app_password_env: BLUESKY_APP_PASSWORD_FOR_TES_B
    service_url: "https://bsky.social"        # optional
    knows_at_start:                           # optional: who this character knows at the start
      della: "his wife; he loves her"
    regenerate: "v1"                          # optional: see "Regenerating one character"
```

| Setting | Default | Meaning |
| --- | --- | --- |
| `story_mode` | required | `SS`, `SM` or `MM` (table above). |
| `characters[].knows_at_start` | none | The other characters this one knows when the story starts, with their relationship. Later knowledge comes from the book. A character reacts to, mentions and follows only characters they know. |
| `interaction_level` | `normal` | MM only. How often the characters react: `low`, `normal` or `high`. |

**How the characters behave in MM mode.** A character reacts a few minutes to a few hours after a post, usually just after posting something themselves. Posts come before the reactions to them. A reply thread has at most three replies. A character mentioned in a post likes it. A character who knows another follows them. On a betrayal a character may unfollow, and follow again on a reconciliation. A character never reveals what they do not know yet, and does not post a secret they keep from another character.

#### Mentions

In MM mode, the AI writes `@{id}` (for example `@{jim}`) to mention a character the writer knows. When the post is published it becomes `Jim (@jim-handle.bsky.social)` with a link to Jim's account. Because a handle is longer than `@{jim}`, the AI writes posts up to `max_post_length - link_buffer` characters. In SS and SM mode, names are plain text.

#### Adding or removing a character

- **Add:** list the character in `project.yaml`. They write from the next part on. To give them posts in the parts already made, also give them a `regenerate` label (next section).
- **Remove:** delete the character from the list. Their entries stay in the chronicle but are no longer published, nor are the reactions to them.
- **Disable:** set `enabled: false` on the character. It is then treated exactly as if it were removed (no new posts, nothing of it published, the others no longer mention, react to or follow it in new parts), but its settings stay in the file. Disabled characters do not count for the story mode: MM still needs two enabled characters. Its account variables are not needed to publish, but `--delete-posts` needs them, because it deletes the character's earlier posts too. Set `enabled: true` again to bring it back; to fill the parts it missed, also give it a new `regenerate` label.

#### Regenerating one character

To have one character's posts written again (for example after you changed Jim's `identity`), give that character a `regenerate` label, or change it:

1. Jim has no label, or `regenerate: "v1"`, and the chronicle is made.
2. You change Jim's identity and set `regenerate: "v2"`.
3. The next `mb-generate` runs see that the chronicle was made with Jim at `v1` (or with no label). They write Jim's posts and the reactions that involve him again, one part per run, from the first part. The other characters' posts stay as they are.
4. When the last part is done, `v2` is stored in the chronicle. Later runs see the same label in both places and continue the story normally.

Why a label and not `regenerate: true`? `true` would still be true at the next run, so Jim would be regenerated again and again, and the tool never changes your `project.yaml` to switch it off. A label says *which version* you want: once the chronicle has that version, nothing more happens. To regenerate again later, choose a new label, such as `v3`.

Regenerated entries that land before the last published entry are held back (see [Good to know](#publish-the-posts-mb-blog)).

### Generate the posts: `mb-generate`

```powershell
uv run mb-generate test_data/the_gift_of_the_magi
uv run mb-generate test_data/the_gift_of_the_magi -v
uv run mb-generate --help
```

**A run writes one part of the story, then stops.** It:

1. Reads `project.yaml` and the book, and takes the next part of the book (where the last run stopped).
2. Runs three AI stages on that part: analyze the events, plan the posts, write the posts. In MM mode a fourth stage, **interactions**, adds the characters' reactions to each other. Each stage's result is saved in a cache file.
3. Checks the new posts. If a check fails, nothing is written.
4. Adds the posts to the end of `chronicle.yaml` and records the part in `generation-progress.yaml`.

When the whole book has been used, the run prints `the story is complete`. Later runs do nothing and cost nothing.

**Main generation settings in `project.yaml`:**

| Setting | Default | Meaning |
| --- | --- | --- |
| `source.document_path` | required | The book file, in the project folder. |
| `source.start_marker` | none | The story starts at the first occurrence of this text; anything before it (title page, preface) is skipped. |
| `schedule.frequency` | — | Time between two posts, for example `4h` or `1d`. |
| `schedule.max_posts_per_calendar_day` | none | Upper limit of posts per day. |
| `schedule.allowed_hours` | none | Preferred hours of the day. A hint for the AI only; not enforced. |
| `content.max_post_length` | — | Maximum characters per post on the platform. |
| `content.link_buffer` | `50` | Characters kept free for names and links: the AI writes at most `max_post_length - link_buffer` characters (see [Mentions](#mentions)). |
| `generation.models` | `gpt-4o` | The AI model for each stage (`chapter_analysis`, `story_planning`, `blog_generation`, and `interactions` in MM mode). |
| `generation.batch_source_chars` | `20000` | Maximum characters of the book in one part. This sets the cost of a run. |
| `generation.batch_entries` | `20` | About how many posts to write per part. A target; the AI decides the exact number. |
| `generation.allow_research` | — | Must be `false`. Web research is not available yet. |

**Options:**

| Option | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `-v`, `--verbose` | Also show debug details in the console and in `generator.log`. |
| `--redo-from N` | Generate part `N` and all later parts again. Their cache files are deleted and the chronicle is cut back to where part `N` started. `--redo-from 1` starts the story over. |
| `--allow-mixed-settings` | Continue with a different model or prompt than the last part used. Without it, the run stops and names the change. |
| `-h`, `--help` | Show the usage and stop. |

**Changing the model or a prompt.** After a change, a normal run stops to avoid a story written with mixed settings. Either regenerate with `--redo-from N`, or continue with `--allow-mixed-settings`. The next runs then need no flag.

**If a run fails** (for example a network error), run it again. Stages that finished are read from their cache files and are not paid for again. Deleting a cache file of a finished part has no effect; use `--redo-from` instead.

> **Cost:** a run that calls the AI costs money. See [Costs](#costs).

Exit codes: `0` success, including a run on a story that is already complete; `1` an error (the reason is in the console and in `generator.log`); `2` bad arguments.

### Publish the posts: `mb-blog`

```powershell
uv run mb-blog test_data/the_gift_of_the_magi --dry-run
uv run mb-blog test_data/the_gift_of_the_magi
uv run mb-blog test_data/the_gift_of_the_magi --testconn
uv run mb-blog --help
```

| Command | What it does |
| --- | --- |
| `mb-blog PROJECT_DIR` | Publishes the posts that are due now, in order, and records each one in `publication-ledger.yaml`. Stops at the first failure. If nothing is due, it says so. With `publishing.dry_run: true` in `project.yaml`, it behaves as `--dry-run`. |
| `--dry-run` | Lists every post in order, immediately. Publishes nothing and writes nothing. |
| `--testconn` | Logs in to the account and reads the profile. Posts nothing. Prints the handle, never the password. |
| `--delete-posts --yes` | Deletes **every post of every character's Bluesky account**, so the story can start again. In MM mode it also deletes the likes and reposts of the characters' posts, and the follows between the characters; it never removes a follow of another account. Posts already deleted by hand do not stop it, and posts the ledger does not know are deleted too. Use it only with an account that holds nothing but the story. Bluesky limits deletions; if it stops on a rate limit (exit 1), run it again the next day. |
| `--reset-ledger --yes` | Marks every entry as unpublished again. Refused while posts are still on Bluesky: run `--delete-posts --yes` first. |
| `--shift-missed` | After a pause (PC off, script stopped), moves the rest of the story later by the time missed, instead of catching up the missed posts one by one. Posts nothing and needs no credentials. Changes nothing when no post is missed. |
| `-v`, `--verbose` | Adds debug lines to the console and to `blogger.log`. |

**Main settings in `project.yaml`:**

| Setting | Meaning |
| --- | --- |
| `characters[].handle_env`, `characters[].app_password_env` | For each character, the names of the environment variables that hold the Bluesky handle and app password. Never the values. |
| `publishing.origin` | The date and time of the first post, for example `"2026-12-07T18:10:00Z"`. Each post is due at origin + its `publish_after`. Required to publish. |
| `publishing.dry_run` | `true` = never publish; every run is a dry run. |
| `publishing.catch_up_after` | A post due longer ago than this is *missed* (after a pause) and is caught up. Default `30m`, at least `1m`. |
| `publishing.catch_up_spacing` | While catching up, at most one missed post per this time. Default `10m`. |
| `content.language` | The language of the posts: a code such as `en` or `fr`, or `source` for the language of the book. Default `en`; the template uses `source`. |
| `auto_continue` | `true` = generate the next part automatically when few posts are left (see below). Default `false`. |
| `continue_when_unpublished_below` | The "few posts left" limit for auto-continue. Default `5`. |
| `verbose` | `true` = always log debug lines, as with `-v`. |

**Good to know:**

- Posts are published in order and never skipped, and the schedule never moves by itself: a post published a few minutes late does not delay the next ones.
- **Catch-up after a pause.** Posts due longer ago than `catch_up_after` (30 minutes) are *missed*. They are published in order, at most one per `catch_up_spacing` (10 minutes) and one per run, until the story is on time again; the following posts keep their own times. Example: entries every 2 hours and the PC off from 09:00 to 15:00: the posts due at 10:00, 12:00 and 14:00 go out at 15:00, 15:10 and 15:20 (with a check every 10 minutes), and the 16:00 post at 16:00. To move the rest of the story instead, run `--shift-missed`.
- A temporary error (network, rate limit) is retried after 5 s and 15 s, then again on the next run. A permanent error stops publishing at that entry. Fix the cause, then set the entry's `status` back to `unpublished` in `publication-ledger.yaml`.
- If a credential variable of any character is missing, the run names it and stops before posting.
- **Short log.** A run with nothing to publish writes one line, for example `entry e-0033 is due at …; nothing is due yet`. The run header (a blank line and a banner) is written only when a run does something, so a scheduled task does not fill `blogger.log`.
- **Entries added in the past are held back.** If a new part or a regenerated character puts entries before the last published one, they are not published (the story would no longer be in order). The run says how many are held back. They are published after a reset: `--delete-posts --yes`, then `--reset-ledger --yes`.
- **A post that is still too long** after the names and links are filled in loses its links one at a time, from the end. If it is still too long, it is cut and ends with "…", and the log suggests a larger `content.link_buffer`. Neither stops the run.

**Auto-continue.** With `auto_continue: true`, a publish run first runs `mb-generate` for the next part when fewer than `continue_when_unpublished_below` posts are left unpublished. It never runs in a dry run, and its AI calls cost money. If the generation fails, the error is logged and publishing goes on with the posts already in the chronicle.

Exit codes: `0` success, nothing due, or dry run; `1` an error or a failed entry; `2` bad arguments.

### Publish until done (real-life test)

The script runs a publish step (the normal `mb-blog` run, under the project lock) again and again, waiting the interval after each step, until every post is published. It is in [`scripts/`](scripts/readme.md).

> **This posts to the live service.** Set `publishing.dry_run: false` in `project.yaml`, set the credentials, and use a test account.

```powershell
uv run python scripts/publish_until_done.py test_data/the_gift_of_the_magi
uv run python scripts/publish_until_done.py test_data/the_gift_of_the_magi --interval 5
```

| Argument | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `--interval MINUTES` | Wait after each run. Default 10, at least 1. |

- At start it prints the **suggested check interval** of the chronicle (written by `mb-generate`: half the usual time between posts, between 5 and 60 minutes, and at most `catch_up_after`), and warns when `--interval` is longer than `catch_up_after`: on-time posts would then count as missed and be spaced out.
- If another run holds the project lock (for example the Project Manager), it prints one line and waits for the next check.
- It stops with exit `0` when every post is published, and with exit `1` when a post fails permanently or a run cannot start (for example, missing credentials). The message says why.
- With `auto_continue: true`, it also generates the next part when few posts are left, so a long story keeps going.
- Stop it at any time with Ctrl+C. After a stop or a reboot, run it again: it continues from the next unpublished post. A crash at the exact moment a post is sent can cause that one post to be published twice (see [docs/design.md](docs/design.md) §9).

### Costs

Every AI call made by `mb-generate` adds a record to `generation-usage.yaml`: the part, the stage, the model, the tokens used, and an estimated cost in USD. Each run ends with its total.

The estimate uses your price file, `ongoing_blog/prices.yaml` in the repository folder (git-ignored, so your prices stay local). A model without a price there, a missing file or an invalid one shows no estimate (`estimated_usd: null`) and never stops a run. Your provider's invoice is always the reference.

```yaml
schema_version: 1
models:
  gpt-4o: { input_per_million: 2.50, output_per_million: 10.00 }      # USD per million tokens
  gpt-6-luna: { input_per_million: 0.10, output_per_million: 0.50 }
```

Runs that read every stage from its cache file make no AI call and cost nothing.

---

## Expenses

Provider dashboard snapshots, as reported by the operator. The usage log in each project folder holds the per-call detail.

| Date | Requests | Total tokens | Spent | Rate-limit utilization | Test performed |
| --- | --- | --- | --- | --- | --- |
| before the usage log existed | 12 | 33,646 | about $0.12 | not recorded | Early test runs (not itemized). |
| 2026-12-08 | 22 | 53,701 | $0.19 | 1.2% | Test runs up to the 20,000-character Musketeers measurement (not itemized). |
| 2026-12-08 (later) | 28 | 77,501 | $0.27 | 1.6% | Musketeers fresh measurement, 2 parts at 26,600 characters: 6 requests, 23,800 tokens, $0.08. This matches the increase since the previous row exactly. |
| 2026-12-08 (model test) | 62 | 342,620 | $1.91 | 1.6% | Four-model comparison on parts 1 and 2 of the Musketeers, 7 requests per model. The four model totals add up to 236,776 tokens and 28 requests. The rest of the increase since the previous row (6 requests, 28,343 tokens) is not itemized yet. |

**Model comparison.** The four-model comparison on the Musketeers (GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Sol, GPT-6.2 Astra) cost about $1.18 in estimated calls, from $0.01 for Luna to $0.84 for Astra. Prices, token counts and the posts of each model are in [tests_models.md](test_data/the%20three%20musketeers/tests_models.md). Add their prices to `ongoing_blog/prices.yaml` to get an estimate for them.

**Estimated price for the whole Musketeers book** (estimates from two parts of 26,600 characters, about 50 parts for the book):

- With `gpt-6-luna` (the model now used): two parts used 32,808 input and 18,127 output tokens, about $0.012 at $0.10 / $0.50 per million tokens. That is **roughly $0.30** for the book.
- With `gpt-4o` (the first measurement): about $0.04 per part, **roughly $2** for the book ($1.9 to $2.2 depending on where the cuts fall; about $2.4 with 20,000-character parts).

---

## Maintenance

### Project documents

| Document | Purpose |
| --- | --- |
| [docs/requirements.md](docs/requirements.md) | The specification. When this README and `docs/requirements.md` disagree, `docs/requirements.md` applies. |
| [docs/design.md](docs/design.md) | The design overview: principles, technology, repository layout, data flow, error handling, secrets, decisions. |
| [docs/bluesky_how.md](docs/bluesky_how.md) | How to create the Bluesky account and app password. |
| [test-manual-by-operator.md](test-manual-by-operator.md) | The manual acceptance runs the operator still has to do and record. Deleted when empty. |
| `.env.example` | The names of the environment variables. Copy it to `.env`. |
| `secrets.md` | Optional local record of accounts. Git-ignored; never commit it. |

### Project folders

| Folder | Purpose |
| --- | --- |
| [docs/](docs/readme.md) | The specification, the design, and the operator guides. |
| [src/microblogger/](src/microblogger/readme.md) | The Python package behind both tools. |
| [prompts/](prompts/readme.md) | The instructions given to the AI for each of the four stages. |
| [tests/](tests/readme.md) | Automated tests, run with pytest. |
| [test_data/](test_data/readme.md) | Sample books and project folders. |
| [scripts/](scripts/readme.md) | Helper scripts for the operator, such as the publish-until-done test. |

### Running the tests

Run from the repository folder:

```powershell
uv run pytest
```

| Goal | Command |
| --- | --- |
| Show each test name | `uv run pytest -v` |
| Run one test file | `uv run pytest tests/common/test_models.py` |
| Run one folder | `uv run pytest tests/blogger` |
| Run one test by name | `uv run pytest tests/blogger/test_runner.py::test_transient_failure_after_three_attempts_stops_the_run` |
| Run tests whose name matches a word | `uv run pytest -k epub` |
| Stop at the first failure | `uv run pytest -x` |

A passing run ends with a line such as `325 passed, 1 deselected`. These tests never post to Bluesky and never call OpenAI, so they need no account, no API key and no `.env` file; they never read `.env`, even when it exists.

**Live tests.** `tests/live/` posts on the two test accounts (`BLUESKY_HANDLE_FOR_TES_A` and `BLUESKY_HANDLE_FOR_TES_B` in `.env`): A posts, B follows, likes, replies, quotes, reposts and unfollows, then everything the test made is deleted. A normal `pytest` run skips them (the "1 deselected"). Run them only after a change to the publishing or Blogger code, so Bluesky does not flag the accounts for unusual activity:

```powershell
uv run pytest -m live
```

### Code quality check

`ruff` checks the code in `src/` for style problems, unused imports, import order and common bug patterns. Its settings are in `pyproject.toml` (`[tool.ruff]`).

```powershell
uv run ruff check
```

A clean run prints `All checks passed!`. Many findings can be fixed with `uv run ruff check --fix`.

### Secrets check

`tests/test_secrets.py` scans the committed text files for password-like and API-key-like values, checks that `project.yaml` files hold only variable names, and checks that `.gitignore` covers `.env` and `*.log`. It runs with the full suite, or alone:

```powershell
uv run pytest tests/test_secrets.py
```

### Quick chronicle check

The dry run is the fastest way to check that a chronicle is valid and reads in order. It needs no account and waits for nothing:

```powershell
uv run mb-blog test_data/the_gift_of_the_magi --dry-run
```

Each line `DRY RUN would publish e-0001: ...` shows what a real run would post. The same lines go to `blogger.log`.

### Maintenance rules

1. [docs/requirements.md](docs/requirements.md) is the specification; [docs/design.md](docs/design.md) and the folder readmes describe how the code meets it. Keep the three consistent with the code.
2. Update the documentation in the same change as the code it describes (see `.claude/rules/project-documentation.md`).
3. Prefer simple, maintainable solutions over new abstractions or dependencies.
4. Features listed under [Future possibilities](#future-possibilities) are not built without the operator's approval. A new feature starts with requirements and design, then code.
5. Record approved adjustments and new features as items in a `work-plan.md` file at the root (create it when needed, delete it when empty).

---

## Design

The design overview is in [docs/design.md](docs/design.md). The detailed design of each code folder is in that folder's readme:

| Folder | Design details |
| --- | --- |
| `src/microblogger/common/` | [Shared components](src/microblogger/common/readme.md) (design §4) |
| `src/microblogger/generator/` | [Story Generator](src/microblogger/generator/readme.md) (design §5) |
| `src/microblogger/blogger/` | [Blogger](src/microblogger/blogger/readme.md) (design §6) |
| `src/microblogger/publishing/` | [Publishing interface](src/microblogger/publishing/readme.md) (design §7) |
| `tests/` | [Testing design](tests/readme.md) (design §11) |

---

## Future possibilities

These ideas are outside the current scope. They are recorded for later and are not built without approval.

### Answering the audience

The characters already react to each other (MM mode). Next, let an AI agent answer the people who reply to a character's posts, from the character's profile (identity, knowledge, story so far):

- Reply to comments and mentions.
- Stay in character during conversations.
- Respect what the character knows at that point in the story, and the story's chronology.
- Keep apart what the character knows and what the reader knows.

### Other publishing platforms

Support other microblogging services besides Bluesky, for example Threads, Tumblr, Mastodon and Micro.blog.

### Audience and story analytics

Measure how readers engage with the stories: followers, likes, replies, reposts and overall engagement.

### Stories from a description

Build a story from a description and web research instead of a book. For example: *"Create blog entries for the Apollo 13 crew, from the morning of the launch until their return to Earth."*

### Project Manager on the local network

Open the Project Manager's page from another computer on the local network, for example a Windows PC used for testing. The approved design serves the page on `127.0.0.1` only ([docs/requirements.md](docs/requirements.md) GUI-1 and §2.2), so it opens only on the machine that runs `mb-gui`. Raised in the requirements review of revision 5 (2026-12-22) and kept for later by the operator.

Why it needs care: the page can delete every post of the story's accounts and lists the machine's folders. Even on `127.0.0.1`, other programs on the same machine can reach the port, and so can a web page open in the operator's browser (DNS rebinding). On the network, anyone who can reach the port could use the page.

Proposal for when it is taken up:

- An opt-in setting, off by default (for example `mb-gui --host 0.0.0.0`), that serves the page on the local network.
- Allowed only with a random access token in the address that `mb-gui` prints.
- By default, keep `127.0.0.1` and accept only requests whose `Host` header is `127.0.0.1` or `localhost` on the app's port.
- Update GUI-1 and §2.2 of the requirements in the same change. The one-app-per-folder lock (GUI-1) is not affected.
