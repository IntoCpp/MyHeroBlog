"""Build the Story Chronicle data from the Generation Request and the stage-3 output (design §5.7).

The request supplies the story identity and content limits, so the AI output cannot change them.
"""

from datetime import datetime
from typing import Any

from microblogger.common.models import GenerationRequest
from microblogger.generator.stages import BlogGeneration


def build_chronicle_data(
    request: GenerationRequest, blog: BlogGeneration, generated_at: datetime
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "story": {
            "id": request.story.id,
            "title": request.story.title,
            "character_name": request.character.name,
        },
        "generated_at": generated_at,
        "content": {
            "language": request.content.language,
            "max_post_length": request.content.max_post_length,
        },
        "generator": {"notes": blog.generator_notes},
        "entries": blog.entries,
    }
