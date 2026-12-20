"""Live test between the two Bluesky test accounts (requirements MC-34, design §16.7).

Excluded from a normal run (pyproject.toml: addopts = "-m 'not live'"). Run it only when the
publishing or Blogger code changed, so the service does not flag the accounts:

    uv run pytest -m live

Account A (BLUESKY_HANDLE_FOR_TES_A) posts with a mention of B. Account B (TES_B) follows A,
likes the post, replies to it, quotes it, reposts it, and unfollows A. Every record the test
created is deleted at the end, whatever happened; nothing else on the accounts is touched. The
credentials come from .env at the repository root, or from the environment. Never point this
test at another account.
"""

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from dotenv import dotenv_values

from microblogger.publishing.base import PostRef, PublishResult, ReplyTo
from microblogger.publishing.bluesky import BlueskyPublisher

pytestmark = pytest.mark.live

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVICE_URL = "https://bsky.social"
ACCOUNTS = ("TES_A", "TES_B")


def _credentials(account: str) -> tuple[str, str]:
    """Handle and app password of a test account: .env first (the test suite sets fake values
    in the environment), then the environment."""
    from_file = dotenv_values(REPO_ROOT / ".env")
    names = (f"BLUESKY_HANDLE_FOR_{account}", f"BLUESKY_APP_PASSWORD_FOR_{account}")
    values = [from_file.get(name) or os.environ.get(name, "") for name in names]
    if not all(values) or values[0].endswith(".test"):
        pytest.skip(f"credentials of {account} are not set ({names[0]}, {names[1]})")
    return values[0], values[1]


@pytest.fixture
def accounts():
    (a_handle, a_password), (b_handle, b_password) = (_credentials(n) for n in ACCOUNTS)
    a = BlueskyPublisher(a_handle, a_password, SERVICE_URL)
    b = BlueskyPublisher(b_handle, b_password, SERVICE_URL)
    return a, a_handle, b, b_handle


def _ok(result: PublishResult, what: str) -> PublishResult:
    assert result.ok, f"{what}: {result.error_code}: {result.error_message}"
    return result


def test_two_accounts_interact_and_clean_up(accounts):
    """Checks MC-28 on the real service: a post with a mention, then a follow, like, reply,
    quote, repost and unfollow from the other account; then the cleanup.

    Expected: every action succeeds; B's like list holds A's post; after the cleanup none of the
    created records is left.
    If it fails: read the message: it names the action and the service error. A rate-limit
    error means the accounts were used too much today; wait a day.
    """
    a, a_handle, b, b_handle = accounts
    a_did = _ok(b.resolve_handle(a_handle), "resolve A").value
    already_following = any(
        record.subject == a_did for record in _ok_list(b.list_records("follow"))
    )
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    created: list[tuple[BlueskyPublisher, str]] = []  # (account, record uri), in order
    try:
        post = _ok(
            a.publish(f"Live test {stamp}: hello @{b_handle}", mentions=[b_handle]), "A post"
        )
        created.append((a, post.post_id))
        ref = PostRef(uri=post.post_id, cid=post.cid)

        if not already_following:
            follow = _ok(b.follow(a_handle), "B follow")
            created.append((b, follow.post_id))
        like = _ok(b.like(ref), "B like")
        created.append((b, like.post_id))
        reply = _ok(b.publish(f"Live test {stamp}: reply", reply_to=ReplyTo(root=ref, parent=ref)),
                    "B reply")
        created.append((b, reply.post_id))
        quote = _ok(b.publish(f"Live test {stamp}: quote", quote=ref), "B quote")
        created.append((b, quote.post_id))
        repost = _ok(b.repost(ref), "B repost")
        created.append((b, repost.post_id))

        likes = _ok_list(b.list_records("like"))
        assert any(record.subject == post.post_id for record in likes)
        if not already_following:
            _ok(b.unfollow(a_handle), "B unfollow")
            created = [(acc, uri) for acc, uri in created if uri != follow.post_id]
    finally:
        problems = []
        for account, uri in reversed(created):
            result = account.delete_record(uri)
            if not result.ok:
                problems.append(f"{uri}: {result.error_code}: {result.error_message}")
        assert not problems, "cleanup failed; delete these records by hand:\n" + "\n".join(
            problems
        )


def _ok_list(result):
    assert result.ok, f"list: {result.error_code}: {result.error_message}"
    return result.records
