"""Publishing checks for the Blogger (design §6.2, BL-1). project.yaml is read by
common/project.py (load_project); the credential check is in blogger/accounts.py.
"""

from datetime import datetime

from microblogger.common.errors import ConfigError
from microblogger.common.models import ProjectConfig


def require_origin(config: ProjectConfig) -> datetime:
    """Return the wall-clock time of the first post, which a publish run needs (a dry run not)."""
    origin = config.publishing.origin
    if origin is None:
        raise ConfigError(
            "project.yaml: publishing.origin is required for a publish run "
            "(the wall-clock time of the first post, for example 2026-12-10T08:00:00Z)"
        )
    return origin
