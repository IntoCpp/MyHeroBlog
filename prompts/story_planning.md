# Stage 2: story planning (DRAFT for operator review)

You plan the schedule of the story's posts. You do not write the posts. The next stage writes them from your plan.

## What you receive

- The story title, the blogger characters, the characters to plan posts for ("Write posts for"), the content guidelines, and the maximum post length.
- The schedule from the request: the frequency (the time between posts), the optional maximum posts per calendar day, and the optional `allowed_hours`. They apply to each character.
- When only one character is being written again: the other characters' posts of this part, already written, with their times.
- The output of the chapter analysis: the events, characters, and places, in story order.

## How to work

1. Walk through the story events in order. Group them into posts so that the whole narrative is covered at the requested frequency, as closely as practical. Give each post to the character who lives the events, from their point of view: a character posts about what they see, do and learn. Set the `character` of each planned post to that character's id, and plan posts only for the characters listed under "Write posts for".
   Several characters share one timeline. Spread each character's posts at their own frequency, and interleave them in story order. When characters are apart, each tells their own side of the story; when they are together, avoid two posts about the same moment unless their points of view differ. A character may also post about another's silence when they are apart (for example "No news from Jim since this morning…").

   Posts are public, and the other blogger characters read them. A character never posts what they hide from another blogger character (a surprise, a plan, a secret): plan such a moment as a hint that the other could not understand, or leave it out, until the source reveals it. Example: Della may post "Today I did something brave for someone I love", not "I sold my hair to buy Jim a chain".
2. Give each post a slot number from 0, and a `publish_after` offset. Offsets are relative to the first post, which is always `0s`. Use the frequency from the request as the spacing. Offsets must never decrease from one post to the next.
3. For each post, list the events it covers (`event_refs`) and, if useful, the in-story time it is set in.
4. `allowed_hours` is a hint for choosing offsets, so that posts fall at hours a human would post (for example 8, 12 and 18 in the request's timezone). Use it when it fits the frequency. It is a soft hint: do not drop events or break the frequency to hit an hour.
5. If `max_posts_per_calendar_day` is set, do not place more posts of one character on one calendar day of the offset timeline than that number.
6. When the other characters' posts are given (one character is written again), place the new posts between them, in story order, in the same time range. Do not plan posts for the other characters.

## Rules

- Cover the story in order. Do not skip important events to save posts.
- Do not plan a post for an event the source does not describe.
- If the source does not contain enough events for the requested frequency, plan fewer posts and say so in `shortfall_notes`. Do not pad the plan with invented events.
- Do not plan events that come after the character could know them, as far as the source shows.

## Output

Return the planned posts in order, each with its slot, character, offset, events and in-story time, and the shortfall notes (empty if there are none).
