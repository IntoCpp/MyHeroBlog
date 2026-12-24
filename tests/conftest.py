"""Shared pytest fixtures.

- project_dir: a copy of the sample project, so tests never change the fixture.
- epub_source: a small EPUB built in the test (no copyrighted text, fast to create).
- fake_runner / canned_payloads: a stage runner that makes no AI call (Phase 2 tests).
- detach_logging: removes the handlers that setup_logging adds, after each test.
- isolated_environment: the operator's .env is never loaded, and the test accounts have fake
  credentials, so no test depends on the real environment or on the order the tests run in.
"""

import logging
import shutil
from datetime import datetime
from pathlib import Path

import pytest
import yaml
from ebooklib import epub
from pydantic import BaseModel

from microblogger.common.errors import GenerationError
from microblogger.common.logging_setup import LOGGER_NAME
from microblogger.generator.agent_runner import StageResult
from microblogger.publishing.base import (
    AccountRecord,
    HealthResult,
    LookupResult,
    PostListResult,
    PublishResult,
    RecordListResult,
)
from microblogger.generator.stages import (
    BlogGeneration,
    ChapterAnalysis,
    ChapterSummary,
    InteractionPlan,
    PlannedPost,
    StageSpec,
    StoryPlan,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PROJECT = REPO_ROOT / "tests" / "fixtures" / "the_gift_of_the_magi"


def character_data(cid: str, name: str | None = None, account: str | None = None, **extra) -> dict:
    """One character of project.yaml. account names the variables: MB_<ACCOUNT>_HANDLE..."""
    account = (account or cid).upper()
    return {
        "id": cid,
        "name": name or cid.capitalize(),
        "identity": f"{cid} of the test story",
        "handle_env": f"MB_{account}_HANDLE",
        "app_password_env": f"MB_{account}_PASSWORD",
        **extra,
    }


def project_data(mode: str = "SS", characters: list[dict] | None = None, **extra) -> dict:
    """A valid project.yaml as a dict. SS: della; SM: della and jim on one account; MM: della and
    jim on their own accounts. extra replaces top-level keys."""
    if characters is None:
        if mode == "SS":
            characters = [character_data("della")]
        elif mode == "SM":
            characters = [character_data("della", account="shared"),
                          character_data("jim", account="shared")]
        else:
            characters = [character_data("della"), character_data("jim")]
    data = {
        "schema_version": 2,
        "story_mode": mode,
        "story": {"id": "gift-of-the-magi-della", "title": "The Gift of the Magi"},
        "source": {"document_path": "./TheGiftOfTheMagi.txt"},
        "characters": characters,
        "schedule": {"frequency": "12h"},
        "content": {"max_post_length": 300, "link_buffer": 50},
        "platform": "bluesky",
        "publishing": {"origin": "2026-12-10T08:00:00Z", "dry_run": False},
    }
    data.update(extra)
    return data


def write_project(folder: Path, data: dict) -> Path:
    """Write project.yaml in folder and return its path."""
    path = Path(folder) / "project.yaml"
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


@pytest.fixture
def project_dir(tmp_path: Path) -> Path:
    """A fresh copy of the sample project (tests/fixtures/the_gift_of_the_magi) in a temporary
    folder. Tests may change its files freely.

    If many tests fail with "required file not found" or a validation error, check the fixture
    files first: a missing or edited file there breaks every test that uses this fixture.
    """
    destination = tmp_path / "the_gift_of_the_magi"
    # The fixture is a copy kept under tests/; nothing in test_data is read. Cache files and logs are
    # left out in case someone copies a real project in.
    shutil.copytree(SAMPLE_PROJECT, destination, ignore=shutil.ignore_patterns("cache-*.yaml", "*.log"))
    return destination


@pytest.fixture
def story_dir(project_dir: Path) -> Path:
    """The sample project before any generation: no chronicle.yaml, so the story has not started.

    The sample folder ships with a chronicle (it is used by the Blogger tests). A generator test
    that starts a story needs this variant, because mb-generate refuses a chronicle that has no
    progress file.
    """
    (project_dir / "chronicle.yaml").unlink(missing_ok=True)
    return project_dir


@pytest.fixture
def epub_source(tmp_path: Path) -> Path:
    """A small EPUB with two chapters, built in the test. Chapter one has two paragraphs and
    chapter two has one. Used to check EPUB reading (common/source.py).
    """
    book = epub.EpubBook()
    book.set_identifier("microblogger-test-book")
    book.set_title("Test Book")
    book.set_language("en")

    chapters = [
        epub.EpubHtml(title="Chapter One", file_name="chapter1.xhtml", lang="en"),
        epub.EpubHtml(title="Chapter Two", file_name="chapter2.xhtml", lang="en"),
    ]
    chapters[0].content = (
        "<html><head><title>Chapter One</title></head><body>"
        "<p>First paragraph of the first chapter.</p>"
        "<p>Second paragraph.</p></body></html>"
    )
    chapters[1].content = (
        "<html><head><title>Chapter Two</title></head><body>"
        "<h1>Chapter Two</h1><p>Only paragraph of chapter two.</p></body></html>"
    )
    for chapter in chapters:
        book.add_item(chapter)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.toc = tuple(chapters)
    book.spine = ["nav", *chapters]

    path = tmp_path / "test-book.epub"
    epub.write_epub(str(path), book)
    return path


FAKE_CREDENTIALS = {
    "BLUESKY_HANDLE_FOR_TES_A": "della.test",
    "BLUESKY_APP_PASSWORD_FOR_TES_A": "fake-password-a",
    "BLUESKY_HANDLE_FOR_TES_B": "jim.test",
    "BLUESKY_APP_PASSWORD_FOR_TES_B": "fake-password-b",
}


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    """No test reads the operator's .env (it holds real keys), and the two test accounts of the
    sample projects have fake credentials. A test that needs them missing deletes them."""
    for module in ("microblogger.blogger.cli", "microblogger.generator.cli"):
        monkeypatch.setattr(f"{module}.load_dotenv_file", lambda *a, **k: False)
    for name, value in FAKE_CREDENTIALS.items():
        monkeypatch.setenv(name, value)


@pytest.fixture(autouse=True)
def isolated_prices(monkeypatch, tmp_path):
    """No test reads the operator's price file (ongoing_blog/prices.yaml, SG-29). The default
    path points to a file that does not exist; a test that needs prices writes this path."""
    path = tmp_path / "ongoing_blog" / "prices.yaml"
    monkeypatch.setattr("microblogger.generator.usage.PRICE_FILE", path)
    return path


@pytest.fixture(autouse=True)
def detach_logging():
    """setup_logging attaches handlers and turns off propagation; undo both after each test."""
    yield
    logger = logging.getLogger(LOGGER_NAME)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.propagate = True


def build_canned_payloads() -> dict[str, BaseModel]:
    """Stage outputs that match the sample chronicle (three entries: 0s, 12h, 24h)."""
    return {
        "chapter_analysis": ChapterAnalysis(
            chapters=[
                ChapterSummary(
                    title="Christmas Eve",
                    events=["Della counts her savings", "Della sells her hair"],
                    characters=["Della", "Madame Sofronie"],
                )
            ],
            running_summary="Della looks for a gift for Jim on Christmas Eve.",
        ),
        "story_planning": StoryPlan(
            planned_posts=[
                PlannedPost(slot_index=0, publish_after="0s", event_refs=["savings"]),
                PlannedPost(slot_index=1, publish_after="12h", event_refs=["hair sale"]),
                PlannedPost(slot_index=2, publish_after="24h", event_refs=["the watch chain"]),
            ],
        ),
        "blog_generation": BlogGeneration(
            entries=[
                {
                    "entry_id": "e-0001",
                    "publish_after": "0s",
                    "text": "One dollar and eighty-seven cents. Tomorrow is Christmas.",
                    "in_story_time": "Christmas Eve, afternoon",
                },
                {
                    "entry_id": "e-0002",
                    "publish_after": "12h",
                    "text": "Twenty dollars for my hair. I did not let myself think.",
                    "in_story_time": "Christmas Eve, after the sale",
                },
                {
                    "entry_id": "e-0003",
                    "publish_after": "24h",
                    "text": "Jim's watch will have a chain at last.",
                    "in_story_time": "Christmas Eve, waiting",
                },
            ],
            generator_notes="Canned entries for tests.",
        ),
        # Stage 4 runs only in MM mode; the SS sample never reads it.
        "interactions": InteractionPlan(interactions=[], notes="Canned: no reactions."),
    }


class FakeStageRunner:
    """Stands in for the AI runner. Records each call and returns canned payloads.

    fail_on: name of a stage that raises GenerationError instead of returning.
    """

    def __init__(
        self,
        payloads: dict[str, BaseModel] | None = None,
        fail_on: str | None = None,
    ) -> None:
        self.payloads = payloads if payloads is not None else build_canned_payloads()
        self.fail_on = fail_on
        self.calls: list[tuple[str, str, str]] = []  # (stage name, model, user input)

    def run_stage(self, spec: StageSpec, user_input: str, model: str) -> StageResult:
        self.calls.append((spec.name, model, user_input))
        if spec.name == self.fail_on:
            raise GenerationError(f"fake failure in stage {spec.name}")
        return StageResult(
            payload=self.payloads[spec.name],
            model=model,
            parameters={"fake": True},
        )

    @property
    def stage_names(self) -> list[str]:
        return [name for name, _, _ in self.calls]


@pytest.fixture
def canned_payloads() -> dict[str, BaseModel]:
    """The three stage outputs that match the sample chronicle (see build_canned_payloads)."""
    return build_canned_payloads()


@pytest.fixture
def fake_runner() -> FakeStageRunner:
    """A FakeStageRunner with the default canned output. Use make_runner for custom behaviour."""
    return FakeStageRunner()


@pytest.fixture
def make_runner():
    """The FakeStageRunner class, for tests that need custom payloads or fail_on."""
    return FakeStageRunner


class FakePublisher:
    """Stands in for one account. Returns scripted results in order, then successes.

    Each call to publish() records the text, so tests can check order and count; calls records
    every action as (method, argument). account_posts is the account's list of posts: a
    successful publish adds to it, a successful deletion removes from it, and list_post_ids()
    returns it (or list_result, when given). records holds the likes, reposts and follows of the
    account (AccountRecord, by kind). A handle resolves to "did:fake:<handle>"; did is this
    account's own id.
    """

    def __init__(
        self,
        results: list[PublishResult] | None = None,
        health: HealthResult | None = None,
        delete_results: list[PublishResult] | None = None,
        account_posts: list[str] | None = None,
        list_result: PostListResult | None = None,
        handle: str = "account.test",
    ) -> None:
        self.results = list(results or [])
        self.delete_results = list(delete_results or [])
        self.account_posts = list(account_posts or [])
        self.list_result = list_result
        self.published: list[str] = []
        self.deleted: list[str] = []
        self.calls: list[tuple] = []
        self.records: dict[str, list[AccountRecord]] = {"like": [], "repost": [], "follow": []}
        self.handle = handle
        self.did = f"did:fake:{handle}"
        self.health = health or HealthResult(ok=True, details=["fake publisher"])

    def _next(self, default: PublishResult) -> PublishResult:
        return self.results.pop(0) if self.results else default

    def publish(self, text, reply_to=None, quote=None, mentions=()) -> PublishResult:
        self.published.append(text)
        self.calls.append(("publish", text, reply_to, quote, tuple(mentions)))
        number = len(self.published)
        result = self._next(
            PublishResult(ok=True, post_id=f"at://{self.did}/app.bsky.feed.post/{number}",
                          cid=f"cid-{self.handle}-{number}")
        )
        if result.ok and result.post_id:
            self.account_posts.append(result.post_id)
        return result

    def _record(self, kind: str, subject: str) -> PublishResult:
        number = sum(len(v) for v in self.records.values()) + 1
        uri = f"at://{self.did}/app.bsky.{kind}/{number}"
        result = self._next(PublishResult(ok=True, post_id=uri))
        if result.ok:
            self.records[kind].append(AccountRecord(uri=result.post_id or uri, subject=subject))
        return result

    def like(self, target) -> PublishResult:
        self.calls.append(("like", target))
        return self._record("like", target.uri)

    def repost(self, target) -> PublishResult:
        self.calls.append(("repost", target))
        return self._record("repost", target.uri)

    def follow(self, handle) -> PublishResult:
        self.calls.append(("follow", handle))
        return self._record("follow", f"did:fake:{handle}")

    def unfollow(self, handle) -> PublishResult:
        self.calls.append(("unfollow", handle))
        result = self._next(PublishResult(ok=True))
        if result.ok:
            did = f"did:fake:{handle}"
            self.records["follow"] = [r for r in self.records["follow"] if r.subject != did]
        return result

    def delete_post(self, post_id: str) -> PublishResult:
        self.deleted.append(post_id)
        result = (
            self.delete_results.pop(0)
            if self.delete_results
            else PublishResult(ok=True, post_id=post_id)
        )
        if result.ok and post_id in self.account_posts:
            self.account_posts.remove(post_id)
        return result

    def delete_record(self, uri: str) -> PublishResult:
        self.deleted.append(uri)
        result = (
            self.delete_results.pop(0) if self.delete_results else PublishResult(ok=True, post_id=uri)
        )
        if result.ok:
            for kind in self.records:
                self.records[kind] = [r for r in self.records[kind] if r.uri != uri]
        return result

    def list_post_ids(self) -> PostListResult:
        if self.list_result is not None:
            return self.list_result
        return PostListResult(ok=True, post_ids=list(self.account_posts))

    def list_records(self, kind) -> RecordListResult:
        return RecordListResult(ok=True, records=list(self.records[kind]))

    def resolve_handle(self, handle) -> LookupResult:
        return LookupResult(ok=True, value=f"did:fake:{handle}")

    def healthcheck(self) -> HealthResult:
        return self.health


class FakeClock:
    """A clock that tests set by hand. Calling it returns the current fake time."""

    def __init__(self, start: datetime) -> None:
        self.current = start

    def __call__(self) -> datetime:
        return self.current


@pytest.fixture
def make_publisher():
    """The FakePublisher class, for tests that need scripted results."""
    return FakePublisher


@pytest.fixture
def make_clock():
    """The FakeClock class."""
    return FakeClock
