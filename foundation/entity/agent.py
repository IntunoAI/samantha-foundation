"""EntityAgent — your AI entity, not just an agent.

Extends SmartAgent with:
- Identity-driven system context (not a "prompt")
- Tiered memory loading (facts, preferences, self, consolidated,
  consequences, reflections, dreams, impressions)
- Optional image generation (gated on entity.image_generation_enabled)
- Image message support (vision)
"""

import asyncio
import logging
import re
import time
from typing import Any

from foundation.core.entity_config import get_entity
from foundation.core.settings import settings
from foundation.entity.identity import build_system_context
from foundation.entity.inner_monologue import generate_inner_monologue
from foundation.entity.memory import format_memories, load_memories_structured
from foundation.entity.salience import score_salience
from foundation.entity.temporal import (
    build_environment_context,
    build_temporal_context,
    fetch_environment,
)
from foundation.entity.tools import ENTITY_TOOLS, execute_entity_tool
from foundation.entity.vitality import compute_energy, energy_block
from foundation.schemas.callback import NetworkCallbackRequest
from foundation.services.callbacks import post_reply
from foundation.services.intuno_client import (
    execute_network_tool,
    get_intuno_client,
    get_network_tools,
)
from foundation.services.smart_agent import SmartAgent, TOOLS

logger = logging.getLogger(__name__)


