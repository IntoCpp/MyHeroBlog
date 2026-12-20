# prompts

The instructions for the four AI stages of the Story Generator (stage 4 runs in MM mode only). Each stage has one file (requirement SG-24). Changing a prompt changes the output of the next run of that stage. Cached stages are not affected until their cache file is deleted.

| File | Stage | Purpose |
| --- | --- | --- |
| [chapter_analysis.md](chapter_analysis.md) | 1 | Reads the source chapter by chapter and extracts events, characters, places, a running summary, who learns of whom (knowledge), and where each character is (whereabouts). |
| [story_planning.md](story_planning.md) | 2 | Plans which events go into which post, for which character, and when (offsets). Applies each character's schedule, and `allowed_hours` as a soft hint. Interleaves the characters on one timeline; no secret posted where another character reads it. |
| [blog_generation.md](blog_generation.md) | 3 | Writes the posts in each character's voice, within the length limit (less `link_buffer`), the knowledge rules and the mention rules (`@{id}`). |
| [interactions.md](interactions.md) | 4 (MM) | Chooses the characters' reactions to each other: likes, replies, quotes, reposts, follows, unfollows, at the project's `interaction_level`. The tool checks the rules again and sets the times. |

The runner records the prompt file name and a short hash of its content in every cache file and in the log (see the generator readme, `src/microblogger/generator/readme.md`). That shows which prompt version produced a result.

Status: **drafts**. Revision 4 added `interactions.md` and the multi-character rules in the other three; with gpt-4o, a character still sometimes posts a secret another character reads (see `review-multi-character.md`). The operator reviews and approves these prompts before the first real run (work plan, Phase 5).
