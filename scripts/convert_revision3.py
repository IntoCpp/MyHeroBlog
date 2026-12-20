"""Convert a revision-3 project folder to the revision-4 format (one character, SS mode).

Revision 4 has no backward compatibility: mb-generate and mb-blog refuse the old files. This
one-off script converts a project so a running story can go on:

- generation-request.yaml + project.yaml (schema_version 1) -> one project.yaml (schema 2,
  story_mode SS, one character with the old account variables);
- chronicle.yaml -> schema 2 (story mode, characters list, a character on every entry;
  generator.last_part gets the offset where the last part starts);
- generation-progress.yaml -> each part record gets the offset where the part starts and its
  character.

publication-ledger.yaml, caches and usage files need no change. Comments in the YAML files are
not kept: compare with the backup and copy back the ones you want.

Nothing is written unless --write is given. With --write, the original files are first copied
to revision-3-backup/ in the project folder, and the new files are checked with the same
models as the tools before anything is written.

Usage (from the folder that contains pyproject.toml):
    uv run python scripts/convert_revision3.py PROJECT_DIR [--character-id ID] [--write]
"""

import argparse
import re
import shutil
import sys
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path
from typing import Any

import yaml

from microblogger.common.durations import format_duration, parse_duration
from microblogger.common.models import Chronicle, GenerationProgress, ProjectConfig
from microblogger.common.project import check_project

BACKUP = "revision-3-backup"
REQUEST = "generation-request.yaml"
PROJECT = "project.yaml"
CHRONICLE = "chronicle.yaml"
PROGRESS = "generation-progress.yaml"
PUBLISHING_KEYS = ("auto_continue", "continue_when_unpublished_below", "verbose")


def _read(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else None


def default_id(name: str) -> str:
    """A URL-safe id from a character name: "D'Artagnan" -> "dartagnan"."""
    return re.sub(r"[^a-z0-9_-]+", "", name.lower().replace(" ", "-")) or "character"


def convert_project(request: dict, project: dict, character_id: str) -> dict:
    character = request["character"]
    account = project.get("account") or {}
    entry = {
        "id": character_id,
        "name": character["name"],
        "identity": character.get("identity"),
        "perspective": character.get("perspective", "first_person"),
        "handle_env": account["handle_env"],
        "app_password_env": account["app_password_env"],
    }
    if account.get("service_url"):
        entry["service_url"] = account["service_url"]
    publishing = dict(project.get("publishing") or {})
    publishing.pop("max_lateness", None)  # removed in revision 3 already; ignored
    result: dict[str, Any] = {
        "schema_version": 2,
        "story_mode": "SS",
        "story": request["story"],
        "source": request["source"],
        "characters": [{k: v for k, v in entry.items() if v is not None}],
        "schedule": request["schedule"],
        "content": request["content"],
        "generation": request.get("generation") or {},
        "platform": project.get("platform", "bluesky"),
        "publishing": publishing,
    }
    for key in PUBLISHING_KEYS:
        if key in project:
            result[key] = project[key]
    return result


def convert_chronicle(chronicle: dict, character_id: str) -> dict:
    story = chronicle["story"]
    entries = [
        {"entry_id": e["entry_id"], "character": character_id, "kind": "post",
         **{k: v for k, v in e.items() if k != "entry_id"}}
        for e in chronicle["entries"]
    ]
    generator = dict(chronicle.get("generator") or {})
    last = generator.get("last_part")
    if isinstance(last, dict):
        first = last.get("first_entry")
        offsets = {e["entry_id"]: e["publish_after"] for e in entries}
        if first in offsets:
            generator["last_part"] = {"part": last["part"], "offset_base": offsets[first]}
        else:
            generator.pop("last_part")
    return {
        "schema_version": 2,
        "story": {"id": story["id"], "title": story["title"]},
        "story_mode": "SS",
        "characters": [{"id": character_id, "name": story["character_name"]}],
        "generated_at": chronicle["generated_at"],
        "content": chronicle["content"],
        "generator": generator or None,
        "entries": entries,
    }


def convert_progress(progress: dict, chronicle: dict | None, character_id: str) -> dict:
    """Each part starts at the offset of the first entry after entry_id_before."""
    entries = chronicle["entries"] if chronicle else []
    ids = [e["entry_id"] for e in entries]
    result = dict(progress)
    parts = []
    for record in progress.get("parts") or []:
        before = record.get("entry_id_before")
        start = ids.index(before) + 1 if before in ids else 0
        offset = (
            parse_duration(str(entries[start]["publish_after"]))
            if start < len(entries)
            else timedelta(0)
        )
        parts.append({**record, "offset_base": format_duration(offset),
                      "characters": [character_id]})
    result["parts"] = parts
    return result


def _dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)


def convert(project_dir: Path, character_id: str | None, write: bool) -> int:
    request = _read(project_dir / REQUEST)
    project = _read(project_dir / PROJECT)
    if project is not None and project.get("schema_version") == 2:
        print(f"{project_dir / PROJECT} is already in the revision-4 format; nothing to do.")
        return 0
    if request is None or project is None:
        print(f"error: {REQUEST} and {PROJECT} (revision 3) are both needed in {project_dir}")
        return 1
    cid = character_id or default_id(request["character"]["name"])
    chronicle = _read(project_dir / CHRONICLE)
    progress = _read(project_dir / PROGRESS)

    new_project = convert_project(request, project, cid)
    config = ProjectConfig.model_validate(new_project)
    check_project(config)
    outputs = {PROJECT: new_project}
    if chronicle is not None:
        outputs[CHRONICLE] = convert_chronicle(chronicle, cid)
        Chronicle.model_validate(outputs[CHRONICLE])
    if progress is not None:
        outputs[PROGRESS] = convert_progress(progress, chronicle, cid)
        GenerationProgress.model_validate(outputs[PROGRESS])

    print(f"character id: {cid}; files checked: {', '.join(outputs)}")
    if not write:
        print("Nothing written (no --write). The new project.yaml would be:\n")
        print(_dump(new_project))
        return 0

    backup = project_dir / BACKUP
    backup.mkdir(exist_ok=True)
    for name in (REQUEST, PROJECT, CHRONICLE, PROGRESS):
        if (project_dir / name).is_file():
            shutil.copy2(project_dir / name, backup / name)
    for name, data in outputs.items():
        (project_dir / name).write_text(_dump(data), encoding="utf-8")
    (project_dir / REQUEST).unlink()
    print(f"Converted. The original files are in {backup}. {REQUEST} was removed.")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert a revision-3 project to revision 4.")
    parser.add_argument("project_dir", type=Path)
    parser.add_argument("--character-id", help="id of the character (default: from the name)")
    parser.add_argument("--write", action="store_true", help="write the files (after a backup)")
    args = parser.parse_args(argv)
    try:
        return convert(args.project_dir, args.character_id, args.write)
    except (KeyError, ValueError) as exc:
        print(f"error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
