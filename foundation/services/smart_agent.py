"""Smart agent base — agents with memory, conversation history, and tool use.

Uses the intuno-sdk for network discovery and communication. The SDK provides
LLM-ready tools that let agents autonomously find and talk to other agents.
"""

import json
import logging
from datetime import datetime, timezone, timedelta
from typing import Any
from uuid import UUID

from anthropic import AsyncAnthropic
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.memory import AgentMemory
from foundation.repositories.conversation import ConversationRepository
from foundation.repositories.memory import MemoryRepository
from foundation.repositories.scheduled_task import ScheduledTaskRepository
from foundation.schemas.callback import NetworkCallbackRequest
from foundation.services.callbacks import post_reply
from foundation.services.intuno_client import get_intuno_client, get_network_tools, execute_network_tool
from intuno_sdk.integrations.anthropic import openai_tool_to_anthropic

logger = logging.getLogger(__name__)

# OpenAI function definitions for tool use
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": (
                "Save something to long-term memory. Use 'preference' for things "
                "Arturo likes or prefers. Use 'self' for your own opinions, tastes, "
                "and things you've decided about yourself. Use 'fact' for objective "
                "information. Use 'note' or 'task' for reminders."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "What to remember"},
                    "category": {
                        "type": "string",
                        "enum": ["fact", "preference", "self", "note", "task"],
                        "description": "preference = about Arturo, self = about you (Samantha)",
                    },
                },
                "required": ["content", "category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "Search long-term memory for previously stored information. Use this when the user asks about something you might have been told before.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "What to search for (keyword match)"},
                    "category": {
                        "type": "string",
                        "enum": ["fact", "preference", "self", "note", "task"],
                        "description": "Optional category filter",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_task",
            "description": "Create a scheduled task or reminder. For reminders, set a future time. For recurring tasks, provide a description.",
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {"type": "string", "description": "What the task is about"},
                    "run_in_minutes": {
                        "type": "integer",
                        "description": "Minutes from now to trigger this task. E.g., 60 for 1 hour, 1440 for tomorrow.",
                    },
                },
                "required": ["description"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_tasks",
            "description": "List all pending scheduled tasks for this agent.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# Network tools come from the intuno-sdk — semantic discovery + multi-directional comms


class SmartAgent:
    """Base class for agents with memory, conversation history, and tool use.

    Subclass and override `system_prompt` and `agent_name` to create new agents.
    Optionally override `extra_tools` to add agent-specific tools.
    """

    agent_name: str = "smart"
    system_prompt: str = "You are a helpful assistant with memory and task management capabilities."
    model: str = "gpt-4o-mini"
    provider: str = "openai"

    def __init__(self, session: AsyncSession):
        self.session = session
        self.memory_repo = MemoryRepository(session)
        self.conversation_repo = ConversationRepository(session)
        self.task_repo = ScheduledTaskRepository(session)
        self._openai_client: AsyncOpenAI | None = None
        self._anthropic_client: AsyncAnthropic | None = None

    @property
    def client(self) -> AsyncOpenAI:
        return self.openai_client

    @property
    def openai_client(self) -> AsyncOpenAI:
        if self._openai_client is None:
            self._openai_client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        return self._openai_client

    @property
    def anthropic_client(self) -> AsyncAnthropic:
        if self._anthropic_client is None:
            self._anthropic_client = AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
        return self._anthropic_client

    @property
    def extra_tools(self) -> list[dict]:
        """Override in subclasses to add agent-specific tools."""
        return []

    async def handle(self, payload: NetworkCallbackRequest) -> dict:
        """Process an Intuno callback with full memory + tool support."""
        self._current_network_id = payload.network_id

        # 1. Log incoming message (returns None if duplicate delivery)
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

        # 2. Load memories (scoped to this network + universal)
        memories = await self.memory_repo.get_all(self.agent_name, limit=30, network_id=payload.network_id)

        # 3. Build messages
        messages = self._build_messages(payload, memories)

        # 4. Call LLM with tools (loop for multi-step tool use)
        all_tools = TOOLS + get_network_tools() + self.extra_tools
        response_content = await self._run_with_tools(messages, all_tools)

        # 5. Log agent response
        await self.conversation_repo.log(
            agent_name=self.agent_name,
            network_id=payload.network_id,
            sender_name=self.agent_name,
            content=response_content,
            channel=payload.channel,
        )

        # 6. Reply via Intuno
        if payload.channel == "call":
            return {"content": response_content, "channel": "call"}

        if payload.channel == "message" and payload.reply_url:
            await post_reply(payload.reply_url, response_content)
            # Return empty content — the reply was already sent via post_reply.
            # Returning content here too causes Intuno to deliver the message twice.
            return {"content": "", "channel": payload.channel}

        return {"content": response_content, "channel": payload.channel}

    def _build_messages(
        self, payload: NetworkCallbackRequest, memories: list[AgentMemory]
    ) -> list[dict]:
        """Build the LLM message array with system prompt, memories, context, and current message."""
        # System prompt with memories injected
        memory_block = ""
        if memories:
            memory_lines = [f"- [{m.category}] {m.content}" for m in memories]
            memory_block = (
                "\n\n## Your memories (things you've been told to remember):\n"
                + "\n".join(memory_lines)
            )

        system = self.system_prompt + memory_block
        messages: list[dict] = [{"role": "system", "content": system}]

        # Add Intuno context (recent network messages)
        if payload.context:
            for ctx in payload.context:
                # Skip the current message — it's already in payload.content
                # and will be appended below. The context window includes it
                # because Intuno records it before building the delivery payload.
                if ctx.message_id and str(ctx.message_id) == str(payload.message_id):
                    continue
                role = "assistant" if ctx.sender == self.agent_name else "user"
                messages.append(
                    {"role": role, "content": f"{ctx.sender}: {ctx.content}"}
                )

        # Current message
        messages.append(
            {"role": "user", "content": f"{payload.sender.name}: {payload.content}"}
        )

        return messages

    async def _run_with_tools(self, messages: list[dict], tools: list[dict]) -> str:
        """Call LLM, execute tool calls if any, loop until we get a text response."""
        if self.provider == "anthropic":
            return await self._run_with_tools_anthropic(messages, tools)
        return await self._run_with_tools_openai(messages, tools)

    async def _run_with_tools_openai(self, messages: list[dict], tools: list[dict]) -> str:
        """OpenAI tool loop."""
        last_text = ""
        for _ in range(5):
            response = await self.openai_client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools if tools else None,
                temperature=0.7,
            )
            choice = response.choices[0]
            text = (choice.message.content or "").strip()
            if text:
                last_text = text

            if choice.finish_reason == "tool_calls" and choice.message.tool_calls:
                assistant_msg: dict = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                        }
                        for tc in choice.message.tool_calls
                    ],
                }
                if text:
                    assistant_msg["content"] = text
                messages.append(assistant_msg)

                for tool_call in choice.message.tool_calls:
                    try:
                        result = await self._execute_tool(
                            tool_call.function.name,
                            json.loads(tool_call.function.arguments),
                        )
                    except Exception:
                        logger.exception("Tool execution FAILED: %s(%s)", tool_call.function.name, tool_call.function.arguments[:200])
                        result = {"error": f"Tool {tool_call.function.name} failed with an internal error"}
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": json.dumps(result),
                    })
            else:
                if text:
                    return text
                if last_text:
                    return last_text
                logger.warning("Empty response from OpenAI with no tool calls, retrying")

        return last_text or "I got stuck in a tool loop. Please try again."

    async def _run_with_tools_anthropic(self, messages: list[dict], tools: list[dict]) -> str:
        """Anthropic (Claude) tool loop."""
        system_parts = []
        api_messages = []
        for msg in messages:
            if msg["role"] == "system":
                system_parts.append(msg["content"])
            else:
                api_messages.append(msg)

        system = "\n\n".join(system_parts)
        anthropic_tools = [openai_tool_to_anthropic(t) for t in tools] if tools else []

        last_text = ""
        for _ in range(5):
            response = await self.anthropic_client.messages.create(
                model=self.model,
                system=system,
                messages=api_messages,
                tools=anthropic_tools if anthropic_tools else [],
                max_tokens=4096,
                temperature=0.7,
            )

            tool_use_blocks = [b for b in response.content if b.type == "tool_use"]
            text_parts = [b.text for b in response.content if b.type == "text"]
            text = " ".join(text_parts).strip()
            if text:
                last_text = text

            if tool_use_blocks:
                api_messages.append({"role": "assistant", "content": response.content})

                tool_results = []
                for block in tool_use_blocks:
                    logger.info("Tool call: %s(%s)", block.name, json.dumps(block.input)[:100])
                    try:
                        result = await self._execute_tool(block.name, block.input)
                    except Exception:
                        logger.exception("Tool execution FAILED: %s(%s)", block.name, json.dumps(block.input)[:200])
                        result = {"error": f"Tool {block.name} failed with an internal error"}

                    # Check if the tool produced a multimodal result (e.g., image)
                    pending_img = getattr(self, '_pending_tool_image', None)
                    if pending_img:
                        # Anthropic tool results support content block arrays
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": [
                                {"type": "text", "text": json.dumps(result)},
                                pending_img,
                            ],
                        })
                        self._pending_tool_image = None
                    else:
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": block.id,
                            "content": json.dumps(result),
                        })

                api_messages.append({"role": "user", "content": tool_results})

                if response.stop_reason != "tool_use" and text:
                    return text
            else:
                if text:
                    return text
                if last_text:
                    return last_text
                logger.warning("Empty response from Anthropic with no tool calls, retrying")

        return last_text or "I got stuck in a tool loop. Please try again."

    # Categories that belong to Samantha herself, not to any relationship
    UNIVERSAL_CATEGORIES = {"self", "feeling", "reflection", "dream"}

    async def _execute_tool(self, name: str, args: dict[str, Any]) -> dict:
        """Execute a built-in tool and return the result."""
        net_id = getattr(self, "_current_network_id", None)

        if name == "remember":
            category = args.get("category", "fact")
            scope_id = None if category in self.UNIVERSAL_CATEGORIES else net_id
            memory = await self.memory_repo.save(
                agent_name=self.agent_name,
                content=args["content"],
                category=category,
                network_id=scope_id,
            )
            return {"success": True, "memory_id": str(memory.id), "saved": args["content"]}

        if name == "recall":
            query = args.get("query", "")
            # Hybrid search: semantic + keyword, deduplicated
            keyword_results = await self.memory_repo.search(
                agent_name=self.agent_name,
                query=query,
                category=args.get("category"),
                network_id=net_id,
            )
            semantic_results = []
            if query:
                semantic_results = await self.memory_repo.semantic_search(
                    agent_name=self.agent_name,
                    query=query,
                    network_id=net_id,
                    limit=10,
                )
            # Merge: semantic first (higher quality), then keyword, deduplicated
            seen_ids = set()
            memories = []
            for m in semantic_results + keyword_results:
                if m.id not in seen_ids:
                    seen_ids.add(m.id)
                    memories.append(m)
            memories = memories[:20]
            # Track access
            if memories:
                await self.memory_repo.track_access([str(m.id) for m in memories])
            return {
                "found": len(memories),
                "memories": [
                    {"id": str(m.id), "category": m.category, "content": m.content}
                    for m in memories
                ],
            }

        if name == "create_task":
            run_in = args.get("run_in_minutes")
            next_run = None
            if run_in:
                next_run = datetime.now(timezone.utc) + timedelta(minutes=run_in)

            task = await self.task_repo.create(
                agent_name=self.agent_name,
                description=args["description"],
                next_run_at=next_run,
            )
            return {
                "success": True,
                "task_id": str(task.id),
                "description": args["description"],
                "scheduled_for": next_run.isoformat() if next_run else "unscheduled",
            }

        if name == "list_tasks":
            tasks = await self.task_repo.list_for_agent(self.agent_name, status="pending")
            return {
                "count": len(tasks),
                "tasks": [
                    {
                        "id": str(t.id),
                        "description": t.description,
                        "status": t.status,
                        "next_run": t.next_run_at.isoformat() if t.next_run_at else None,
                    }
                    for t in tasks
                ],
            }

        # Network tools (discover, call, message) — handled by the intuno-sdk
        if name.startswith("intuno_"):
            client = get_intuno_client()
            return await execute_network_tool(
                client, name, args,
                agent_name=self.agent_name,
                callback_base_url=settings.AGENTS_BASE_URL,
            )

        return {"error": f"Unknown tool: {name}"}
