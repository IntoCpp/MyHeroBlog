"""Reactions between characters after stage 4 (requirements MC-14 to MC-19, design §16.3).

process() has no AI call: these tests give it a plan, as stage 4 would return it, and check what
it keeps, what it adds and when each reaction comes.
"""

from datetime import timedelta

from microblogger.generator.chronicle_builder import Draft
from microblogger.generator.interactions import (
    MAX_DELAY,
    MIN_DELAY,
    InteractionContext,
    process,
)
from microblogger.generator.stages import Interaction, InteractionPlan

H = timedelta(hours=1)
BOTH_KNOW = {"della": {"jim": "husband"}, "jim": {"della": "wife"}}
BOTH_FOLLOW = {"della": ["jim"], "jim": ["della"]}


def _post(ref, character, offset, text="Text"):
    return Draft(ref=ref, character=character, kind="post", offset=offset, text=text)


def _ctx(posts, knowledge=None, following=None, unfollowed=None, focus=None):
    return InteractionContext(
        posts=posts,
        context=[],
        listed={"della", "jim"},
        knowledge=BOTH_KNOW if knowledge is None else knowledge,
        following=BOTH_FOLLOW if following is None else following,
        unfollowed=unfollowed or {},
        name_of=str.capitalize,
        focus=focus,
    )


def _plan(*items):
    return InteractionPlan(interactions=[Interaction(**item) for item in items])


def test_a_character_reacts_only_to_someone_they_know():
    """Checks MC-14: a reaction to a character the reacting one does not know is dropped.

    Setup: jim does not know della; the plan has jim like della's post.
    Expected: no reaction by jim, and a note that says why (della, who knows jim, still gets her
    automatic follow).
    If it fails: the knows() check in _apply() was removed; a stranger would react to the story.
    """
    ctx = _ctx([_post("p-1", "della", 0 * H)], knowledge={"della": {"jim": "husband"}},
               following={})
    result = process(_plan({"id": "i-1", "kind": "like", "character": "jim", "target": "p-1"}),
                     ctx)
    assert [d for d in result.drafts if d.character == "jim"] == []
    assert any("does not know della" in note for note in ctx.notes)


def test_a_thread_has_at_most_three_replies():
    """Checks MC-17 a: a fourth reply in one thread is dropped.

    Expected: replies i-1 to i-3 are kept, i-4 is dropped.
    If it fails: MAX_THREAD_REPLIES or _State.depth() changed; threads could run on forever.
    """
    ctx = _ctx([_post("p-1", "della", 0 * H)])
    plan = _plan(
        {"id": "i-1", "kind": "reply", "character": "jim", "target": "p-1", "text": "a"},
        {"id": "i-2", "kind": "reply", "character": "della", "target": "i-1", "text": "b"},
        {"id": "i-3", "kind": "reply", "character": "jim", "target": "i-2", "text": "c"},
        {"id": "i-4", "kind": "reply", "character": "della", "target": "i-3", "text": "d"},
    )
    kept = [d.ref for d in process(plan, ctx).drafts if d.kind == "reply"]
    assert kept == ["i-1", "i-2", "i-3"]


def test_a_mentioned_character_likes_the_post():
    """Checks MC-16: a blogger character mentioned in a post likes it, once.

    Setup: della mentions jim; the plan already has jim like the post.
    Expected: exactly one like by jim of p-1.
    If it fails: _add_mention_likes() adds a second like (the service would refuse it) or none.
    """
    ctx = _ctx([_post("p-1", "della", 0 * H, "For @{jim}")])
    plan = _plan({"id": "i-1", "kind": "like", "character": "jim", "target": "p-1"})
    likes = [d for d in process(plan, ctx).drafts if d.kind == "like"]
    assert [(d.character, d.target) for d in likes] == [("jim", "p-1")]

    ctx = _ctx([_post("p-1", "della", 0 * H, "For @{jim}")])
    likes = [d for d in process(None, ctx).drafts if d.kind == "like"]
    assert [(d.character, d.target) for d in likes] == [("jim", "p-1")]


def test_a_character_who_knows_another_follows_them():
    """Checks MC-18: a missing follow between characters who know each other is added, but not
    after an unfollow made on purpose.

    Setup: nobody follows anyone; della unfollowed jim in an earlier part.
    Expected: jim follows della; della does not follow jim again.
    If it fails: _add_missing_follows() ignores the unfollowed list or the knowledge.
    """
    ctx = _ctx([_post("p-1", "della", 0 * H), _post("p-2", "jim", 2 * H)], following={},
               unfollowed={"della": ["jim"]})
    result = process(None, ctx)
    follows = [(d.character, d.target_character) for d in result.drafts if d.kind == "follow"]
    assert follows == [("jim", "della")]
    assert result.following == {"jim": ["della"]}


