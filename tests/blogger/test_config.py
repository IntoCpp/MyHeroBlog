import pytest
from conftest import character_data, project_data

from microblogger.blogger.accounts import build_accounts, require_all_credentials
from microblogger.blogger.config import require_origin
from microblogger.common.errors import ConfigError
from microblogger.common.models import ProjectConfig


def _config(mode: str = "SS", **extra) -> ProjectConfig:
    return ProjectConfig.model_validate(project_data(mode, **extra))


def test_all_variables_set_passes():
    """Checks that require_all_credentials() is silent when every character's variables are set.

    Expected: no exception for the two MM characters.
    If it fails: the check treats a set variable as missing (blogger/accounts.py).
    """
    env = {"MB_DELLA_HANDLE": "a", "MB_DELLA_PASSWORD": "b", "MB_JIM_HANDLE": "c",
           "MB_JIM_PASSWORD": "d"}
    require_all_credentials(_config("MM"), env)


def test_missing_variables_of_every_character_are_named():
    """Checks MC-7: with one MM character fully set and the other not, the error names the
    other character's two variables, and not the ones that are set.

    Expected: ConfigError naming MB_JIM_HANDLE and MB_JIM_PASSWORD only.
    If it fails: missing_credentials() (common/project.py) skips characters after the first, or
    reports set variables.
    """
    env = {"MB_DELLA_HANDLE": "a", "MB_DELLA_PASSWORD": "b"}
    with pytest.raises(ConfigError) as excinfo:
        require_all_credentials(_config("MM"), env)
    message = str(excinfo.value)
    assert "MB_JIM_HANDLE, MB_JIM_PASSWORD" in message
    assert "MB_DELLA" not in message


def test_shared_account_is_named_once():
    """Checks that in SM mode the shared variables are reported once, not once per character.

    Expected: "MB_SHARED_HANDLE, MB_SHARED_PASSWORD" exactly once in the message.
    If it fails: the operator would read the same name twice and wonder about a typo.
    """
    with pytest.raises(ConfigError) as excinfo:
        require_all_credentials(_config("SM"), {})
    assert str(excinfo.value).count("MB_SHARED_HANDLE") == 1


def test_one_publisher_per_account():
    """Checks build_accounts(): SM characters share one publisher; MM characters get one each.

    Expected: SM -> one group with both characters; MM -> two groups.
    If it fails: an SM post would log in twice, or an MM character would post on the other's
    account (blogger/accounts.py, account_key()).
    """
    made = []

    def factory(character):
        made.append(character.id)
        return object()

    sm = build_accounts(_config("SM"), {}, factory=factory)
    assert [ids for _, ids in sm.groups()] == [["della", "jim"]]
    mm = build_accounts(_config("MM"), {}, factory=factory)
    assert [ids for _, ids in mm.groups()] == [["della"], ["jim"]]
    assert made == ["della", "della", "jim"]


def test_handles_come_from_the_environment():
    """Checks that the handle of each character is read from its handle variable.

    Expected: handles {"della": "della.example", "jim": "jim.example"}.
    If it fails: mentions and follows would use the wrong account (blogger/accounts.py).
    """
    env = {"MB_DELLA_HANDLE": "della.example", "MB_JIM_HANDLE": "jim.example"}
    accounts = build_accounts(_config("MM"), env, factory=lambda c: object())
    assert accounts.handles == {"della": "della.example", "jim": "jim.example"}


def test_missing_origin_is_refused():
    """Checks that a publish run needs publishing.origin (BL-5).

    Expected: ConfigError mentioning publishing.origin.
    If it fails: require_origin() would let a run start without a time zero.
    """
    config = _config(publishing={"dry_run": False})
    with pytest.raises(ConfigError, match="publishing.origin"):
        require_origin(config)


def test_character_with_its_own_service_url_is_kept():
    """Checks that service_url is a per-character setting (MC-6).

    Expected: the character keeps the URL from project.yaml.
    If it fails: CharacterConfig lost the field, and a character on another server would log in
    to bsky.social.
    """
    characters = [character_data("della", service_url="https://pds.example")]
    assert _config(characters=characters).characters[0].service_url == "https://pds.example"
