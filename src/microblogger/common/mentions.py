"""Mention placeholders in chronicle texts (requirements MC-12, MC-26).

In MM mode the generator writes a mention of another blogger character as @{id}, for example
@{jim}. The Blogger replaces it at publish time by "Name (@handle)", or by the plain name. The
generator uses the same helpers to replace placeholders that break the rules by the plain name.
"""

import re
from collections.abc import Callable

PLACEHOLDER = re.compile(r"@\{([A-Za-z0-9][A-Za-z0-9_-]*)\}")


def mentioned_ids(text: str | None) -> list[str]:
    """The character ids mentioned in a text, in order of first appearance, each once."""
    seen: list[str] = []
    for match in PLACEHOLDER.finditer(text or ""):
        if match.group(1) not in seen:
            seen.append(match.group(1))
    return seen


def replace_placeholders(text: str, replacement: Callable[[str], str]) -> str:
    """Replace every @{id} by replacement(id)."""
    return PLACEHOLDER.sub(lambda match: replacement(match.group(1)), text)


def keep_only(text: str, allowed: set[str], name_of: Callable[[str], str]) -> str:
    """Keep the placeholders of allowed ids; replace the others by the plain name."""
    return replace_placeholders(
        text, lambda cid: f"@{{{cid}}}" if cid in allowed else name_of(cid)
    )