def test_unfollow_then_follow_again_is_a_reconciliation():
    """Checks MC-17 d: an unfollow ends a follow; a later follow in the plan starts it again.

    Expected: after the unfollow, della is in jim's unfollowed list; after the follow, she is
    back in his following list and no longer in unfollowed.
    If it fails: _apply_follow() does not keep the two lists in step.
    """
    posts = [_post("p-1", "della", 0 * H), _post("p-2", "jim", 2 * H)]
    unfollow = {"id": "i-1", "kind": "unfollow", "character": "jim", "target": "della"}
    result = process(_plan(unfollow), _ctx(posts))
    assert result.unfollowed == {"jim": ["della"]}
    assert result.following["jim"] == []

    follow = {"id": "i-2", "kind": "follow", "character": "jim", "target": "della",
              "after": "p-2"}
    result = process(_plan(unfollow, follow), _ctx(posts))
    assert result.following["jim"] == ["della"]
    assert result.unfollowed == {"jim": []}


def test_reactions_come_2_minutes_to_8_hours_after_their_target():
    """Checks MC-19: every reaction is between 2 minutes and 8 hours after the post it reacts
    to, and a few minutes after the reacting character's own next post when there is one.

    Setup: della posts at 0h; jim posts at 1h and again at 20h.
    Expected: jim's like of p-1 comes 3 to 15 minutes after his 1h post; his reply to della's
    post at 10h has no own post of jim in its window (20h is too late), so it comes inside the
    window.
    If it fails: react_offset() moved a reaction outside the window.
    """
    posts = [_post("p-1", "della", 0 * H), _post("p-2", "jim", 1 * H),
             _post("p-3", "della", 10 * H), _post("p-4", "jim", 20 * H)]
    plan = _plan(
        {"id": "i-1", "kind": "like", "character": "jim", "target": "p-1"},
        {"id": "i-2", "kind": "reply", "character": "jim", "target": "p-3", "text": "Yes"},
    )
    drafts = {d.ref: d for d in process(plan, _ctx(posts)).drafts}
    like, reply = drafts["i-1"], drafts["i-2"]
    assert 1 * H + timedelta(minutes=3) <= like.offset <= 1 * H + timedelta(minutes=15)
    assert 10 * H + MIN_DELAY <= reply.offset <= 10 * H + MAX_DELAY


def test_the_same_input_gives_the_same_reactions():
    """Checks that offsets come from the ids, not from chance: two runs give equal drafts, so
    a part made again from its caches gives the same chronicle.

    If it fails: a random source was added to interactions.py.
    """
    posts = [_post("p-1", "della", 0 * H, "For @{jim}"), _post("p-2", "jim", 5 * H)]
    plan = _plan({"id": "i-1", "kind": "reply", "character": "jim", "target": "p-1",
                  "text": "Thanks"})
    assert process(plan, _ctx(posts)).drafts == process(plan, _ctx(posts)).drafts


def test_regeneration_keeps_only_reactions_that_involve_the_character():
    """Checks MC-21: when one character is regenerated, reactions between other characters are
    not made again.

    Setup: della replies to jim, and jim likes della's post.
    Expected: with focus on jim both are kept (both involve him); with focus on another
    character neither is.
    If it fails: _State.involves_focus() changed.
    """
    posts = [_post("p-1", "della", 0 * H), _post("p-2", "jim", 1 * H)]
    plan = _plan(
        {"id": "i-1", "kind": "reply", "character": "della", "target": "p-2", "text": "Hi"},
        {"id": "i-2", "kind": "like", "character": "jim", "target": "p-1"},
    )
    kept = {d.ref for d in process(plan, _ctx(posts, focus="jim")).drafts}
    assert {"i-1", "i-2"} <= kept
    kept = {d.ref for d in process(plan, _ctx(posts, focus="joe")).drafts}
    assert kept == set()


def test_a_follow_comes_before_the_first_reaction_to_that_character():
    """Checks that a character follows another before liking their posts, not after.

    Setup: jim knows della but does not follow her; his only own post comes late, so the
    automatic follow would come after his like of her first post.
    Expected: the follow comes one minute before the like.
    If it fails: _follow_before_reactions() (generator/interactions.py) was removed; the
    timeline would show a like from someone who does not follow yet.
    """
    posts = [_post("p-1", "della", 0 * H), _post("p-2", "jim", 7 * H)]
    plan = _plan({"id": "i-1", "kind": "like", "character": "jim", "target": "p-1"})
    drafts = process(plan, _ctx(posts, following={"della": ["jim"]})).drafts
    like = next(d for d in drafts if d.kind == "like")
    follow = next(d for d in drafts if d.kind == "follow")
    assert follow.offset == like.offset - timedelta(minutes=1)
