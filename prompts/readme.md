# prompts

The instructions for the three AI stages of the Story Generator. Each stage has one file (requirement SG-24). Changing a prompt changes the output of the next run of that stage. Cached stages are not affected until their cache file is deleted.

| File | Stage | Purpose |
| --- | --- | --- |
| [chapter_analysis.md](chapter_analysis.md) | 1 | Reads the source chapter by chapter and extracts events, characters, places, and a running summary. |
| [story_planning.md](story_planning.md) | 2 | Plans which events go into which post, and when (offsets). Applies the schedule, and `allowed_hours` as a soft hint. |
| [blog_generation.md](blog_generation.md) | 3 | Writes the posts in the character's voice, within the length limit and the knowledge rules. |

The runner records the prompt file name and a short hash of its content in every cache file and in the log (see the generator readme, `src/microblogger/generator/readme.md`). That shows which prompt version produced a result.

Status: **drafts**. The operator reviews and approves these prompts before the first real run (work plan, Phase 5).
