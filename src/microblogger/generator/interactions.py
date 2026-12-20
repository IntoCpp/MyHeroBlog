"""Reactions between characters, after stage 4 (requirements MC-14 to MC-19, design §16.3).

No AI here. The model proposes reactions; this module keeps those that follow the rules, adds
the likes of mentioned characters and the missing follows, and sets every offset:

- A reaction comes 2 minutes to 8 hours after the post it reacts to. When the reacting character
  has an own post in that window, it comes a few minutes after that post; otherwise at a time
  inside the window. The "few minutes" and the "time inside" come from a hash of the ids, so the
  same input always gives the same chronicle.
- A follow or unfollow comes a few minutes after the post named in "after", or after the
  character's first own post of the part. A follow never comes after the follower's first
  reaction to the followed character in the part: it is moved to one minute before it.

Offsets here are relative to the start of the part, like the stage-3 offsets.
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import timedelta

from microblogger.common.mentions import mentioned_ids
from microblogger.generator.chronicle_builder import Draft
from microblogger.generator.knowledge import Following, Knowledge, clean_mentions, knows
from microblogger.generator.stages import Interaction, InteractionPlan

MIN_DELAY = timedelta(minutes=2)
MAX_DELAY = timedelta(hours=8)
MAX_THREAD_REPLIES = 3  # replies after the first post of a thread (MC-17 a)
TEXT_KINDS = ("post", "reply", "quote")


def _hash(key: str) -> int:
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16)


def few_minutes(key: str) -> timedelta:
    """3 to 15 minutes, the same for the same key."""
    return timedelta(minutes=3 + _hash(key) % 13)


def inside_window(key: str) -> timedelta:
    """20 minutes to 4 hours, the same for the same key."""
    return timedelta(minutes=20 + _hash(key) % 221)


@dataclass
class InteractionContext:
    """What the reactions of one part may use."""

    posts: list[Draft]  # the part's new posts (refs p-1, p-2...)
    context: list[Draft]  # existing entries of the part, by real entry id (regeneration only)
    listed: set[str]  # blogger characters
    knowledge: Knowledge  # after stage 1 of the part
    following: Following  # before the part
    unfollowed: Following  # follows ended on purpose (no automatic follow again)
    name_of: Callable[[str], str]
    focus: str | None = None  # regeneration: only reactions that involve this character
    notes: list[str] = field(default_factory=list)  # why reactions were dropped (for the log)


@dataclass
class InteractionResult:
    drafts: list[Draft]
    following: Following
    unfollowed: Following


class _State:
    def __init__(self, ctx: InteractionContext) -> None:
        self.ctx = ctx
        self.by_ref: dict[str, Draft] = {d.ref: d for d in [*ctx.context, *ctx.posts]}
        self.following = {k: list(v) for k, v in ctx.following.items()}
        self.unfollowed = {k: list(v) for k, v in ctx.unfollowed.items()}
        self.kept: list[Draft] = []
        self.done: set[tuple[str, str, str]] = set()  # (character, kind, target) of likes, reposts

    def depth(self, draft: Draft) -> int:
        """Replies between this entry and the first post of its thread."""
        depth = 0
        while draft.kind == "reply" and draft.target in self.by_ref:
            depth += 1
            draft = self.by_ref[draft.target]
        return depth

    def involves_focus(
        self, character: str, target: Draft | None, target_character: str | None
    ) -> bool:
        focus = self.ctx.focus
        if focus is None:
            return True
        return focus in (character, target_character, target.character if target else None)

    def is_following(self, follower: str, followed: str) -> bool:
        return followed in self.following.get(follower, [])

    def own_posts(self, character: str) -> list[Draft]:
        return sorted(
            (d for d in self.by_ref.values() if d.character == character and d.kind == "post"),
            key=lambda d: d.offset,
        )

    def first_entry(self) -> Draft | None:
        drafts = [d for d in self.by_ref.values() if d.kind == "post"]
        return min(drafts, key=lambda d: d.offset) if drafts else None

    def drop(self, item: Interaction, reason: str) -> None:
        self.ctx.notes.append(
            f"reaction {item.id} ({item.character} {item.kind}) dropped: {reason}"
        )


def react_offset(state: _State, character: str, target: Draft, key: str) -> timedelta:
    """MC-19: a few minutes after the character's next own post in the window, else inside it."""
    earliest = target.offset + MIN_DELAY
    latest = target.offset + MAX_DELAY
    for own in state.own_posts(character):
        if own.ref == target.ref or own.offset < target.offset:
            continue
        candidate = max(own.offset + few_minutes(key), earliest)
        if candidate <= latest:
            return candidate
        break
    return min(target.offset + inside_window(key), latest)


