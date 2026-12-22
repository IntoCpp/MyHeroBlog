"""Creates the publisher of one account (design §7.3). Bluesky is the only platform.

Credentials are read from the environment (which includes .env, loaded by the CLI). The
project file holds only the names of the variables (BL-25).
"""

from collections.abc import Callable, Mapping
from typing import Any

from microblogger.common.errors import ConfigError
from microblogger.common.models import CharacterConfig
from microblogger.publishing.base import Publisher
from microblogger.publishing.bluesky import BlueskyPublisher


def missing_message(names: list[str]) -> str:
    return (
        "missing environment variables: "
        + ", ".join(names)
        + ". Set them in the environment or in .env (see docs/bluesky_how.md)."
    )


def make_publisher(
    platform: str,
    character: CharacterConfig,
    env: Mapping[str, str],
    client_factory: Callable[[str], Any] | None = None,
) -> Publisher:
    """The publisher of the account that a character uses."""
    if platform != "bluesky":
        raise ConfigError(f"unsupported platform '{platform}'; Phase 1 supports only 'bluesky'")
    missing = [
        name for name in (character.handle_env, character.app_password_env) if not env.get(name)
    ]
    if missing:
        raise ConfigError(missing_message(missing))
    return BlueskyPublisher(
        handle=env[character.handle_env],
        app_password=env[character.app_password_env],
        service_url=character.service_url,
        client_factory=client_factory,
    )
