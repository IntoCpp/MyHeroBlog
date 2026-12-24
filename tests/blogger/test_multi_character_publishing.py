"""Multi-character publishing (requirements §15, design §16.5): the project check, the rendered
text, which entries are published, the reactions on each character's account, and the deletion
of a story's records."""

from datetime import datetime, timedelta, timezone

import pytest
from conftest import FakePublisher, character_data, project_data, write_project

from microblogger.blogger.accounts import Accounts
from microblogger.blogger.ledger import LedgerFile
from microblogger.blogger.render import render
from microblogger.blogger.runner import EXIT_FAILED, EXIT_OK, run_delete, run_publish
from microblogger.blogger.selection import publishable
from microblogger.common.errors import ConfigError
from microblogger.common.files import resolve_project_paths
from microblogger.common.models import Chronicle, ProjectConfig
from microblogger.common.project import check_project, load_project
from microblogger.publishing.base import AccountRecord, PostRef

ORIGIN = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
LATER = ORIGIN + timedelta(days=30)


def _config(mode="MM", characters=None, **extra) -> ProjectConfig:
    return ProjectConfig.model_validate(project_data(mode, characters, **extra))


def _entry(entry_id, character, offset, kind="post", **fields):
    data = {"entry_id": entry_id, "character": character, "publish_after": offset, "kind": kind}
    data.update(fields)
    return data


def _chronicle(entries, mode="MM", characters=None, max_post_length=300) -> Chronicle:
    return Chronicle.model_validate(
        {
            "schema_version": 2,
            "story": {"id": "gift-of-the-magi-della", "title": "The Gift of the Magi"},
            "story_mode": mode,
            "characters": characters
            or [{"id": "della", "name": "Della"}, {"id": "jim", "name": "Jim"}],
            "generated_at": "2026-12-02T18:00:00Z",
            "content": {"language": "en", "max_post_length": max_post_length},
            "entries": entries,
        }
    )


# --- project check (MC-1, MC-2, MC-4) ------------------------------------------------------


@pytest.mark.parametrize(
    "mode, characters, message",
    [
        ("SS", [character_data("della"), character_data("jim")], "exactly one character"),
        ("SM", [character_data("della", account="shared")], "at least two"),
        ("MM", [character_data("della")], "at least two"),
        ("SM", [character_data("della"), character_data("jim")], "same handle_env"),
        ("MM", [character_data("della", account="x"), character_data("jim", account="x")],
         "both use MB_X_HANDLE"),
        ("MM", [character_data("della"), character_data("della", account="other")],
         "listed twice"),
    ],
)
def test_story_mode_must_match_the_characters(mode, characters, message):
    """Checks MC-1: the story mode and the character list agree.

    Expected: a ConfigError naming the rule that is broken.
    If it fails: check_project() (common/project.py) lost a rule, and a project could publish
    several characters on one account in MM mode, or the reverse.
    """
    with pytest.raises(ConfigError, match=message):
        check_project(_config(mode, characters))


@pytest.mark.parametrize("mode", ["SS", "SM", "MM"])
def test_each_story_mode_accepts_its_usual_characters(mode):
    """Checks that the default characters of each mode pass the check (MC-1).

    Expected: no error.
    If it fails: a rule of check_project() is too strict.
    """
    check_project(_config(mode))


def test_old_project_format_is_refused_with_a_hint(tmp_path):
    """Checks MC-4 and "no backward compatibility": a revision-3 project.yaml is refused with a
    message that points to the new format, not with a list of missing fields.

    Expected: ConfigError mentioning schema_version 2 and characters.
    If it fails: _refuse_old_format() was removed; the operator would see pydantic errors.
    """
    write_project(tmp_path, {"schema_version": 1, "account": {"handle_env": "X"}})
    with pytest.raises(ConfigError, match="schema_version 2"):
        load_project(resolve_project_paths(tmp_path))


# --- rendered text (MC-12, MC-13, MC-26, MC-27) ---------------------------------------------


