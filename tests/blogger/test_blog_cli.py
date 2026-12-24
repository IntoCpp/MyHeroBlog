from datetime import datetime, timezone

import pytest

from microblogger.blogger.cli import build_parser, main
from microblogger.blogger.ledger import LedgerFile
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle, Ledger, LedgerEntry
from microblogger.generator.pipeline import run_generator
from microblogger.publishing.base import PostListResult, PublishResult

ORIGIN_PAST = "2020-01-01T00:00:00Z"


@pytest.fixture(autouse=True)
def no_real_dotenv(monkeypatch):
    """Keep the operator's real .env out of the tests."""
    monkeypatch.setattr("microblogger.blogger.cli.load_dotenv_file", lambda *a, **k: False)


def _set_project(project_dir, *, dry_run: bool, origin: str | None = None) -> None:
    path = project_dir / "project.yaml"
    text = path.read_text(encoding="utf-8")
    text = text.replace("dry_run: true", f"dry_run: {'true' if dry_run else 'false'}")
    if origin is not None:
        text = text.replace('origin: "2026-12-10T08:00:00Z"', f'origin: "{origin}"')
    path.write_text(text, encoding="utf-8")


def _log(project_dir) -> str:
    return (project_dir / "blogger.log").read_text(encoding="utf-8")


def test_help_lists_every_option(capsys):
    """Checks that mb-blog --help lists every option and exits 0.

    Expected: each option name appears in the help text.
    If it fails: an option was renamed or removed in build_parser (blogger/cli.py).
    """
    with pytest.raises(SystemExit) as excinfo:
        main(["--help"])

    out = capsys.readouterr().out
    assert excinfo.value.code == 0
    for option in ("--dry-run", "--testconn", "--reset-ledger", "--shift-missed", "--yes",
                   "--verbose", "--delete-posts"):
        assert option in out


def test_reset_without_yes_exits_two_and_leaves_the_ledger_unchanged(project_dir):
    """Checks that --reset-ledger without --yes is refused as a usage error.

    Expected: exit code 2 and publication-ledger.yaml is byte-for-byte unchanged.
    If it fails: the --yes check in main() was removed or moved, so a reset can run unconfirmed.
    """
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--reset-ledger"])

    assert excinfo.value.code == 2
    assert ledger_path.read_bytes() == before


def test_yes_without_reset_is_a_usage_error(project_dir):
    """Checks that --yes on its own (without --reset-ledger) is a usage error.

    Expected: exit code 2.
    If it fails: the "--yes is only valid with --reset-ledger" check in main() was removed.
    """
    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--yes"])

    assert excinfo.value.code == 2


def test_dry_run_with_reset_is_refused(project_dir):
    """Checks that --dry-run and --reset-ledger cannot be combined.

    Expected: argparse refuses the combination with exit code 2.
    If it fails: the mutually exclusive mode group in build_parser() no longer includes both.
    """
    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--dry-run", "--reset-ledger", "--yes"])

    assert excinfo.value.code == 2


HANDLE_VAR = "BLUESKY_HANDLE_FOR_TES_A"
PASSWORD_VAR = "BLUESKY_APP_PASSWORD_FOR_TES_A"


@pytest.fixture
def no_credentials(monkeypatch):
    monkeypatch.delenv(HANDLE_VAR, raising=False)
    monkeypatch.delenv(PASSWORD_VAR, raising=False)


def test_testconn_without_credentials_names_the_variables_and_exits_one(project_dir, no_credentials):
    """Checks that --testconn with no credentials in the environment fails clearly.

    Expected: exit code 1, and the log names both credential variables (not their values).
    If it fails: require_credentials() is not run before --testconn, or missing_message() changed.
    """
    code = main([str(project_dir), "--testconn"])

    assert code == 1
    log = _log(project_dir)
    assert HANDLE_VAR in log and PASSWORD_VAR in log


