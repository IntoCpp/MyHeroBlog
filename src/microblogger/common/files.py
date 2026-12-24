"""Load, validate, and save the project files (design §4.2).

Writes go through a temporary file and os.replace, so a failed write never leaves a
half-written file (ERR-3, ERR-5).
"""

import os
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError
from pydantic_core import ErrorDetails

from microblogger.common.errors import FileMissingError, ValidationError

_VALUE_ERROR_PREFIX = "Value error, "


def error_location(error: ErrorDetails, default: str) -> str:
    """The dotted path of the field a validation error refers to, or default for the whole model."""
    return ".".join(str(part) for part in error["loc"]) or default


def error_message(error: ErrorDetails) -> str:
    """The message of a validation error, without the "Value error, " prefix Pydantic adds."""
    return error["msg"].removeprefix(_VALUE_ERROR_PREFIX)


def _describe(path: Path, error: PydanticValidationError) -> str:
    return "\n".join(
        f"{path.name}: field '{error_location(item, '(whole file)')}': {error_message(item)}"
        for item in error.errors()
    )


def read_text(path: Path) -> str:
    """The UTF-8 text of a file. Raises FileMissingError (ERR-2) or ValidationError."""
    path = Path(path)
    if not path.is_file():
        raise FileMissingError(f"required file not found: {path}")
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValidationError(f"{path.name}: cannot read as UTF-8 text: {exc}") from exc


def parse_yaml(text: str, name: str) -> object:
    """The data of a YAML text (an empty text gives {}). name is the file name for messages."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValidationError(f"{name}: invalid YAML: {exc}") from exc
    return {} if data is None else data


def validate_data[ModelT: BaseModel](data: object, model: type[ModelT], name: str) -> ModelT:
    """Validate parsed YAML data against a model. The ValidationError names the file and field."""
    try:
        return model.model_validate(data)
    except PydanticValidationError as exc:
        raise ValidationError(_describe(Path(name), exc)) from exc


def load_yaml[ModelT: BaseModel](path: Path, model: type[ModelT]) -> ModelT:
    """Read a YAML file and validate it against a model.

    Raises FileMissingError if the file does not exist (ERR-2) and ValidationError if it
    is not valid YAML or breaks a rule (ERR-1). The message names the file and the field.
    """
    path = Path(path)
    return validate_data(parse_yaml(read_text(path), path.name), model, path.name)


def write_text_atomic(path: Path, text: str) -> None:
    """Write text through a temporary file, then replace the target. The text is written as
    given: no newline translation, so a CRLF file stays CRLF."""
    path = Path(path)
    temp = path.with_name(path.name + ".tmp")
    try:
        with open(temp, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def save_yaml_atomic(path: Path, data: BaseModel) -> None:
    """Write a model to YAML through a temporary file, then replace the target."""
    path = Path(path)
    text = yaml.safe_dump(data.model_dump(mode="json"), sort_keys=False, allow_unicode=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


@dataclass(frozen=True)
class ProjectPaths:
    """Standard file names inside one project folder (requirements §4)."""

    root: Path
    chronicle: Path
    project_config: Path
    ledger: Path
    generator_log: Path
    blogger_log: Path
    progress: Path
    usage: Path


def resolve_project_paths(project_dir: str | Path) -> ProjectPaths:
    """Return the standard paths for a project folder. The folder itself must exist (ERR-2)."""
    root = Path(project_dir)
    if not root.is_dir():
        raise FileMissingError(f"project folder not found: {root}")
    return ProjectPaths(
        root=root,
        chronicle=root / "chronicle.yaml",
        project_config=root / "project.yaml",
        ledger=root / "publication-ledger.yaml",
        generator_log=root / "generator.log",
        blogger_log=root / "blogger.log",
        progress=root / "generation-progress.yaml",
        usage=root / "generation-usage.yaml",
    )


def part_cache_path(root: Path, part: int, stage_name: str, suffix: str = "") -> Path:
    """Cache file of one stage in one part, e.g. cache-part-001-chapter-analysis.yaml.

    suffix names a regeneration (design §16.4), e.g. "-regen-jim-v1".
    """
    stage = stage_name.replace("_", "-")
    return Path(root) / f"cache-part-{part:03d}-{stage}{suffix}.yaml"
