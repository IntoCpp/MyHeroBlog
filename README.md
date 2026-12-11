# Micro Blogger

Micro Blogger publishes a story on social media as a series of short posts, written by one of the story's characters.

**Example:** D'Artagnan, from *The Three Musketeers*, posts about his adventures as they happen in the book, several times a day.

It has two command-line tools:

- **`mb-generate`** reads a book (plain text or EPUB) and uses an AI model to write the character's posts, each with a delay from the first post. The result is the **chronicle**, `chronicle.yaml`.
- **`mb-blog`** publishes the chronicle's posts on Bluesky when each one is due, and remembers which posts are already out.

The posts are written in advance; publishing then follows the schedule. The current version supports one character, one Bluesky account and one story per project folder.

---

## User manual

### Words used in this manual

| Word | Meaning |
| --- | --- |
| Repository folder | The folder that contains `pyproject.toml`. Run every command from here. |
| Project folder | One story. It holds your settings, the source book, and the files the tools write. Example: `test_data\the_gift_of_the_magi`. |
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
   - The Bluesky handle and app password, needed by `mb-blog`. Use the variable names given in your `project.yaml`. To create the account and the app password, see [bluesky_how.md](bluesky_how.md).

   `.env` is read from the folder you run the command from. Variables already set in your environment take priority. Never commit `.env`.

### The workflow

1. **Create a project folder.** Copy `test_data\the_gift_of_the_magi` as a starting point. Put your book in it and edit `generation-request.yaml` and `project.yaml`.
2. **Generate the posts:** `uv run mb-generate <project folder>`. Each run adds one part of the book to the chronicle. Run it again for the next part.
3. **Check the posts:** `uv run mb-blog <project folder> --dry-run` lists every post in order, without publishing.
4. **Publish:** set `publishing.origin` (the time of the first post) and `publishing.dry_run: false` in `project.yaml`, then run `uv run mb-blog <project folder>` regularly, or use the publish-until-done script.

### Files in a project folder

