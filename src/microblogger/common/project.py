"""The one reader of project.yaml (requirements MC-4, design §16.1).

load_project validates the schema (common/models.py, ProjectConfig) and the rules that need the
whole file: unique character ids and the story mode (MC-1). mb-generate, mb-blog and the scripts
all call it, so every tool applies the same checks.
"""

from collections.abc import Mapping

from microblogger.common.errors import ConfigError
from microblogger.common.files import ProjectPaths, parse_yaml, read_text, validate_data
from microblogger.common.models import CharacterConfig, ProjectConfig

OLD_FORMAT_HINT = (
    "project.yaml uses the format of revision 3 (schema_version 1). Revision 4 merged "
    "generation-request.yaml into project.yaml, with schema_version 2, story_mode and a "
    "characters list. See the README, section \"project.yaml\", and "
    "test_data/the_gift_of_the_magi/project.yaml for an example."
)


def load_project(paths: ProjectPaths) -> ProjectConfig:
    """Read and check project.yaml. Raises FileMissingError, ValidationError or ConfigError."""
    path = paths.project_config
    return parse_project(read_text(path), path.name)


def parse_project(text: str, name: str = "project.yaml") -> ProjectConfig:
    """Check the text of a project.yaml: the revision-3 refusal, the schema (ProjectConfig) and
    the rules that span the file (check_project). Shared by load_project and the
    comment-keeping save (common/project_writer.py), so both apply the same checks (MC-4).
    The source file is not looked for here."""
    data = parse_yaml(text, name)
    if isinstance(data, Mapping) and data.get("schema_version") == 1:
        raise ConfigError(OLD_FORMAT_HINT)
    config = validate_data(data, ProjectConfig, name)
    check_project(config)
    return config


def check_project(config: ProjectConfig) -> None:
    """The rules that span several fields: character ids and the story mode (MC-1).

    Ids are checked over every listed character; the story-mode rules count only the enabled
    ones (MC-35).
    """
    ids = config.character_ids
    duplicates = sorted({cid for cid in ids if ids.count(cid) > 1})
    if duplicates:
        raise ConfigError(f"project.yaml: character id listed twice: {', '.join(duplicates)}")

    mode = config.story_mode
    characters = config.enabled_characters
    count = len(characters)
    disabled = len(config.characters) - count
    # Disabled characters do not count (MC-35); the message says so only when there are some.
    note = f" ({disabled} disabled character(s) do not count)" if disabled else ""
    if mode == "SS" and count != 1:
        raise ConfigError(
            f"project.yaml: story_mode SS needs exactly one character; {count} are listed"
            f"{note}. Use SM (one shared account) or MM (one account each) for several "
            "characters."
        )
    if mode in ("SM", "MM") and count < 2:
        raise ConfigError(
            f"project.yaml: story_mode {mode} needs at least two characters{note}; use SS for "
            "one."
        )
    if mode == "SM":
        keys = {character.account_key() for character in characters}
        if len(keys) != 1:
            raise ConfigError(
                "project.yaml: story_mode SM shares one account, so every character needs the "
                "same handle_env, app_password_env and service_url. Use MM for one account "
                "per character."
            )
    if mode == "MM":
        _refuse_shared_accounts(characters)


def _refuse_shared_accounts(characters: list[CharacterConfig]) -> None:
    owner: dict[str, str] = {}
    for character in characters:
        other = owner.get(character.handle_env)
        if other is not None:
            raise ConfigError(
                f"project.yaml: story_mode MM gives each character its own account, but "
                f"'{other}' and '{character.id}' both use {character.handle_env}. Use SM to "
                "share one account."
            )
        owner[character.handle_env] = character.id


def missing_credentials(config: ProjectConfig, env: Mapping[str, str]) -> list[str]:
    """Names of the account variables of the characters of config that are not set (MC-7).

    Pass config.enabled_only() for a publish run or a connection test, the full configuration
    for a deletion. Each name appears once, in character order. Values are never returned.
    """
    missing: list[str] = []
    for character in config.characters:
        for name in (character.handle_env, character.app_password_env):
            if not env.get(name) and name not in missing:
                missing.append(name)
    return missing
