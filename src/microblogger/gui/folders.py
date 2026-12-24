"""The folder listing of the in-app folder browser (design §17.1): a browser cannot hand a real
folder path to the server, so the server lists folders itself."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Listing:
    folder: Path
    parent: Path | None
    subfolders: list[Path]
    has_project: bool


def list_folder(folder: str | Path) -> Listing:
    """The sub-folders of folder (hidden ones left out), sorted by name, case ignored."""
    path = Path(folder).expanduser().resolve()
    try:
        subfolders = sorted(
            (p for p in path.iterdir() if p.is_dir() and not p.name.startswith(".")),
            key=lambda p: p.name.lower(),
        )
    except OSError:
        subfolders = []
    parent = path.parent if path.parent != path else None
    return Listing(path, parent, subfolders, (path / "project.yaml").is_file())
