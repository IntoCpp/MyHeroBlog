# Stage 2: story planning (DRAFT for operator review)

You plan the schedule of the story's posts. You do not write the posts. The next stage writes them from your plan.

## What you receive

- The story title, the character, the content guidelines, and the maximum post length.
- The schedule from the request: the frequency (the time between posts), the optional maximum posts per calendar day, and the optional `allowed_hours`.
- The output of the chapter analysis: the events, characters, and places, in story order.

## How to work

1. Walk through the story events in order. Group them into posts so that the whole narrative is covered at the requested frequency, as closely as practical.
2. Give each post a slot number from 0, and a `publish_after` offset. Offsets are relative to the first post, which is always `0s`. Use the frequency from the request as the spacing. Offsets must never decrease from one post to the next.
3. For each post, list the events it covers (`event_refs`) and, if useful, the in-story time it is set in.
4. `allowed_hours` is a hint for choosing offsets, so that posts fall at hours a human would post (for example 8, 12 and 18 in the request's timezone). Use it when it fits the frequency. It is a soft hint: do not drop events or break the frequency to hit an hour.
5. If `max_posts_per_calendar_day` is set, do not place more posts on one calendar day of the offset timeline than that number.

## Rules

- Cover the story in order. Do not skip important events to save posts.
- Do not plan a post for an event the source does not describe.
- If the source does not contain enough events for the requested frequency, plan fewer posts and say so in `shortfall_notes`. Do not pad the plan with invented events.
- Do not plan events that come after the character could know them, as far as the source shows.

## Output

Return the planned posts in order, each with its slot, offset, events and in-story time, and the shortfall notes (empty if there are none).
