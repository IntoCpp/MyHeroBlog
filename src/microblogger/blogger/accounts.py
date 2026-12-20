"""One publisher per account, and the account of each character (design §16.5, MC-25).

In SS and SM mode every character uses the same account, so one publisher serves them all. In MM
mode each character has its own. Handles are read from the environment; they are not secret.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from microblogger.common.errors import ConfigError
from microblogger.common.models import CharacterConfig, ProjectConfig
from microblogger.common.project import missing_credentials
from microblogger.publishing.base import Publisher
from microblogger.publishing.factory import make_publisher, missing_message

PublisherFactory = Callable[[CharacterConfig], Publisher]


@dataclass
class Accounts:
    """character id -> publisher, and character id -> handle."""

    publishers: dict[str, Publisher]
    handles: dict[str, str]

    def publisher(self, character_id: str) -> Publisher:
        return self.publishers[character_id]

    def groups(self) -> list[tuple[Publisher, list[str]]]:
        """Each distinct publisher (account) with the characters that use it, in list order."""
        groups: list[tuple[Publisher, list[str]]] = []
        for character_id, publisher in self.publishers.items():
            for existing, ids in groups:
                if existing is publisher:
                    ids.append(character_id)
                    break
            else:
                groups.append((publisher, [character_id]))
        return groups


def require_all_credentials(config: ProjectConfig, env: Mapping[str, str]) -> None:
    """Every listed character's account variables must be set (MC-7, BL-25)."""
    missing = missing_credentials(config, env)
    if missing:
        raise ConfigError(missing_message(missing))


def handles_of(config: ProjectConfig, env: Mapping[str, str]) -> dict[str, str]:
    """character id -> handle, for the characters whose handle variable is set."""
    return {
        character.id: env[character.handle_env]
        for character in config.characters
        if env.get(character.handle_env)
    }


def build_accounts(
    config: ProjectConfig,
    env: Mapping[str, str],
    factory: PublisherFactory | None = None,
) -> Accounts:
    """One publisher per account. factory builds the publisher of a character's account."""
    if factory is None:
        def factory(character: CharacterConfig) -> Publisher:
            return make_publisher(config.platform, character, env)

    by_key: dict[tuple[str, str, str], Publisher] = {}
    publishers: dict[str, Publisher] = {}
    for character in config.characters:
        key = character.account_key()
        if key not in by_key:
            by_key[key] = factory(character)
        publishers[character.id] = by_key[key]
    return Accounts(publishers=publishers, handles=handles_of(config, env))


def single_publisher_accounts(
    config: ProjectConfig, env: Mapping[str, str], publisher: Publisher
) -> Accounts:
    """Every character on one given publisher (tests, and the dry run)."""
    return Accounts(
        publishers={character.id: publisher for character in config.characters},
        handles=handles_of(config, env),
    )