def test_testconn_needs_no_chronicle(project_dir, make_publisher):
    """Checks that --testconn works without chronicle.yaml (it only checks the account).

    Expected: exit code 0 with the chronicle file removed.
    If it fails: _testconn() now loads the chronicle, which it must not do (CLI-4).
    """
    (project_dir / "chronicle.yaml").unlink()

    code = main([str(project_dir), "--testconn"], publisher=make_publisher())

    assert code == 0


def test_testconn_reports_each_detail_line_and_passes(project_dir, make_publisher):
    """Checks that a successful --testconn writes each detail line and a pass message to the log.

    Expected: exit code 0; the detail line and "connection check passed" are in blogger.log.
    If it fails: _testconn() does not log HealthResult.details, or the pass path changed.
    """
    from microblogger.publishing.base import HealthResult

    publisher = make_publisher(health=HealthResult(ok=True, details=["service: https://bsky.social"]))

    code = main([str(project_dir), "--testconn"], publisher=publisher)

    assert code == 0
    log = _log(project_dir)
    assert "service: https://bsky.social" in log
    assert "connection check passed" in log


def test_testconn_failure_exits_one(project_dir, make_publisher):
    """Checks that a failed connection check makes --testconn exit with an error.

    Expected: exit code 1 and "connection check failed" in blogger.log.
    If it fails: _testconn() ignores HealthResult.ok.
    """
    from microblogger.publishing.base import HealthResult

    publisher = make_publisher(health=HealthResult(ok=False, details=["status: failed (auth)"]))

    code = main([str(project_dir), "--testconn"], publisher=publisher)

    assert code == 1
    assert "connection check failed" in _log(project_dir)


def test_testconn_never_prints_the_password(project_dir, make_publisher, monkeypatch, capsys):
    """Checks that the app password never reaches the log or the console, even in verbose mode.

    The fake publisher deliberately echoes the password. Expected: the secret is masked in
    blogger.log and absent from stdout.
    If it fails: setup_logging() was not given the secret values, or RedactingFilter changed.
    """
    from microblogger.publishing.base import HealthResult

    secret = "abcd-efgh-ijkl-mnop"
    monkeypatch.setenv(PASSWORD_VAR, secret)
    leaky = HealthResult(ok=True, details=[f"debug echo {secret}"])

    main([str(project_dir), "--testconn", "-v"], publisher=make_publisher(health=leaky))

    assert secret not in _log(project_dir)
    assert secret not in capsys.readouterr().out


def test_sample_project_defaults_to_dry_run_and_writes_no_ledger_changes(project_dir):
    """Checks that the sample project (dry_run: true) lists all entries and changes nothing.

    Expected: exit code 0, a "DRY RUN would publish" line for each of e-0001 to e-0003, and the
    ledger file is byte-for-byte unchanged.
    If it fails: project.yaml's dry_run is not honoured by _publish(), or a dry run writes.
    """
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    code = main([str(project_dir)])

    assert code == 0
    log = _log(project_dir)
    for entry_id in ("e-0001", "e-0002", "e-0003"):
        assert f"DRY RUN would publish {entry_id}" in log
    assert ledger_path.read_bytes() == before


def test_dry_run_does_not_create_a_missing_ledger(project_dir):
    """Checks that a dry run does not create publication-ledger.yaml when it is absent.

    Expected: exit code 0 and the ledger file still does not exist afterwards.
    If it fails: _publish() uses LedgerFile.load_or_create on the dry-run path.
    """
    (project_dir / "publication-ledger.yaml").unlink()

    assert main([str(project_dir), "--dry-run"]) == 0

    assert not (project_dir / "publication-ledger.yaml").exists()


def test_dry_run_does_not_need_an_origin(project_dir):
    """Checks that a dry run works without publishing.origin in project.yaml.

    Expected: exit code 0.
    If it fails: require_origin() runs before the dry-run branch in _publish().
    """
    _set_project(project_dir, dry_run=True, origin="")

    assert main([str(project_dir), "--dry-run"]) == 0


