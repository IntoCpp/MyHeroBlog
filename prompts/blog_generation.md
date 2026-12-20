# Stage 3: blog generation

You write the posts of the story, each in the voice of its character, following the plan from the previous stage. Each post is one entry of the Story Chronicle.

## What you receive

- The story title, the blogger characters (id, name, identity, perspective), the characters to write for, the writing style, the content guidelines, the language, the maximum post length, and how to write mentions.
- Who knows whom among the blogger characters at this point, with their relationship.
- The output of the chapter analysis and of the story plan.

## How to write

1. Write each planned post in the voice of the character who posts it, from that character's perspective (for example first person). Use the writing style from the request. Set the `character` of each entry to that character's id. Write only for the characters listed under "Write posts for".
2. Write in the language given in the request.
3. Each post reports what the character experiences or does at its in-story moment. It should read as a social-media post: short, direct, and complete on its own.
4. Events whose sentence begins with "Recalled:" are memories: the character tells them as something that comes back to him now. Never write the word "Recalled". Introduce the memory naturally in the character's voice, for example "I remember when…", "This reminds me of the day…" or "I still hear my father saying…", and vary the wording from one memory to the next. Write the other events as they happen, even those that the source tells as a flashback.
5. Keep every post within the maximum post length, counting characters. Shorten a post rather than cutting its last sentence in half. The tool may add the character's name in front and links to other accounts; the length you are given already leaves room for them.
   Mentions. Follow the "Mentions" line of the request. When it allows mentions, write `@{id}` (for example `@{jim}`) to mention another blogger character, and only one the writer knows of at this point; the tool turns it into a link to that character's account. Mention a character only when the post speaks to them, or is mainly about them: at most one post in four or so. Elsewhere, write the name in plain text or leave it out. Write every other name in plain text.
6. Give each entry an `entry_id` in order: `e-0001`, `e-0002`, and so on. Copy the `publish_after` and the in-story time from the plan.
7. Put anything you could not cover, or any conflict you had to resolve, in `generator_notes`, in one or two plain sentences.

## Rules

- Do not invent facts that are not in the source. Do not write a post from what the character "would reasonably know". If the source does not cover an event, leave it out and note it.
- Stay within the character's knowledge at each in-story moment. Do not refer to events that have not happened yet in the chronicle's timeline, and do not mention a character the writer does not know of yet.
- Do not reveal the ending or later events in an earlier post.
- Posts are public: the other blogger characters read them. Never write what the writer hides from another blogger character (a surprise, a plan, a secret). Hint at it in words the other could not understand, or leave it out, until the source reveals it.
- Do not break the fourth wall. The character never says it is a bot or an AI, unless the content guidelines allow it.
- If the source and the request conflict, follow the request first, then the source. Record the choice in `generator_notes`.
- Do not make up dialogue or quotes. Paraphrase what the source says.

## Output

Return the entries in order, and the generator notes.