| File | Written by | Purpose |
| --- | --- | --- |
| `generation-request.yaml` | you | The story, the character, the source file, the schedule, the writing style, and the AI models. |
| The source document (`.txt` or `.epub`) | you | The book the posts are made from. |
| `project.yaml` | you | Publishing settings: platform, account variable names, start time, dry run, auto-continue. |
| `chronicle.yaml` | `mb-generate` | The posts. You may edit it by hand; your edits are kept when the next part is added. |
| `generation-progress.yaml` | `mb-generate` | Where the story stopped in the book, and the parts already done. |
| `generation-usage.yaml` | `mb-generate` | One record per AI call, with tokens and an estimated cost (see [Costs](#costs)). |
| `cache-part-NNN-<stage>.yaml` | `mb-generate` | The result of each AI stage for each part, so a stage is never paid for twice. |
| `publication-ledger.yaml` | `mb-blog` | Which entries are published, when, and any errors. |
| `generator.log`, `blogger.log` | both tools | What each run did. |

### Generate the posts: `mb-generate`

```powershell
uv run mb-generate test_data\the_gift_of_the_magi
uv run mb-generate test_data\the_gift_of_the_magi -v
uv run mb-generate --help
```

**A run writes one part of the story, then stops.** It:

1. Reads `generation-request.yaml` and the book, and takes the next part of the book (where the last run stopped).
2. Runs three AI stages on that part: analyze the events, plan the posts, write the posts. Each stage's result is saved in a cache file.
3. Checks the new posts. If a check fails, nothing is written.
4. Adds the posts to the end of `chronicle.yaml` and records the part in `generation-progress.yaml`.

When the whole book has been used, the run prints `the story is complete`. Later runs do nothing and cost nothing.

**Main settings in `generation-request.yaml`:**

| Setting | Default | Meaning |
| --- | --- | --- |
| `source.document_path` | required | The book file, in the project folder. |
| `source.start_marker` | none | The story starts at the first occurrence of this text; anything before it (title page, preface) is skipped. |
| `schedule.frequency` | — | Time between two posts, for example `4h` or `1d`. |
| `schedule.max_posts_per_calendar_day` | none | Upper limit of posts per day. |
| `schedule.allowed_hours` | none | Preferred hours of the day. A hint for the AI only; not enforced. |
| `content.max_post_length` | — | Maximum characters per post. |
| `generation.models` | `gpt-4o` | The AI model for each stage (`chapter_analysis`, `story_planning`, `blog_generation`). |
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
uv run mb-blog test_data\the_gift_of_the_magi --dry-run
uv run mb-blog test_data\the_gift_of_the_magi
uv run mb-blog test_data\the_gift_of_the_magi --testconn
uv run mb-blog --help
```

| Command | What it does |
| --- | --- |
| `mb-blog PROJECT_DIR` | Publishes the posts that are due now, in order, and records each one in `publication-ledger.yaml`. Stops at the first failure. If nothing is due, it says so. With `publishing.dry_run: true` in `project.yaml`, it behaves as `--dry-run`. |
| `--dry-run` | Lists every post in order, immediately. Publishes nothing and writes nothing. |
| `--testconn` | Logs in to the account and reads the profile. Posts nothing. Prints the handle, never the password. |
| `--delete-posts --yes` | Deletes **every post of the Bluesky account**, so the story can start again. Posts already deleted by hand do not stop it, and posts the ledger does not know are deleted too. Use it only with an account that holds nothing but the story. Bluesky limits deletions; if it stops on a rate limit (exit 1), run it again the next day. |
| `--reset-ledger --yes` | Marks every entry as unpublished again. Refused while posts are still on Bluesky: run `--delete-posts --yes` first. |
| `-v`, `--verbose` | Adds debug lines to the console and to `blogger.log`. |

**Main settings in `project.yaml`:**

| Setting | Meaning |
| --- | --- |
| `account.handle_env`, `account.app_password_env` | The names of the environment variables that hold the Bluesky handle and app password. Never the values. |
| `publishing.origin` | The date and time of the first post, for example `"2026-12-07T18:10:00Z"`. Each post is due at origin + its `publish_after`. Required to publish. |
| `publishing.dry_run` | `true` = never publish; every run is a dry run. |
| `auto_continue` | `true` = generate the next part automatically when few posts are left (see below). Default `false`. |
| `continue_when_unpublished_below` | The "few posts left" limit for auto-continue. Default `5`. |
| `verbose` | `true` = always log debug lines, as with `-v`. |

**Good to know:**

- Posts are published in order and never skipped. A late post moves the following ones, so they keep their spacing; overdue posts do not go out in a burst.
- A temporary error (network, rate limit) is retried after 5 s and 15 s, then again on the next run. A permanent error stops publishing at that entry. Fix the cause, then set the entry's `status` back to `unpublished` in `publication-ledger.yaml`.
- If a credential variable is missing, the run names it and stops before posting.

**Auto-continue.** With `auto_continue: true`, a publish run first runs `mb-generate` for the next part when fewer than `continue_when_unpublished_below` posts are left unpublished. It never runs in a dry run, and its AI calls cost money. If the generation fails, the error is logged and publishing goes on with the posts already in the chronicle.

Exit codes: `0` success, nothing due, or dry run; `1` an error or a failed entry; `2` bad arguments.

### Publish until done (real-life test)

The script runs `mb-blog` again and again, waiting between runs, until every post is published. It is in [`scripts/`](scripts/readme.md).

> **This posts to the live service.** Set `publishing.dry_run: false` in `project.yaml`, set the credentials, and use a test account.

```powershell
uv run python scripts/publish_until_done.py test_data\the_gift_of_the_magi
uv run python scripts/publish_until_done.py test_data\the_gift_of_the_magi --interval 300
```

| Argument | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `--interval SECONDS` | Wait between runs. Default 60. |

- It stops with exit `0` when every post is published, and with exit `1` when a post fails permanently or a run cannot start (for example, missing credentials). The message says why.
- With `auto_continue: true`, it also generates the next part when few posts are left, so a long story keeps going.
- Stop it at any time with Ctrl+C. After a stop or a reboot, run it again: it continues from the next unpublished post. A crash at the exact moment a post is sent can cause that one post to be published twice (see [design.md](design.md) §9).

### Costs

Every AI call made by `mb-generate` adds a record to `generation-usage.yaml`: the part, the stage, the model, the tokens used, and an estimated cost in USD. Each run ends with its total.

The estimate uses the price table in `src/microblogger/generator/usage.py`. A model without a price there shows no estimate (`estimated_usd: null`). Your provider's invoice is always the reference.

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

**Model comparison.** The four-model comparison on the Musketeers (GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Sol, GPT-6.2 Astra) cost about $1.18 in estimated calls, from $0.01 for Luna to $0.84 for Astra. Prices, token counts and the posts of each model are in [tests_models.md](test_data/the%20three%20musketeers/tests_models.md). These models are not yet in the price table in `usage.py`, so the usage log shows no estimate for them.

**Estimated price for the whole Musketeers book** (estimates from two parts of 26,600 characters, about 50 parts for the book):

- With `gpt-6-luna` (the model now used): two parts used 32,808 input and 18,127 output tokens, about $0.012 at $0.10 / $0.50 per million tokens. That is **roughly $0.30** for the book.
- With `gpt-4o` (the first measurement): about $0.04 per part, **roughly $2** for the book ($1.9 to $2.2 depending on where the cuts fall; about $2.4 with 20,000-character parts).

---

## Maintenance

### Project documents

| Document | Purpose |
| --- | --- |
| [requirements.md](requirements.md) | The specification. When this README and `requirements.md` disagree, `requirements.md` applies. |
| [design.md](design.md) | The design overview: principles, technology, repository layout, data flow, error handling, secrets, decisions. |
| [test-manual-by-operator.md](test-manual-by-operator.md) | The manual acceptance runs the operator still has to do and record. Deleted when empty. |
| [bluesky_how.md](bluesky_how.md) | How to create the Bluesky account and app password. |
| `.env.example` | The names of the environment variables. Copy it to `.env`. |
| `secrets.md` | Optional local record of accounts. Git-ignored; never commit it. |

### Project folders

| Folder | Purpose |
| --- | --- |
| [src/microblogger/](src/microblogger/readme.md) | The Python package behind both tools. |
| [prompts/](prompts/readme.md) | The instructions given to the AI for each of the three stages. |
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

A passing run ends with a line such as `258 passed`. The tests never post to Bluesky and never call OpenAI, so they need no account, no API key and no `.env` file.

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
uv run mb-blog test_data\the_gift_of_the_magi --dry-run
```

Each line `DRY RUN would publish e-0001: ...` shows what a real run would post. The same lines go to `blogger.log`.

### Maintenance rules

1. `requirements.md` is the specification; [design.md](design.md) and the folder readmes describe how the code meets it. Keep the three consistent with the code.
2. Update the documentation in the same change as the code it describes (see `.claude/rules/project-documentation.md`).
3. Prefer simple, maintainable solutions over new abstractions or dependencies.
4. Features listed under [Future possibilities](#future-possibilities) are not built without the operator's approval. A new feature starts with requirements and design, then code.
5. Record approved adjustments and new features as items in a `work-plan.md` file at the root (create it when needed, delete it when empty).

---

## Design

The design overview is in [design.md](design.md). The detailed design of each code folder is in that folder's readme:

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

### Multiple characters

- **On one account.** Several characters share one account, and each post starts with the character's name. Example, for an account "Adventure to the North Pole": "Joe: It's cold outside." then "Marcel: I saw a fish."
- **On separate accounts.** Each character has its own social media identity. This could include several characters in the same story, and several stories running at the same time. [Micro.blog](https://micro.blog/), which supports several blogs under one account, is worth investigating.

### Character interaction

Keep a profile for each character (background, personality, knowledge, story context), and let an AI agent answer people who reply to the character's posts:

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

### One settings file per project

Merge `generation-request.yaml` into `project.yaml`, so all of a project's settings are in one place and there is only one file to look for.

### A desktop app for the operator

A GUI app that does the job of `publish_until_done.py`, and more:

- List several projects, and add a project to the list.
- Create a project: choose a source file and a project folder, and create the project's settings file or files.
- Edit a project's settings in forms, with a clear explanation of each option.
- Run the checks on a project (settings, credentials, connection).
- Start blogging a project, with visual cues that show which blogs are running and how far along each one is.