def test_publish_run_needs_an_origin(project_dir, make_publisher):
    """Checks that a real publish run refuses to start without publishing.origin.

    Expected: exit code 1 and the log says "publishing.origin is required".
    If it fails: require_origin() is skipped on the publish path, so posts would have no start time.
    """
    _set_project(project_dir, dry_run=False, origin="")

    code = main([str(project_dir)], publisher=make_publisher())

    assert code == 1
    assert "publishing.origin is required" in _log(project_dir)


def test_publish_run_without_credentials_stops_before_touching_the_ledger(project_dir, no_credentials):
    """Checks that a publish run with no credentials stops before any ledger work.

    Expected: exit code 1, both credential variable names are logged, and no ledger file is created.
    If it fails: the publisher is built after LedgerFile.load_or_create, or the order of checks
    in _publish() changed.
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    (project_dir / "publication-ledger.yaml").unlink()

    code = main([str(project_dir)])

    assert code == 1
    log = _log(project_dir)
    assert HANDLE_VAR in log and PASSWORD_VAR in log
    assert not (project_dir / "publication-ledger.yaml").exists()


def test_publish_run_with_a_publisher_posts_only_what_is_due(project_dir, make_publisher):
    """Checks an end-to-end publish run against a fake platform, with origin set in the past.

    Expected: exit 0, exactly one post (e-0001 is due; e-0002 at +12h is not), and the ledger
    records e-0001 as published and has no entry for e-0002.
    If it fails: the due-time check in run_publish() or the ledger save is wrong.
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    publisher = make_publisher()

    code = main([str(project_dir)], publisher=publisher)

    assert code == 0
    assert len(publisher.published) == 1
    ledger = load_yaml(project_dir / "publication-ledger.yaml", Ledger)
    assert ledger.entries["e-0001"].status == "published"
    assert "e-0002" not in ledger.entries


@pytest.mark.parametrize("flags, expect_debug", [([], False), (["-v"], True)], ids=["quiet", "verbose"])
def test_verbose_flag_controls_debug_lines(project_dir, make_publisher, flags, expect_debug):
    """Checks that the debug line about entry due times appears only with -v.

    Expected: the line "entry e-0001: due" is in blogger.log with -v and absent without it.
    If it fails: log_verbose() is no longer gated by the verbose flag in setup_logging().
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)

    main([str(project_dir), *flags], publisher=make_publisher())

    assert ("entry e-0001: due" in _log(project_dir)) is expect_debug


@pytest.mark.parametrize("project_verbose, flags, expect_debug", [
    ("false", [], False),
    ("true", [], True),
    ("false", ["-v"], True),
], ids=["default-quiet", "project-verbose", "flag-verbose"])
def test_project_verbose_setting_enables_debug_lines(
    project_dir, make_publisher, project_verbose, flags, expect_debug
):
    """Checks that verbose: true in project.yaml gives the same debug lines as -v.

    Expected: the line "entry e-0001: due" is in blogger.log when verbose is true in project.yaml or
    -v is given, and absent otherwise.
    If it fails: _project_verbose() in blogger/cli.py is not read, or ProjectConfig lost the field.
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    path = project_dir / "project.yaml"
    path.write_text(
        path.read_text(encoding="utf-8") + f"verbose: {project_verbose}\n", encoding="utf-8"
    )

    main([str(project_dir), *flags], publisher=make_publisher())

    assert ("entry e-0001: due" in _log(project_dir)) is expect_debug


