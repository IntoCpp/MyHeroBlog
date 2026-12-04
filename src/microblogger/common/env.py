"""Load the local .env file (design §10).

Variables already set in the environment win over .env, so a value exported in the shell
or the Windows user settings is never replaced by the file.
"""

from pathlib import Path

from dotenv import load_dotenv

DEFAULT_ENV_FILE = ".env"


def load_dotenv_file(path: str | Path | None = None) -> bool:
    """Load a .env file. With no path, use .env in the working directory.

    Returns False when the file does not exist; a missing .env is not an error.
    """
    env_path = Path(path) if path is not None else Path.cwd() / DEFAULT_ENV_FILE
    if not env_path.is_file():
        return False
    load_dotenv(env_path, override=False)
    return True