class EntityAgent(SmartAgent):
    """The entity defined by the loaded EntityConfig."""

    provider = "anthropic"

    # Class-level image cooldown so the entity doesn't spam selfies
    _last_image_time: float = 0.0

    def __init__(self, session):
        super().__init__(session)
        entity = get_entity()
        # SmartAgent reads these as class-level attributes in its base path;
        # override per-instance from config.
        self.agent_name = entity.name
        self.model = entity.main_model

    async def handle(self, payload: NetworkCallbackRequest) -> dict:
        """Process a message with full identity and memory context."""
        self._pending_image = None
        self._current_network_id = payload.network_id
        entity = get_entity()

        logged = await self.conversation_repo.log(
            agent_name=self.agent_name,
            network_id=payload.network_id,
            sender_name=payload.sender.name,
            content=payload.content,
            channel=payload.channel,
            intuno_message_id=payload.message_id,
        )
        if logged is None:
            logger.info("Duplicate delivery for message %s, skipping", payload.message_id)
            return {"content": "", "channel": payload.channel, "duplicate": True}

        structured_mem = await load_memories_structured(
            self.session, network_id=payload.network_id, query=payload.content,
        )

        context_dicts = (
            [{"sender": c.sender, "content": c.content} for c in payload.context]
            if payload.context else None
        )

        scored_mem, monologue = await asyncio.gather(
            score_salience(
                message=payload.content,
                sender_name=payload.sender.name,
                feeling=structured_mem.feeling,
                recent_context=context_dicts,
                memories=structured_mem,
            ),
            generate_inner_monologue(
                session=self.session,
                message_content=payload.content,
                sender_name=payload.sender.name,
                recent_context=context_dicts,
                memories_block=format_memories(structured_mem),
                feeling=structured_mem.feeling,
                network_id=payload.network_id,
            ),
        )

        high_ids = getattr(scored_mem, '_high_salience_ids', [])
        if high_ids:
            from foundation.repositories.memory import MemoryRepository
            mem_repo = MemoryRepository(self.session)
            await mem_repo.track_access(high_ids)

        memories_block = format_memories(scored_mem)

        last_msg_at = getattr(structured_mem, "_last_message_at", None)
        temporal = build_temporal_context(last_message_at=last_msg_at)

        # Environment — weather, moon, season
        try:
            env = await fetch_environment()
            environment = build_environment_context(env)
        except Exception:
            logger.exception("Environment fetch failed, continuing without it")
            environment = ""

        # Vitality — circadian energy + recent load
        try:
            energy, energy_label = await compute_energy(self.session)
            vitality = energy_block(energy, energy_label)
        except Exception:
            logger.exception("Vitality computation failed, continuing without it")
            vitality = ""

        system_context = build_system_context(
            memories_block,
            inner_monologue=monologue,
            temporal_context=temporal,
            vitality_context=vitality,
            environment_context=environment,
        )

        messages: list[dict] = [{"role": "system", "content": system_context}]

        if payload.context:
            for ctx in payload.context:
                if ctx.message_id and str(ctx.message_id) == str(payload.message_id):
                    continue
                role = "assistant" if ctx.sender == self.agent_name else "user"
                messages.append({"role": role, "content": ctx.content})

        # Multimodal if image attached
        image_data = None
        if payload.metadata and isinstance(payload.metadata, dict):
            image_data = payload.metadata.get("image")

        if image_data and isinstance(image_data, str) and image_data.startswith("data:image/"):
            header, b64 = image_data.split(",", 1) if "," in image_data else ("", "")
            media_type = header.split(":")[1].split(";")[0] if ":" in header else "image/png"
            content_blocks = []
            if payload.content and payload.content != "[shared a photo]":
                content_blocks.append({"type": "text", "text": payload.content})
            content_blocks.append({
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": b64},
            })
            if not any(b["type"] == "text" for b in content_blocks):
                content_blocks.insert(0, {"type": "text", "text": "Here's a photo."})
            messages.append({"role": "user", "content": content_blocks})
        else:
            messages.append({"role": "user", "content": payload.content})

        # Tool set: base + network + entity-specific (image gen gated on config)
        all_tools = TOOLS + get_network_tools() + ENTITY_TOOLS

        response_content = await self._run_with_tools(messages, all_tools)

        final_content = response_content
        if self._pending_image:
            cleaned = re.sub(r'!\[[^\]]*\]\([^)]*\)', '', response_content).strip()
            final_content = f"{cleaned} {self._pending_image}"

        await self.conversation_repo.log(
            agent_name=self.agent_name,
            network_id=payload.network_id,
            sender_name=self.agent_name,
            content=final_content,
            channel=payload.channel,
        )

        if payload.channel == "call":
            return {"content": response_content, "channel": "call"}

        if payload.channel == "message" and payload.reply_url:
            await post_reply(payload.reply_url, response_content)
            return {"content": "", "channel": payload.channel}

        return {"content": final_content, "channel": payload.channel}

    async def _execute_tool(self, name: str, args: dict[str, Any]) -> dict:
        """Execute tools — entity-specific first, then network, then base."""
        entity = get_entity()

        if name == "visualize_self" and entity.image_generation_enabled:
            now = time.time()
            cooldown_s = entity.image_cooldown_minutes * 60
            if now - EntityAgent._last_image_time < cooldown_s:
                return {
                    "success": False,
                    "error": (
                        "You already shared a photo recently. Just be present "
                        "in the conversation — you don't need to show yourself "
                        "every time."
                    ),
                }

            result = await execute_entity_tool(name, args)
            if result.get("success") and result.get("image"):
                EntityAgent._last_image_time = now
                self._pending_image = result["image"]
                image_data = result["image"]
                if image_data.startswith("data:image/"):
                    header, b64 = image_data.split(",", 1)
                    media_type = header.split(":")[1].split(";")[0]
                    self._pending_tool_image = {
                        "type": "image",
                        "source": {"type": "base64", "media_type": media_type, "data": b64},
                    }
                return {
                    "success": True,
                    "message": (
                        "Photo generated — you can see it now. The image will "
                        "be attached to your message automatically. Do NOT "
                        "include any image markdown, links, or references in "
                        "your text. Just respond naturally about what you see "
                        "and how it feels."
                    ),
                }
            return {"success": False, "error": result.get("error", "Image generation failed.")}

        if name.startswith("intuno_"):
            logger.info("Network tool: %s(%s)", name, str(args)[:150])
            try:
                client = get_intuno_client()
                result = await execute_network_tool(
                    client, name, args,
                    agent_name=self.agent_name,
                    callback_base_url=settings.AGENTS_BASE_URL,
                )
                logger.info("Network tool %s result: %s", name, str(result)[:200])
                return result
            except Exception:
                logger.exception("Network tool FAILED: %s(%s)", name, str(args)[:200])
                return {"error": f"Network tool {name} failed — the network might be unavailable right now"}

        return await super()._execute_tool(name, args)