def test_reset_restores_the_ledger_and_leaves_the_chronicle_unchanged(project_dir, make_publisher):
    """Checks that --reset-ledger --yes clears publication outcomes but keeps the chronicle.

    Setup: one entry is published first. Expected: exit 0, chronicle.yaml byte-for-byte unchanged,
    e-0001 is back to unpublished, and time_adjustment is 0s.
    If it fails: _reset() changes the chronicle, or LedgerFile.reset() does not clear everything.
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    account = make_publisher()
    main([str(project_dir)], publisher=account)
    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=account) == 0
    chronicle_path = project_dir / "chronicle.yaml"
    chronicle_before = chronicle_path.read_bytes()

    code = main([str(project_dir), "--reset-ledger", "--yes"])

    assert code == 0
    assert chronicle_path.read_bytes() == chronicle_before
    ledger = LedgerFile.load(project_dir / "publication-ledger.yaml", "gift-of-the-magi-della")
    assert ledger.get("e-0001").status == "unpublished"
    assert ledger.time_adjustment.total_seconds() == 0


def test_story_mismatch_stops_the_run(project_dir):
    """Checks that a ledger belonging to another story stops the run before anything is done.

    Setup: the ledger's story_id is changed to "other-story". Expected: exit 1 and the log says
    the ledger "belongs to story 'other-story'".
    If it fails: LedgerFile.load() is not checking the story id (BL-3).
    """
    ledger_path = project_dir / "publication-ledger.yaml"
    ledger_path.write_text(
        ledger_path.read_text(encoding="utf-8").replace("gift-of-the-magi-della", "other-story"),
        encoding="utf-8",
    )

    code = main([str(project_dir), "--dry-run"])

    assert code == 1
    assert "belongs to story 'other-story'" in _log(project_dir)


def test_missing_chronicle_is_reported(project_dir):
    """Checks that a dry run with no chronicle.yaml reports the missing file.

    Expected: exit 1 and the log says "required file not found".
    If it fails: load_yaml() no longer raises FileMissingError for an absent file (ERR-2).
    """
    (project_dir / "chronicle.yaml").unlink()

    code = main([str(project_dir), "--dry-run"])

    assert code == 1
    assert "required file not found" in _log(project_dir)


def test_chronicle_from_the_phase_2_pipeline_is_accepted_by_dry_run(story_dir, make_runner):
    """Cross-check between the two utilities: a chronicle made by mb-generate must be accepted
    by mb-blog --dry-run.

    Expected: exit 0 and one "DRY RUN would publish" line per entry the generator wrote.
    If it fails: the generator's output no longer matches what the Blogger's Chronicle model
    accepts. Compare models.Chronicle with generator/chronicle_builder.py.
    """
    run_generator(story_dir, make_runner())
    chronicle = load_yaml(story_dir / "chronicle.yaml", Chronicle)

    code = main([str(story_dir), "--dry-run"])

    assert code == 0
    log = _log(story_dir)
    for entry in chronicle.entries:
        assert f"DRY RUN would publish {entry.entry_id}" in log


def test_parser_names_the_program():
    """Checks that the Blogger's argument parser identifies itself as mb-blog.

    Expected: prog is "mb-blog" (it appears in usage and help messages).
    If it fails: build_parser() was given a different prog name.
    """
    assert build_parser().prog == "mb-blog"


POST_URIS = [f"at://did:plc:test/app.bsky.feed.post/{n}" for n in (1, 2, 3)]


def _seed_published_ledger(project_dir):
    """A ledger in which the three sample entries are published, each with a post URI.

    Written directly, as after real publish runs. A real run would shift the schedule by the
    lateness of each post, so the later entries would not be due in the same run.
    """
    published_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
    entries = {
        f"e-000{n}": LedgerEntry(
            status="published",
            published_at=published_at,
            platform="bluesky",
            platform_post_id=f"at://did:plc:test/app.bsky.feed.post/{n}",
        )
        for n in (1, 2, 3)
    }
    ledger = Ledger(schema_version=1, story_id="gift-of-the-magi-della", entries=entries)
    LedgerFile(project_dir / "publication-ledger.yaml", ledger).save()


def test_delete_posts_without_yes_is_a_usage_error(project_dir):
    """Checks that --delete-posts without --yes is refused before anything is deleted.

    Expected: exit code 2.
    If it fails: the --yes check for --delete-posts in main() was removed.
    """
    with pytest.raises(SystemExit) as excinfo:
        main([str(project_dir), "--delete-posts"])

    assert excinfo.value.code == 2


def test_reset_is_refused_while_posts_are_still_on_the_platform(project_dir, make_publisher):
    """Checks that --reset-ledger does nothing while a published post has not been deleted.

    Setup: entries are published, no deletion has run. Expected: exit 1 and the ledger file is
    byte-for-byte unchanged, so the post IDs are kept.
    If it fails: the reset would forget post IDs, and the next publish run would post again.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=False)
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()

    code = main([str(project_dir), "--reset-ledger", "--yes"])

    assert code == 1
    assert ledger_path.read_bytes() == before


