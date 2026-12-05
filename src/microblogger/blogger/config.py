"""Load project.yaml for the Blogger (design §6.2, BL-1, BL-25).

Checks the publishing origin (publish runs only) and the credential variables (publish runs and
--testconn). The values of the credentials are never read into a file or printed here.
"""

from collections.abc import Mapping
from datetime import datetime

from microblogger.common.errors import ConfigError
from microblogger.common.files import ProjectPaths, load_yaml
from microblogger.common.models import ProjectConfig
from microblogger.publishing.factory import missing_credentials, missing_message


def load_project_config(paths: ProjectPaths) -> ProjectConfig:
    return load_yaml(paths.project_config, ProjectConfig)


def require_origin(config: ProjectConfig) -> datetime:
    """Return the wall-clock time of the first post, which a publish run needs (a dry run not)."""
    origin = config.publishing.origin
    if origin is None:
        raise ConfigError(
            "project.yaml: publishing.origin is required for a publish run "
            "(the wall-clock time of the first post, for example 2026-12-10T08:00:00Z)"
        )
    return origin


def require_credentials(config: ProjectConfig, env: Mapping[str, str]) -> None:
    """A publish run or --testconn needs both credential variables set (BL-25)."""
    missing = missing_credentials(config, env)
    if missing:
        raise ConfigError(missing_message(missing))
