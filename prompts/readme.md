# prompts

The instructions for the four AI stages of the Story Generator (stage 4 runs in MM mode only). Each stage has one file (requirement SG-24). Changing a prompt changes the output of the next run of that stage. Cached stages are not affected until their cache file is deleted.

| File | Stage | Purpose |
| --- | --- | --- |
| [chapter_analysis.md](chapter_analysis.md) | 1 | Reads the source chapter by chapter and extracts events, characters, places, a running summary, who learns of whom (knowledge), and where each character is (whereabouts). |
| [story_planning.md](story_planning.md) | 2 | Plans which events go into which post, for which character, and when (offsets). Applies each character's schedule, and `allowed_hours` as a soft hint. Interleaves the characters on one timeline; no secret posted where another character reads it. |
| [blog_generation.md](blog_generation.md) | 3 | Writes the posts in each character's voice, within the length limit (less `link_buffer`), the knowledge rules and the mention rules (`@{id}`). |
| [interactions.md](interactions.md) | 4 (MM) | Chooses the characters' reactions to each other: likes, replies, quotes, reposts, follows, unfollows, at the project's `interaction_level`. The tool checks the rules again and sets the times. |

The runner records the prompt file name and a short hash of its content in every cache file and in the log (see the generator readme, `src/microblogger/generator/readme.md`). That shows which prompt version produced a result.

Status: **drafts**. Revision 4 added `interactions.md` and the multi-character rules in the other three; some known issues remain (below). The operator reviews and approves these prompts before the first real run (work plan, Phase 5).

## Known issues

Found in the revision-4 test runs of `test_data/the_gift_of_the_magi` with gpt-4o:

1. **Secrets still leak.** Della posted "Found the perfect platinum fob chain for Jim's watch", and Jim liked it (the automatic like for a mention), which spoils the surprise. The "posts are public, do not post secrets" rule (MC-17 e) is in the three prompts and in every stage request in SM and MM mode (`part_runner._secret_rule`); it helped but did not remove the problem. Code cannot detect a secret. Options: a stronger model for `story_planning` and `blog_generation`; a check pass that rewrites a post which reveals a secret (one more AI call per part); or accept it.
2. **Reaction frequency.** The first run had a mention, a reply and a like on almost every post. `normal` was made sparser ("most posts get no reaction; a reply or a quote for about one post in four") and stage 3 mentions limited to about one post in four. Tune `interaction_level` or the prompt for more or less.
3. **Hashtags.** gpt-4o added hashtags to most posts in one run, though nothing asks for them. Add a content guideline when they are not wanted.