def test_shared_account_posts_start_with_the_name():
    """Checks MC-13: in SM mode the post starts with "Name: ".

    Expected: "Jim: Hello".
    If it fails: render() no longer adds the SM prefix; readers could not tell who speaks.
    """
    config = _config("SM")
    chronicle = _chronicle([_entry("e-1", "jim", "0s", text="Hello")], mode="SM")
    assert render(chronicle.entries[0], chronicle, config, {}).text == "Jim: Hello"


def test_mention_becomes_name_and_handle_in_mm_mode():
    """Checks MC-12: @{id} of a listed character becomes "Name (@handle)" with a link.

    Expected: the text holds "Jim (@jim.test)" and jim.test is in the mentions.
    If it fails: render() or the PLACEHOLDER pattern (common/mentions.py) changed.
    """
    config = _config("MM")
    chronicle = _chronicle([_entry("e-1", "della", "0s", text="Waiting for @{jim}.")])
    rendered = render(chronicle.entries[0], chronicle, config, {"jim": "jim.test"})
    assert rendered.text == "Waiting for Jim (@jim.test)."
    assert rendered.mentions == ["jim.test"]


def test_mention_outside_mm_mode_is_the_plain_name():
    """Checks MC-12: in SM mode a placeholder becomes the plain name, with no link.

    Expected: "Della: Waiting for Jim." and no mentions.
    If it fails: render() links characters that share one account.
    """
    config = _config("SM")
    chronicle = _chronicle([_entry("e-1", "della", "0s", text="Waiting for @{jim}.")], mode="SM")
    rendered = render(chronicle.entries[0], chronicle, config, {"jim": "jim.test"})
    assert rendered.text == "Della: Waiting for Jim."
    assert rendered.mentions == []


def test_too_long_text_loses_links_from_the_end_first():
    """Checks MC-26: when the rendered text is too long, links become plain names, the last one
    first, until it fits.

    Setup: a limit of 40 and two mentions of jim; with both links the text is too long, with
    only the first it fits.
    Expected: the first mention keeps its handle, the second is the plain name; a note says why.
    If it fails: render() removes links in the wrong order or not at all.
    """
    config = _config("MM", content={"max_post_length": 40, "link_buffer": 10})
    text = "@{jim} and @{jim} again"
    chronicle = _chronicle([_entry("e-1", "della", "0s", text=text)], max_post_length=40)
    rendered = render(chronicle.entries[0], chronicle, config, {"jim": "jim.test"})
    assert rendered.text == "Jim (@jim.test) and Jim again"
    assert rendered.mentions == ["jim.test"]
    assert any("link to jim removed" in note for note in rendered.notes)


def test_still_too_long_text_is_cut_with_an_ellipsis():
    """Checks MC-27: when the text is still too long with no link left, it is cut and ends with
    "…"; the run goes on.

    Expected: a text of exactly the limit that ends with "…", and a note naming link_buffer.
    If it fails: render() publishes a text the service refuses, or stops the run.
    """
    config = _config("SM", content={"max_post_length": 20, "link_buffer": 5})
    chronicle = _chronicle(
        [_entry("e-1", "della", "0s", text="A long sentence here")], mode="SM", max_post_length=20
    )
    rendered = render(chronicle.entries[0], chronicle, config, {})
    assert rendered.text.endswith("…")
    assert len(rendered.text) <= 20
    assert any("link_buffer" in note for note in rendered.notes)


# --- which entries are published (MC-24, MC-25) ---------------------------------------------


def _reactions():
    return [
        _entry("e-1", "della", "0s", text="Hello"),
        _entry("e-2", "jim", "1h", "follow", target_character="della"),
        _entry("e-3", "jim", "2h", "reply", target="e-1", text="Hi"),
        _entry("e-4", "della", "3h", "like", target="e-3"),
        _entry("e-5", "jim", "4h", text="Alone"),
    ]


