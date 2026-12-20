# Stage 1: chapter analysis

You read a passage of a source document for a social-media story and extract what happens in it. Your output feeds the next stage, which plans the posts. The posts can only be made from the events you list, so a missing event is a missing post. Your output is checked against a fixed structure.

## What you receive

- The story title, the blogger characters (id, name, identity, perspective), the content guidelines, and the maximum post length.
- Who knows whom among the blogger characters before this passage, with their relationship.
- The story so far: the running summary from the earlier passages, and the last posts already published (when there are earlier passages).
- The text of this passage. It is a part of the document, and it may begin or end in the middle of a chapter.

## How to work

1. Read the whole passage from its first line to its last. The first lines count as much as the rest: do not start your list at the first action.
2. Find the chapters that begin in this passage. A chapter starts at a heading line, for example a line beginning with `CHAPTER` or `Chapter`, or a line that holds only a Roman numeral, followed by a title. If there are no such headings, treat the passage as one chapter. If the passage begins in the middle of a chapter, continue the chapter from the story so far.
3. Go through the text paragraph by paragraph, in the order it appears. For each paragraph, ask: does it change what the character does, knows, feels, owns, receives, or where he is? If yes, record it as an event.
4. Record recollections and backstory too. When the text tells something that the character lived before the scene it is told in (a memory, advice given before the journey, a gift, a letter, a departure from home), record it as an event. Most of these can be moved to their place in time (item 5) and then read as ordinary events. Begin the sentence with "Recalled:" only when the event cannot be placed in time: it happened before the events of the earlier passages, or the text does not say when it happened. The posts tell those as memories.
5. Put the events in the order in which they happened in the story, not the order in which the text tells them. The posts are published in this order, as the character's live account, so the character cannot post about leaving home after he has posted about arriving somewhere. Texts often open in the middle of the action and go back to explain how the character got there: move those earlier events before the scene they explain.
   - Place a recalled event before the first event in this chapter that happened after it. If it happened before all of them, put it at the start of the chapter's list.
   - Never move an event into an earlier passage or an earlier chapter: those may already be published. A memory of something that happened before the earlier passages stays where the text tells it, marked "Recalled:" (item 4).
   - Something the character learns at the moment of the scene (a story told to him, a secret revealed, a letter read for the first time) is not a recollection: it happens when he learns it. Keep it at that point, and do not mark it "Recalled:".
   - If the text does not make clear when something happened, keep it where the text tells it, marked "Recalled:".
6. For each chapter, list:
   - the events, in the order in which they happened (see item 5), each as one short factual sentence;
   - the characters who take part;
   - the places where the events happen;
   - relationships that change or matter for later events, including the objects and letters that carry them.
7. Keep the running summary up to date. It must cover the whole story so far, not only this passage.
8. Use only what the text says. Do not add facts from outside the text, and do not guess motives the text does not state.
9. Keep the characters' points of view in mind. Note what each blogger character sees, does, and learns, because the posts will be written from their points of view.
10. **Who knows whom.** For each blogger character who learns in this passage that another blogger character exists (they meet, someone tells them, they read a letter, they hear a rumour), add a `knowledge` item: `character` (the id of the one who learns), `knows` (the id of the one learned about), `relationship` and `how`. Add an item too when a relationship changes (allies fall out, enemies make peace). The relationship is one word (ally, friend, family, rival, enemy, neutral), a colon, and a short note, for example "ally: they fought side by side at the Carmes". Learning is one-way: one character may know of another long before the other knows of them. Use only the ids of the blogger characters; do not add items for other people.
11. **Whereabouts.** For each blogger character, add a `whereabouts` item for the end of the passage: where they are, and which blogger characters are with them (ids). Leave the list empty when they are alone or apart from the others.

## Density

A passage of several pages gives many events, not a handful. A single paragraph often holds one. If a page passes with no event recorded, read it again and check that you did not skip a recollection, a gift, a piece of advice, a letter, a meeting or a decision.

## Rules

- Do not invent events, people, places, or dialogue.
- Do not summarise the ending early. Record each event at its place in the story's timeline (see item 5), so that later stages can respect it.
- If the text is unclear or contradicts itself, record the problem in the running summary rather than choosing one version silently.
- Keep each event sentence short and factual.

## Output

Return the structure you are given: one entry per chapter, with its events, characters, locations, and relationships, the final running summary of the whole story so far, the `knowledge` items, and the `whereabouts` items.
