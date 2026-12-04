# Micro Blogger

## 1. Project Overview

Micro Blogger is a Python application that automatically publishes short blog posts on social media platforms.

Posts describe events from a predefined story, written from the perspective of one or more characters.

**Example:** D'Artagnan, from *The Three Musketeers*, publishes daily posts describing his adventures as the story unfolds. Depending on the events, he may publish more than once a day.

The stories and their associated posts are defined or generated in advance. The application publishes them according to a predefined schedule.

The initial objective is to experiment with automated storytelling through microblogging platforms and observe how audiences interact with the characters and their stories.

## User Manual

### Story Generator: `mb-generate`

`mb-generate` builds the Story Chronicle (`chronicle.yaml`) for one project folder. The project folder holds `generation-request.yaml` and the source document it names. See `test_data/the_gift_of_the_magi/` for an example.

Usage, run from the project folder that contains `pyproject.toml`:

```powershell
uv run mb-generate test_data\the_gift_of_the_magi
uv run mb-generate test_data\the_gift_of_the_magi -v
uv run mb-generate --help
```

| Argument | Meaning |
| --- | --- |
| `PROJECT_DIR` | The project folder. Required. |
| `-v`, `--verbose` | Also show debug details (input sizes, prompt names) in the console and in `generator.log`. |
| `-h`, `--help` | Show the usage and stop. |

What a run does:

- Reads `generation-request.yaml` and the source document.
- For each of the three stages, uses its cache file if one exists (`cache-chapter-analysis.yaml`, `cache-story-planning.yaml`, `cache-blog-generation.yaml`). Otherwise it calls the AI model and saves the result to the cache file.
- Checks the chronicle. If a check fails, nothing is written and the old `chronicle.yaml` is kept.
- Writes `chronicle.yaml` last. Progress and errors go to the console and to `generator.log`.

To regenerate one stage, delete its cache file and run again. Stages whose cache files are still present are not repeated.

> **Current state (Phase 2):** the AI call is not wired in yet (Phase 5). A run succeeds only when all three cache files already exist. Without them, the run stops with a message that says the AI call is not available yet.

Exit codes: `0` success; `1` an error (the reason is in the console and in `generator.log`); `2` bad arguments.

### Blogger: `mb-blog`

Not yet available. It arrives in Phase 3 (fake publisher) and Phase 4 (Bluesky).

## Developer

Design and test strategy: [`design.md`](design.md) §11 (testing design) and §3 (repository layout). The folder readmes describe each part of the code.

### Running the tests

Run these commands from the project folder (the one that contains `pyproject.toml`).

First time only, install the dependencies:

```powershell
uv sync
```

Run the full test suite:

```powershell
uv run pytest
```

Useful variations:

| Goal | Command |
| --- | --- |
| Show each test name | `uv run pytest -v` |
| Run one test file | `uv run pytest tests/common/test_models.py` |
| Run tests whose name matches a word | `uv run pytest -k epub` |
| Stop at the first failure | `uv run pytest -x` |

A passing run ends with a line such as `114 passed` (the number grows as tests are added). The tests never post to Bluesky and never call OpenAI, so they need no account, no API key, and no `.env` file.

### Project folders

| Folder | Purpose |
| --- | --- |
| [src/microblogger/](src/microblogger/readme.md) | The Python package behind both utilities. |
| [tests/](tests/readme.md) | Automated tests, run with pytest. |
| [test_data/](test_data/readme.md) | Sample source documents and project folders for the tests. |

## 2. Development Approach

This project is developed with the assistance of AI agents throughout the development process.

Development follows these steps:

1. **Project description:** Establish and maintain a clear project vision and scope.
2. **Requirements:** Define functional and non-functional requirements.
3. **Design:** Establish the software architecture and technical design.
4. **Work plan:** Break implementation into manageable tasks.
5. **Implementation:** Execute the work plan, using AI agents as development assistants.

Each phase should produce documented artifacts that can be used by subsequent phases.

Requirements and design decisions should be documented before implementation. Avoid introducing unnecessary complexity or making architectural decisions prematurely.

## 3. Phase 1 — Proof of Concept

The first phase focuses on publishing a single character's story through Bluesky.

### Scope and constraints