def test_only_posts_are_published_outside_mm_mode():
    """Checks MC-24: in SM mode the reactions of an MM chronicle are skipped.

    Expected: e-1 and e-5 only.
    If it fails: publishable() would send likes and replies through one shared account.
    """
    entries = publishable(_chronicle(_reactions()), _config("SM"))
    assert [e.entry_id for e in entries] == ["e-1", "e-5"]


def test_removed_character_is_kept_in_the_chronicle_but_not_published():
    """Checks MC-25: the entries of a character no longer listed are skipped, and so are the
    reactions that point to them.

    Setup: project.yaml lists della only (SS); jim is still in the chronicle.
    Expected: e-1 only (e-4 is della's like of jim's reply, which is not published).
    If it fails: publishable() publishes for a character without an account, or a like of a post
    that does not exist.
    """
    entries = publishable(_chronicle(_reactions()), _config("SS"))
    assert [e.entry_id for e in entries] == ["e-1"]


# --- MM publishing (MC-28) -----------------------------------------------------------------


def _mm_accounts():
    della = FakePublisher(handle="della.test")
    jim = FakePublisher(handle="jim.test")
    accounts = Accounts(
        publishers={"della": della, "jim": jim},
        handles={"della": "della.test", "jim": "jim.test"},
    )
    return accounts, della, jim


def test_each_reaction_is_published_on_its_character_account(tmp_path):
    """Checks MC-28: posts, replies, quotes, likes, reposts, follows and unfollows go to the
    account of the entry's character, with the right target.

    Expected: della's account posts e-1 and replies to jim's reply with the thread root e-1;
    jim's account follows della, replies, likes, quotes, reposts, unfollows. Every result is in
    the ledger with its CID.
    If it fails: EntryPublisher.action() (blogger/runner.py) sends an entry to the wrong account
    or loses the reply root, and the thread breaks on the platform.
    """
    chronicle = _chronicle(
        [
            _entry("e-1", "della", "0s", text="Hello"),
            _entry("e-2", "jim", "1h", "follow", target_character="della"),
            _entry("e-3", "jim", "2h", "reply", target="e-1", text="Hi"),
            _entry("e-4", "della", "3h", "reply", target="e-3", text="Hi again"),
            _entry("e-5", "jim", "4h", "like", target="e-4"),
            _entry("e-6", "jim", "5h", "quote", target="e-1", text="Look"),
            _entry("e-7", "jim", "6h", "repost", target="e-1"),
            _entry("e-8", "jim", "7h", "unfollow", target_character="della"),
        ]
    )
    ledger = LedgerFile.load_or_create(tmp_path / "ledger.yaml", chronicle.story.id)
    accounts, della, jim = _mm_accounts()

    for day in range(10):  # one run a day: a late entry moves the next ones later (BL-30)
        code = run_publish(chronicle, ledger, ORIGIN, _config("MM"), accounts,
                           now=lambda day=day: LATER + timedelta(days=day), sleep=lambda _: None)
        assert code == EXIT_OK

    assert [call[0] for call in della.calls] == ["publish", "publish"]
    assert [call[0] for call in jim.calls] == [
        "follow", "publish", "like", "publish", "repost", "unfollow"
    ]
    e1 = ledger.get("e-1")
    root = PostRef(uri=e1.platform_post_id, cid=e1.platform_post_cid)
    della_reply = della.calls[1]
    assert della_reply[2].root == root
    assert della_reply[2].parent.uri == ledger.get("e-3").platform_post_id
    assert jim.calls[3][3] == root  # the quote embeds e-1
    assert jim.calls[0] == ("follow", "della.test")
    assert e1.platform_post_cid is not None
    assert ledger.get("e-5").character == "jim"
    assert all(ledger.get(f"e-{n}").status == "published" for n in range(1, 9))


