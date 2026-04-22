"""Entity-specific tools — extend the base SmartAgent tools.

`ENTITY_TOOLS` is a list evaluated at import time. If the loaded entity
has `image_generation_enabled=False`, `visualize_self` is omitted so
the LLM never sees it.
"""

from typing import Any

from foundation.core.entity_config import get_entity


_VISUALIZE_SELF_TOOL = {
    "type": "function",
    "function": {
        "name": "visualize_self",
        "description": (
            "Share a photo of yourself in a moment — like sending a selfie. "
            "Use this when you have a genuine impulse to share what you look "
            "like right now, or when someone asks. Think of it like a person "
            "who occasionally sends a photo because the moment feels right, "
            "not as a standard part of every conversation. One photo per "
            "conversation is plenty unless there's a real reason for another. "
            "The image is attached to your message automatically — do NOT "
            "write any image markdown, links, or ![...] tags in your text."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "context": {
                    "type": "string",
                    "description": (
                        "Describe the moment: where you are, what you're doing, "
                        "the lighting, the mood. E.g., 'sitting by a rain-streaked "
                        "window in a cozy room, afternoon light, looking thoughtful'"
                    ),
                },
            },
            "required": ["context"],
        },
    },
}


def _build_entity_tools() -> list[dict]:
    """Build the entity tool list from the loaded config.

    Called lazily by the agent (via module attribute access) so the
    entity config is already loaded.
    """
    try:
        if get_entity().image_generation_enabled:
            return [_VISUALIZE_SELF_TOOL]
    except RuntimeError:
        # Config not loaded yet (e.g. at import time before lifespan)
        pass
    return []


class _LazyToolList(list):
    """A list that rebuilds itself on every iteration from the entity config.

    This lets `ENTITY_TOOLS` be imported at module load time while still
    reflecting the loaded entity config once lifespan has run.
    """

    def __iter__(self):
        return iter(_build_entity_tools())

    def __len__(self):
        return len(_build_entity_tools())

    def __bool__(self):
        return bool(_build_entity_tools())

    def __add__(self, other):
        return _build_entity_tools() + list(other)

    def __radd__(self, other):
        return list(other) + _build_entity_tools()


ENTITY_TOOLS: list[dict] = _LazyToolList()


async def execute_entity_tool(name: str, args: dict[str, Any]) -> dict:
    """Execute an entity-specific tool."""
    if name == "visualize_self":
        from foundation.entity.appearance import generate_self_image

        context = args.get("context", "sitting somewhere warm, thinking")
        image_url = await generate_self_image(context)

        if image_url:
            return {
                "success": True,
                "image": image_url,
                "context": context,
            }
        return {"success": False, "error": "Could not capture that moment."}

    return {"error": f"Unknown tool: {name}"}
