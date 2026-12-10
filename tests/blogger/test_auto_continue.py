"""mb-blog auto-continue: running the next mb-generate part when the queue runs low."""

from datetime import datetime, timezone

from microblogger.blogger.cli import main
from microblogger.common.files import load_yaml
from microblogger.common.models import Chronicle
from microblogger.generator.pipeline import run_generator

NOW = datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc)


def _set_small_parts(project_dir):
    request_path = project_dir / "generation-request.yaml"
    text = request_path.read_text(encoding="utf-8")
    request_path.write_text(
        text.replace("  allow_research: false", "  allow_research: false\n  batch_source_chars: 4000"),
        encoding="utf-8",
    )


def _set_auto_continue(project_dir, threshold):
    """Turn on auto-continue, and turn off the sample's dry run (auto-continue never runs in one)."""
    path = project_dir / "project.yaml"
    text = path.read_text(encoding="utf-8").replace("dry_run: true", "dry_run: false")
    text += f"auto_continue: true\ncontinue_when_unpublished_below: {threshold}\n"
    path.write_text(text, encoding="utf-8")


def _log(project_dir) -> str:
    return (project_dir / "blogger.log").read_text(encoding="utf-8")


def test_queue_below_the_threshold_generates_the_next_part(story_dir, make_runner, make_publisher):
    """Checks that mb-blog runs one more part before publishing when the queue is short.

    Setup: part 1 is in the chronicle (3 unpublished entries), auto_continue is on, threshold 10.
    Expected: the chronicle grows to 6 entries and the log says auto-continue ran.
    If it fails: the publishing queue runs dry while the generator waits for a manual run.
    """
    _set_small_parts(story_dir)
    run_generator(story_dir, make_runner(), now=lambda: NOW)
    _set_auto_continue(story_dir, threshold=10)

    main([str(story_dir)], publisher=make_publisher(), generator_runner=make_runner())

    assert len(load_yaml(story_dir / "chronicle.yaml", Chronicle).entries) == 6
    assert "auto-continue: 3 unpublished entries" in _log(story_dir)


def test_queue_above_the_threshold_generates_nothing(story_dir, make_runner, make_publisher):
    """Checks that a long enough queue causes no generation.

    Setup: 3 unpublished entries, threshold 2. Expected: no AI call, the chronicle is unchanged.
    If it fails: auto-continue spends money when the queue does not need it.
    """
    _set_small_parts(story_dir)
    run_generator(story_dir, make_runner(), now=lambda: NOW)
    _set_auto_continue(story_dir, threshold=2)
    runner = make_runner()

    main([str(story_dir)], publisher=make_publisher(), generator_runner=runner)

    assert runner.calls == []
    assert len(load_yaml(story_dir / "chronicle.yaml", Chronicle).entries) == 3


def test_auto_continue_off_by_default_makes_no_call(story_dir, make_runner, make_publisher):
    """Checks that without auto_continue in project.yaml, mb-blog never calls the generator.

    Expected: no AI call and no auto-continue log line.
    If it fails: existing projects would start spending money after an upgrade.
    """
    _set_small_parts(story_dir)
    run_generator(story_dir, make_runner(), now=lambda: NOW)
    runner = make_runner()

    main([str(story_dir)], publisher=make_publisher(), generator_runner=runner)

    assert runner.calls == []
    assert "auto-continue" not in _log(story_dir)


def test_generator_failure_does_not_stop_publishing(project_dir, make_runner, make_publisher):
    """Checks that a failed auto-continue is logged and publishing still goes on.

    Setup: the sample folder has a chronicle but no progress file, so the generator refuses to run.
    Expected: the log says auto-continue failed, no AI call is made, and the run does not stop
    before publishing (the exit code comes from publishing, not from the generator).
    If it fails: a generator problem would block the posts that are already in the chronicle.
    """
    _set_auto_continue(project_dir, threshold=10)
    runner = make_runner()
    publisher = make_publisher()

    code = main([str(project_dir)], publisher=publisher, generator_runner=runner)

    assert runner.calls == []
    assert "auto-continue failed" in _log(project_dir)
    assert code == 0
    log = _log(project_dir)
    # Publishing ran: it either posted, or said nothing is due yet (depends on the clock).
    assert "nothing is due yet" in log or "published" in log or "all entries" in log