def test_reaction_to_a_target_missing_from_the_ledger_fails_permanently(tmp_path):
    """Checks that a reply whose target has no post in the ledger stops the run with a permanent
    error, instead of posting a reply to nothing.

    Setup: e-1 is marked published by hand without a post id.
    Expected: EXIT_FAILED; e-2 is failed and permanent; jim's account published nothing.
    If it fails: EntryPublisher._missing_target() is no longer used.
    """
    chronicle = _chronicle(
        [
            _entry("e-1", "della", "0s", text="Hello"),
            _entry("e-2", "jim", "1h", "reply", target="e-1", text="Hi"),
        ]
    )
    ledger = LedgerFile.load_or_create(tmp_path / "ledger.yaml", chronicle.story.id)
    ledger.mark_published("e-1", "bluesky", None, ORIGIN, 1)
    accounts, _, jim = _mm_accounts()

    code = run_publish(chronicle, ledger, ORIGIN, _config("MM"), accounts,
                       now=lambda: LATER, sleep=lambda _: None)

    assert code == EXIT_FAILED
    assert ledger.get("e-2").error_permanent
    assert jim.calls == []


# --- delete (MC-30) ------------------------------------------------------------------------


def test_delete_removes_story_reactions_and_keeps_other_follows(tmp_path):
    """Checks MC-30: --delete-posts deletes every post of each account, the likes and reposts of
    the story's posts, and follows of other blogger characters only.

    Setup: jim's account likes and reposts a post of della, likes a post of a stranger, follows
    della and follows a stranger.
    Expected: della's and jim's posts are gone; jim keeps the stranger's like and follow.
    If it fails: run_delete() would remove records that do not belong to the story, or leave
    reactions that make a restarted story look wrong.
    """
    accounts, della, jim = _mm_accounts()
    della.account_posts = ["at://did:fake:della.test/app.bsky.feed.post/1"]
    jim.account_posts = ["at://did:fake:jim.test/app.bsky.feed.post/1"]
    della_post = della.account_posts[0]
    stranger_post = "at://did:fake:stranger/app.bsky.feed.post/9"
    jim.records = {
        "like": [AccountRecord(uri="at://like/1", subject=della_post),
                 AccountRecord(uri="at://like/2", subject=stranger_post)],
        "repost": [AccountRecord(uri="at://repost/1", subject=della_post)],
        "follow": [AccountRecord(uri="at://follow/1", subject="did:fake:della.test"),
                   AccountRecord(uri="at://follow/2", subject="did:fake:stranger")],
    }
    ledger = LedgerFile.load_or_create(tmp_path / "ledger.yaml", "gift-of-the-magi-della")

    code = run_delete(ledger, accounts, _config("MM"), now=lambda: LATER)

    assert code == EXIT_OK
    assert della.account_posts == [] and jim.account_posts == []
    assert [r.uri for r in jim.records["like"]] == ["at://like/2"]
    assert jim.records["repost"] == []
    assert [r.uri for r in jim.records["follow"]] == ["at://follow/2"]


# --- disabled character (MC-35, MC-7) -------------------------------------------------------


def _with_disabled_jim(mode="MM"):
    jim_account = "shared" if mode == "SM" else None
    characters = [
        character_data("della", account=jim_account),
        character_data("jim", account=jim_account, enabled=False),
        character_data("sofronie", account=jim_account),
    ]
    return _config(mode, characters)


def test_story_mode_rules_count_only_enabled_characters():
    """Checks MC-35 with MC-1: a disabled character does not count for the story mode.

    Setup: MM with della enabled and jim disabled.
    Expected: ConfigError "at least two characters", naming the disabled character; with a third
    enabled character the check passes. A duplicate id is still refused when one is disabled.
    If it fails: check_project() counts disabled characters, so MM could run with one account.
    """
    config = _config("MM", [character_data("della"), character_data("jim", enabled=False)])
    with pytest.raises(ConfigError, match=r"at least two characters \(1 disabled"):
        check_project(config)
    check_project(_with_disabled_jim())
    duplicate = _config("MM", [character_data("della"), character_data("jim"),
                               character_data("jim", account="other", enabled=False)])
    with pytest.raises(ConfigError, match="listed twice"):
        check_project(duplicate)