- Only one character is supported.
- The character has one manually created Bluesky account.
- Account credentials and publishing configuration are provided through project configuration.
- Story content and publishing timestamps are generated in advance.
- Publishing is automatic, based on the predefined schedule.
- Python is the primary development language.
- The publishing service must be abstracted so that other platforms can be supported in the future.

Multi-character stories, multiple accounts and social interactions are explicitly outside the scope of Phase 1.

## 4. Main Components

The application consists of two independent command-line utilities:

- **Story Generator** — uses an AI agent (OpenAI Agent SDK) to analyze a source document and produce the character's posts with a relative publishing schedule (the *Story Chronicle*).
- **Blogger** — reads the Story Chronicle and publishes due entries on the configured platform (Bluesky in Phase 1), tracking what has been published.

Longer term, the Story Generator may also build a story from a user-supplied description and web research (for example: *"Create blog entries for the Apollo 13 crew, covering the period from the morning of the launch until their return to Earth."*). Phase 1 always works from a dedicated source document, such as a public-domain book from [Project Gutenberg](https://www.gutenberg.org/).

## 5. Requirements

The Phase 1 requirements are specified in [`requirements.md`](requirements.md). It is the reference for:

- Functional requirements of the Story Generator and the Blogger.
- Official artifact names and the project-folder layout.
- Data and configuration contracts (Generation Request, Story Chronicle, Project Configuration, Publication Ledger, generator cache files).
- Scheduling, missed posts, retries, duplicate prevention and error handling.
- Credentials handling, command-line interface, logging and testing.

When this README and `requirements.md` disagree on Phase 1 details, `requirements.md` applies.

## 6. Technical Guidelines

- **Language:** Python.
- **AI integration:** OpenAI Agent SDK.
- **Initial publishing platform:** Bluesky.
- **Publishing architecture:** Platform-independent interface with service-specific implementations.
- **Development process:** Requirements and design first, implementation afterward.

Keep the implementation simple and proportional to the proof-of-concept requirements.

Avoid unnecessary abstractions, dependencies and infrastructure. Future functionality should not complicate Phase 1 unless a small design decision can prevent substantial rework later.

## 7. Future Possibilities

The following ideas are outside the scope of Phase 1. They are recorded as potential future enhancements and should not influence the initial implementation unless explicitly approved.

### 7.1. Multiple Characters

### 7.1.1. Multiple Characters on the same Account

Support multiple characters, using the same account. Each characters would pre-post the text with their respective identity. 

Example: (account "Adventure to the north pole") 
- (Post-1) Joe: It's cold outside.
- (Post-2) Marcel: I saw a fish.

### 7.1.2 Multiple Characters and Accounts

Support multiple characters, each with an independent social media identity.

Potentially support several characters within the same story, as well as multiple stories running simultaneously.

Investigate [Micro.blog](https://micro.blog/), which supports multiple blogs under a single account.

### 7.2. Character Interaction

Maintain a character profile containing background information, personality, knowledge and relevant story context.

Use this information to allow an AI agent to interact with users who respond to the character's posts.

Potential functionality includes:

- Replying to comments and mentions.
- Maintaining character consistency during conversations.
- Ensuring responses respect the character's knowledge and the story's chronology.
- Distinguishing between information known by the character and information known by the reader.

### 7.3. Additional Publishing Platforms

Support additional microblogging services beyond Bluesky.

Potential candidates include:

- Threads.
- Tumblr.
- Mastodon.
- Micro.blog.

### 7.4. Audience and Story Analytics

Explore ways to measure audience engagement and understand how readers interact with the stories.

Potential metrics include followers, likes, replies, reposts and overall story engagement.

---

## 8. Instructions for AI Agents

AI agents contributing to this project must follow these guidelines:

1. Treat this README as the primary description of the project vision and current scope, and `requirements.md` as the specification of Phase 1.
2. Respect the Phase 1 constraints. Do not implement future features without explicit authorization.
3. Do not assume unresolved design decisions have already been made.
4. When a decision is required, explain the alternatives and their implications before committing to an approach.
5. Keep requirements, design documents and implementation consistent with one another.
6. Prefer simple, maintainable solutions over unnecessary abstractions.
7. Update the documentation when approved decisions change the project scope, architecture or behavior.
8. Do not begin implementation of a component until its requirements and design have been established and approved.

**Immediate development objective:** Finalize the requirements in `requirements.md`, then proceed to software design.