def test_delete_posts_stops_at_rate_limit_and_resumes_from_the_record(project_dir, make_publisher):
    """Checks that a rate limit stops the deletion run, keeps the deletions already made, and
    that the next run deletes only the rest.

    Setup: three posts; the second deletion is rate limited. Expected: the first run exits 1 with
    "tomorrow" in blogger.log, only e-0001 has deleted_at set. The second run (no limit) deletes
    e-0002 and e-0003 and exits 0.
    If it fails: deletions are not recorded one by one, or a rate limit is not a stop.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=False)
    limited = make_publisher(
        account_posts=POST_URIS,
        delete_results=[
            PublishResult(ok=True, post_id="post-1"),
            PublishResult(ok=False, error_code="rate_limited", error_message="429", permanent=False),
        ]
    )

    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=limited) == 1

    ledger_path = project_dir / "publication-ledger.yaml"
    ledger = load_yaml(ledger_path, Ledger)
    assert ledger.entries["e-0001"].deleted_at is not None
    assert ledger.entries["e-0002"].deleted_at is None
    assert ledger.entries["e-0003"].deleted_at is None
    assert ledger.entries["e-0001"].status == "published"
    assert "tomorrow" in _log(project_dir)

    later = make_publisher(account_posts=POST_URIS[1:])
    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=later) == 0
    assert later.deleted == POST_URIS[1:]
    ledger = load_yaml(ledger_path, Ledger)
    assert all(ledger.entries[e].deleted_at for e in ("e-0001", "e-0002", "e-0003"))


def test_publish_does_not_repost_entries_whose_posts_were_deleted(project_dir, make_publisher):
    """Checks that a deleted post leaves its entry "published", so a publish run posts nothing.

    Expected: after deletion, the publish run exits 0 and the fake publisher receives no post.
    If it fails: deletion changed the entry status, and the publish run would post it again.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=False)
    account = make_publisher(account_posts=POST_URIS)
    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=account) == 0

    again = make_publisher()
    assert main([str(project_dir)], publisher=again) == 0
    assert again.published == []


def test_delete_posts_is_refused_in_a_dry_run_project(project_dir, make_publisher):
    """Checks that a project with publishing.dry_run: true deletes nothing.

    Expected: exit 1, and the fake publisher receives no delete call.
    If it fails: a dry-run project could delete live posts.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=True)
    publisher = make_publisher()

    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=publisher) == 1
    assert publisher.deleted == []


def test_delete_posts_empties_the_account_even_after_a_post_was_deleted_by_hand(
    project_dir, make_publisher
):
    """Checks that --delete-posts deletes every post of the account, not only the ledger's, and
    is not stopped by a post the operator already removed by hand.

    Setup: the ledger has three posts; on the account, post 2 is gone (deleted by hand) and there
    is a post the ledger does not know. Expected: exit 0; posts 1, 3 and the unknown post are
    deleted; all three entries are marked deleted, so --reset-ledger is then accepted.
    If it fails: run_delete() works from the ledger again, and a hand deletion blocks the restart.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=False)
    unknown = "at://did:plc:test/app.bsky.feed.post/99"
    account = make_publisher(account_posts=[POST_URIS[0], POST_URIS[2], unknown])

    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=account) == 0

    assert account.deleted == [POST_URIS[0], POST_URIS[2], unknown]
    assert account.account_posts == []
    ledger = load_yaml(project_dir / "publication-ledger.yaml", Ledger)
    assert all(ledger.entries[e].deleted_at for e in ("e-0001", "e-0002", "e-0003"))
    assert "no longer on the account" in _log(project_dir)
    assert main([str(project_dir), "--reset-ledger", "--yes"]) == 0