def _anchor_offset(state: _State, character: str, after: str, key: str) -> timedelta:
    anchor = state.by_ref.get(after) if after else None
    if anchor is None:
        own = state.own_posts(character)
        anchor = own[0] if own else state.first_entry()
    base = anchor.offset if anchor is not None else timedelta(0)
    return base + few_minutes(key)


def process(plan: InteractionPlan | None, ctx: InteractionContext) -> InteractionResult:
    """The checked reactions of a part, with the added likes and follows, and their offsets."""
    state = _State(ctx)
    for item in plan.interactions if plan else []:
        _apply(state, item)
    _add_mention_likes(state)
    _add_missing_follows(state)
    _follow_before_reactions(state)
    return InteractionResult(drafts=state.kept, following=state.following,
                             unfollowed=state.unfollowed)


def _apply(state: _State, item: Interaction) -> None:
    ctx = state.ctx
    actor = item.character
    if actor not in ctx.listed:
        state.drop(item, f"'{actor}' is not a blogger character")
        return
    ref = item.id
    if ref in state.by_ref:
        state.drop(item, f"the id {ref} is used twice")
        return
    if item.kind in ("follow", "unfollow"):
        _apply_follow(state, item)
        return

    target = state.by_ref.get(item.target)
    if target is None or target.kind not in TEXT_KINDS:
        state.drop(item, f"the target '{item.target}' is not a post of this part")
        return
    if target.character == actor:
        state.drop(item, "a character does not react to their own post")
        return
    if not knows(ctx.knowledge, actor, target.character):
        state.drop(item, f"{actor} does not know {target.character} yet")
        return
    if not state.involves_focus(actor, target, None):
        state.drop(item, f"it does not involve {ctx.focus}")
        return
    if item.kind in ("like", "repost"):
        key = (actor, item.kind, target.ref)
        if key in state.done:
            state.drop(item, f"{actor} already did a {item.kind} of {target.ref}")
            return
        state.done.add(key)
        text = None
    else:
        text = clean_mentions(item.text.strip(), actor, ctx.knowledge, True, ctx.name_of)
        if not text:
            state.drop(item, f"a {item.kind} needs a text")
            return
        if item.kind == "reply" and state.depth(target) + 1 > MAX_THREAD_REPLIES:
            state.drop(item, f"a thread has at most {MAX_THREAD_REPLIES} replies")
            return
    draft = Draft(
        ref=ref,
        character=actor,
        kind=item.kind,
        offset=react_offset(state, actor, target, f"{ref}:{target.ref}"),
        text=text,
        target=target.ref,
        notes=item.reason or None,
    )
    state.kept.append(draft)
    state.by_ref[ref] = draft


