"""Creates the publisher for a project (design §7.3). Bluesky is the only platform in Phase 1.

Credentials are read from the environment (which includes .env, loaded by the CLI). The
project file holds only the names of the variables (BL-25).
"""

from collections.abc import Callable, Mapping
from typing import Any

from microblogger.common.errors import ConfigError
from microblogger.common.models import ProjectConfig
from microblogger.publishing.base import Publisher
from microblogger.publishing.bluesky import BlueskyPublisher


def missing_credentials(config: ProjectConfig, env: Mapping[str, str]) -> list[str]:
    """Names of the credential variables that are not set. Values are never returned."""
    names = (config.account.handle_env, config.account.app_password_env)
    return [name for name in names if not env.get(name)]


def missing_message(names: list[str]) -> str:
    return (
        "missing environment variables: "
        + ", ".join(names)
        + ". Set them in the environment or in .env (see bluesky_how.md)."
    )


def make_publisher(
    config: ProjectConfig,
    env: Mapping[str, str],
    client_factory: Callable[[str], Any] | None = None,
) -> Publisher:
    if config.platform != "bluesky":
        raise ConfigError(
            f"unsupported platform '{config.platform}'; Phase 1 supports only 'bluesky'"
        )
    missing = missing_credentials(config, env)
    if missing:
        raise ConfigError(missing_message(missing))
    return BlueskyPublisher(
        handle=env[config.account.handle_env],
        app_password=env[config.account.app_password_env],
        service_url=config.account.service_url,
        client_factory=client_factory,
    )
