"""Load project.yaml for the Blogger (design §6.2, BL-1).

Only the publishing origin is checked here. Credentials are checked in Phase 4.
"""

from microblogger.common.errors import ConfigError
from microblogger.common.files import ProjectPaths, load_yaml
from microblogger.common.models import ProjectConfig


def load_project_config(paths: ProjectPaths) -> ProjectConfig:
    return load_yaml(paths.project_config, ProjectConfig)


def require_origin(config: ProjectConfig) -> None:
    """A publish run needs the wall-clock time of the first post. A dry run does not."""
    if config.publishing.origin is None:
        raise ConfigError(
            "project.yaml: publishing.origin is required for a publish run "
            "(the wall-clock time of the first post, for example 2026-12-10T08:00:00Z)"
        )