def _apply_follow(state: _State, item: Interaction) -> None:
    ctx = state.ctx
    actor, other = item.character, item.target
    if other not in ctx.listed or other == actor:
        state.drop(item, f"'{other}' is not another blogger character")
        return
    if not state.involves_focus(actor, None, other):
        state.drop(item, f"it does not involve {ctx.focus}")
        return
    if item.kind == "follow":
        if not knows(ctx.knowledge, actor, other):
            state.drop(item, f"{actor} does not know {other} yet")
            return
        if state.is_following(actor, other):
            state.drop(item, f"{actor} already follows {other}")
            return
        state.following.setdefault(actor, []).append(other)
        if other in state.unfollowed.get(actor, []):
            state.unfollowed[actor].remove(other)  # reconciliation (MC-17 d)
    else:
        if not state.is_following(actor, other):
            state.drop(item, f"{actor} does not follow {other}")
            return
        state.following[actor].remove(other)
        state.unfollowed.setdefault(actor, []).append(other)
    draft = Draft(
        ref=item.id,
        character=actor,
        kind=item.kind,
        offset=_anchor_offset(state, actor, item.after, f"{item.id}:{other}"),
        target_character=other,
        notes=item.reason or None,
    )
    state.kept.append(draft)
    state.by_ref[item.id] = draft


def _add_mention_likes(state: _State) -> None:
    """A mentioned character likes the post that mentions them (MC-16)."""
    ctx = state.ctx
    texts = [d for d in [*ctx.posts, *state.kept] if d.kind in TEXT_KINDS]
    number = 0
    for draft in texts:
        for mentioned in mentioned_ids(draft.text):
            if mentioned not in ctx.listed or mentioned == draft.character:
                continue
            if not knows(ctx.knowledge, mentioned, draft.character):
                continue
            if not state.involves_focus(mentioned, draft, None):
                continue
            key = (mentioned, "like", draft.ref)
            if key in state.done:
                continue
            state.done.add(key)
            number += 1
            ref = f"a-like-{number}"
            like = Draft(
                ref=ref,
                character=mentioned,
                kind="like",
                offset=react_offset(state, mentioned, draft, f"{ref}:{draft.ref}"),
                target=draft.ref,
                notes="liked: the post mentions this character",
            )
            state.kept.append(like)
            state.by_ref[ref] = like


def _add_missing_follows(state: _State) -> None:
    """A character who knows another blogger character follows them (MC-18)."""
    ctx = state.ctx
    number = 0
    for actor in sorted(ctx.listed):
        for other in sorted(ctx.listed - {actor}):
            if not knows(ctx.knowledge, actor, other) or state.is_following(actor, other):
                continue
            if other in state.unfollowed.get(actor, []):
                continue  # ended on purpose; only the story follows again (MC-17 d)
            if not state.involves_focus(actor, None, other):
                continue
            number += 1
            ref = f"a-follow-{number}"
            state.following.setdefault(actor, []).append(other)
            follow = Draft(
                ref=ref,
                character=actor,
                kind="follow",
                offset=_anchor_offset(state, actor, "", f"{ref}:{other}"),
                target_character=other,
                notes="follows: knows this character",
            )
            state.kept.append(follow)
            state.by_ref[ref] = follow


def _follow_before_reactions(state: _State) -> None:
    """A character follows another before liking or answering their posts, not after.

    Not applied to a follow that comes back after an unfollow in the same part (MC-17 d).
    """
    for index, follow in enumerate(state.kept):
        if follow.kind != "follow":
            continue
        pair = (follow.character, follow.target_character)
        if any(d.kind == "unfollow" and (d.character, d.target_character) == pair
               for d in state.kept):
            continue
        reactions = [
            d.offset
            for d in state.kept
            if d.character == follow.character
            and d.kind in ("like", "reply", "quote", "repost")
            and d.target in state.by_ref
            and state.by_ref[d.target].character == follow.target_character
        ]
        if reactions and min(reactions) <= follow.offset:
            moved = replace(follow, offset=max(min(reactions) - timedelta(minutes=1),
                                               timedelta(0)))
            state.kept[index] = moved
            state.by_ref[follow.ref] = moved


def shifted(drafts: list[Draft], delta: timedelta) -> list[Draft]:
    return [replace(draft, offset=draft.offset + delta) for draft in drafts]