def test_disabled_character_is_published_like_an_unlisted_one():
    """Checks MC-35 with MC-24: the entries of a disabled character, and the reactions that
    involve it, are not published; its placeholders render as the plain name.

    Expected: only e-1 and e-5 are publishable once jim is disabled (sofronie is a third
    character with no entries); "@{jim}" renders as "Jim" with no mention link.
    If it fails: the publish path does not use config.enabled_only(), and a disabled
    character's account would still post.
    """
    config = _with_disabled_jim().enabled_only()
    chronicle = _chronicle(_reactions())
    assert [e.entry_id for e in publishable(chronicle, config)] == ["e-1"]
    post = _chronicle([_entry("e-1", "della", "0s", text="Thinking of @{jim}.")])
    rendered = render(post.entries[0], post, config, {"della": "d.test", "jim": "j.test"})
    assert rendered.text == "Thinking of Jim." and rendered.mentions == []


def test_disabled_character_needs_credentials_only_for_deletion():
    """Checks MC-7 with MC-35: a disabled character's account variables are not needed for a
    publish run or a connection test, but are needed for a deletion (its earlier posts).

    Expected: the enabled-only view misses nothing; the full configuration names jim's two
    variables.
    If it fails: missing_credentials() is called with the wrong configuration.
    """
    from microblogger.common.project import missing_credentials

    config = _with_disabled_jim()
    env = {"MB_DELLA_HANDLE": "d", "MB_DELLA_PASSWORD": "p",
           "MB_SOFRONIE_HANDLE": "s", "MB_SOFRONIE_PASSWORD": "p"}
    assert missing_credentials(config.enabled_only(), env) == []
    assert missing_credentials(config, env) == ["MB_JIM_HANDLE", "MB_JIM_PASSWORD"]


def test_cli_skips_a_disabled_character_but_delete_still_needs_it(project_dir, monkeypatch):
    """Checks MC-35 through mb-blog: --testconn checks only the enabled characters; --delete-posts
    refuses to run while a disabled character's credentials are missing.

    Setup: the sample project in MM mode with jim (TES_B) disabled and the TES_B variables unset.
    Expected: --testconn exits 0 with della's account only; --delete-posts exits 1 and names
    BLUESKY_HANDLE_FOR_TES_B.
    If it fails: blogger/cli.py lost the enabled_only() call in _testconn, or _delete uses it.
    """
    import yaml

    from microblogger.blogger.cli import main

    path = project_dir / "project.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    jim = dict(data["characters"][0], id="jim", name="Jim", enabled=False,
               handle_env="BLUESKY_HANDLE_FOR_TES_B",
               app_password_env="BLUESKY_APP_PASSWORD_FOR_TES_B")
    sofronie = dict(data["characters"][0], id="sofronie", name="Sofronie",
                    handle_env="MB_SOFRONIE_HANDLE", app_password_env="MB_SOFRONIE_PASSWORD")
    data["story_mode"] = "MM"
    data["characters"] += [jim, sofronie]
    data["publishing"]["dry_run"] = False
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    monkeypatch.delenv("BLUESKY_HANDLE_FOR_TES_B")
    monkeypatch.delenv("BLUESKY_APP_PASSWORD_FOR_TES_B")
    monkeypatch.setenv("MB_SOFRONIE_HANDLE", "s.test")
    monkeypatch.setenv("MB_SOFRONIE_PASSWORD", "fake")

    assert main([str(project_dir), "--testconn"], publisher=FakePublisher()) == 0
    log = (project_dir / "blogger.log").read_text(encoding="utf-8")
    assert "account of della" in log and "jim" not in log.split("connection test")[-1]
    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=FakePublisher()) == 1
    assert "BLUESKY_HANDLE_FOR_TES_B" in (project_dir / "blogger.log").read_text(encoding="utf-8")
