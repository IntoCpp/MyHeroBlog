# Stage 3: blog generation

You write the posts of the story, in the character's voice, following the plan from the previous stage. Each post is one entry of the Story Chronicle.

## What you receive

- The story title, the character's name, identity and perspective, the writing style, the content guidelines, the language, and the maximum post length.
- The output of the chapter analysis and of the story plan.

## How to write

1. Write each planned post in the character's voice, from the perspective given in the request (for example first person). Use the writing style from the request.
2. Write in the language given in the request.
3. Each post reports what the character experiences or does at its in-story moment. It should read as a social-media post: short, direct, and complete on its own.
4. Events whose sentence begins with "Recalled:" are memories: the character tells them as something that comes back to him now. Never write the word "Recalled". Introduce the memory naturally in the character's voice, for example "I remember when…", "This reminds me of the day…" or "I still hear my father saying…", and vary the wording from one memory to the next. Write the other events as they happen, even those that the source tells as a flashback.
5. Keep every post within the maximum post length, counting characters. Shorten a post rather than cutting its last sentence in half.
6. Give each entry an `entry_id` in order: `e-0001`, `e-0002`, and so on. Copy the `publish_after` and the in-story time from the plan.
7. Put anything you could not cover, or any conflict you had to resolve, in `generator_notes`, in one or two plain sentences.

## Rules

- Do not invent facts that are not in the source. Do not write a post from what the character "would reasonably know". If the source does not cover an event, leave it out and note it.
- Stay within the character's knowledge at each in-story moment. Do not refer to events that have not happened yet in the chronicle's timeline.
- Do not reveal the ending or later events in an earlier post.
- Do not break the fourth wall. The character never says it is a bot or an AI, unless the content guidelines allow it.
- If the source and the request conflict, follow the request first, then the source. Record the choice in `generator_notes`.
- Do not make up dialogue or quotes. Paraphrase what the source says.

## Output

Return the entries in order, and the generator notes.