def test_delete_posts_stops_when_the_account_cannot_be_listed(project_dir, make_publisher):
    """Checks that a failure to read the account's posts deletes nothing and marks nothing.

    Expected: exit 1, no delete call, and the ledger file is byte-for-byte unchanged.
    If it fails: entries would be marked deleted while their posts are still online.
    """
    _seed_published_ledger(project_dir)
    _set_project(project_dir, dry_run=False)
    ledger_path = project_dir / "publication-ledger.yaml"
    before = ledger_path.read_bytes()
    account = make_publisher(
        account_posts=POST_URIS,
        list_result=PostListResult(ok=False, error_code="network", error_message="down"),
    )

    assert main([str(project_dir), "--delete-posts", "--yes"], publisher=account) == 1

    assert account.deleted == []
    assert ledger_path.read_bytes() == before
    assert "could not list the posts of the account" in _log(project_dir)


# --- short log (MC-32) -----------------------------------------------------------------------


def test_idle_run_writes_one_line_and_no_header(project_dir, make_publisher):
    """Checks MC-32: a publish run with nothing due writes one log line and no run header.

    Setup: origin far in the future; two runs.
    Expected: the log has exactly two lines, both "nothing is due yet"; no "mb-blog started".
    If it fails: a line in the publish path lost extra=QUIET, or log_run_start() is no longer
    deferred in publish mode; a scheduled task would fill the log with headers.
    """
    _set_project(project_dir, dry_run=False, origin="2099-01-01T00:00:00Z")
    for _ in range(2):
        assert main([str(project_dir)], publisher=make_publisher()) == 0
    lines = _log(project_dir).splitlines()
    assert len(lines) == 2
    assert all("nothing is due yet" in line for line in lines)


def test_run_that_publishes_writes_the_header_first(project_dir, make_publisher):
    """Checks MC-32: when a run does something, the header comes before its first line.

    Expected: "mb-blog started" appears once, before "published e-0001".
    If it fails: the deferred header filter (common/logging_setup.py) does not see the records
    of the child logger microblogger.blogger, or writes the header after the record.
    """
    _set_project(project_dir, dry_run=False, origin=ORIGIN_PAST)
    assert main([str(project_dir)], publisher=make_publisher()) == 0
    text = _log(project_dir)
    assert text.count("mb-blog started") == 1
    assert text.index("mb-blog started") < text.index("published e-0001")


def test_shift_missed_needs_no_credentials_and_is_refused_in_dry_run(project_dir, no_credentials):
    """Checks CLI-9 and BL-33 through mb-blog: --shift-missed runs without credentials (it posts
    nothing) and shifts the story when entries are missed; it is refused in a dry run.

    Setup: origin in 2020, so every entry is missed; the account variables are unset.
    Expected: dry run: exit 1 and no ledger; real run: exit 0, a ledger with a time adjustment
    above 0s, and no post.
    If it fails: _shift() (blogger/cli.py) checks credentials, or runs in a dry run.
    """
    (project_dir / "publication-ledger.yaml").unlink(missing_ok=True)
    _set_project(project_dir, dry_run=True, origin=ORIGIN_PAST)
    assert main([str(project_dir), "--shift-missed"]) == 1
    assert not (project_dir / "publication-ledger.yaml").exists()

    _set_project(project_dir, dry_run=False)
    assert main([str(project_dir), "--shift-missed"]) == 0
    saved = load_yaml(project_dir / "publication-ledger.yaml", Ledger)
    assert saved.time_adjustment.total_seconds() > 0
    assert not saved.entries
    assert "story shifted by" in _log(project_dir)
