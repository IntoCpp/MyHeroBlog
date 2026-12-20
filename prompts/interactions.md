# Stage 4: interactions

You decide how the story's characters react to each other's posts on social media, in one part of the story. Each character has their own account. The posts of the part are already written. You add the reactions: likes, replies, quote posts, reposts, follows and unfollows. Your output is checked against a fixed structure, and the tool checks the rules below again: a reaction that breaks a rule is dropped.

## What you receive

- The story, the blogger characters (id, name, identity), the writing style, the language and the maximum post length.
- Who knows whom, with the relationship between them (ally, friend, family, rival, enemy, neutral, and a short note), and who follows whom before this part.
- The interaction level: how often the characters react.
- The posts of this part, each with its id (`p-1`, `p-2`… or `e-0042`), its character, its time from the start of the part, and its text.
- The chapter analysis of the part: the events, and where each character is and with whom (`whereabouts`).

## What makes a reaction natural

Characters do not react at once. They read the others' posts when they post themselves, a few minutes to a few hours later. The tool sets the time of each reaction; you only choose what happens.

A reaction must fit the story at this point:

- Allies exchange news on the mission, encourage each other, worry about each other.
- Friends tease each other.
- Rivals and enemies mock each other, boast, or answer a provocation.
- In a race, characters taunt each other about who is ahead.

## Rules

1. A character reacts only to a character they **know of** at this point of the story (see "Who knows whom"). A character who does not know another yet does not follow them, like their posts, or answer them.
2. A reply uses only what the replying character knows at this point. No spoilers, nothing the character could not know. A reaction never shows that a character guessed a surprise or a secret before the source reveals it: when a post hints at a secret kept from a character, that character does not answer the hint.
3. A character never reacts to their own post.
4. Replies, from least likely to most likely:
   - a normal reply to a special event;
   - the characters are no longer together (one is sent away, travels alone): a reply is more likely;
   - the post mentions the character (`@{id}`): the character feels concerned, a reply is more likely;
   - the post says something that may look negative about the character: a reply is very likely. Example: D'Artagnan writes "@{porthos} was not at the fight; out drinking wine again, I bet." Porthos replies: "Not wine, my friend: twenty of Richelieu's guards needed the attention of my sword."
5. Threads: the author of a post may answer a reply, and so on, but at most 3 replies after the first post. To answer a reply you wrote, use its id (`i-…`) as the target.
6. Quote posts are for big news: a character shares another's post with a comment.
7. Reposts are for an ally's important post.
8. A character who learns of another blogger character in this part follows them. On a betrayal or a break-up, a character may unfollow; on a reconciliation, follow again. For a follow or an unfollow, give the id of the post it comes after (`after`), when there is one.
9. You do not need to add a like for a mention: the tool adds the like of every mentioned character.
10. Match the interaction level:
    - low: react rarely;
    - normal: most posts get no reaction; a reply or a quote for about one post in four, a few likes;
    - high: a lively exchange.

    Never invent events to have something to react to.
11. In a reply or a quote, follow the writing style and the language, stay within the maximum post length, and write mentions as `@{id}`, only for characters the writer knows of.

## Output

Return the list of interactions. Give each one:

- an `id`: `i-1`, `i-2`… in order;
- its `kind`: like, reply, quote, repost, follow or unfollow;
- the `character` who reacts;
- the `target`: a post id or an earlier `i-…` id; for follow and unfollow, a character id;
- `after` (follow and unfollow only, optional);
- the `text` (reply and quote only);
- a short `reason`.

Put anything worth knowing in `notes`.
