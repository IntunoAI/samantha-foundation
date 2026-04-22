"""Lightweight chat UI — creates networks on demand.

No hardcoded network IDs. When you open the chat, it finds or creates
a private network between you and the selected agent. Everything else
is lazy.
"""

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.entity_config import get_entity
from foundation.core.settings import settings
from foundation.database import get_db
from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory
from foundation.services.intuno_client import get_intuno_client

router = APIRouter(prefix="/chat", tags=["Chat"])
security = HTTPBasic()

# In-memory cache: (user, agent) -> (net_id, user_pid, agent_pid)
_network_cache: dict[tuple[str, str], tuple[str, str, str]] = {}


def _verify_credentials(credentials: HTTPBasicCredentials = Depends(security)) -> str:
    if not settings.CHAT_PASSWORD:
        raise HTTPException(status_code=503, detail="Chat not configured (CHAT_PASSWORD not set)")
    correct_user = secrets.compare_digest(credentials.username, settings.CHAT_USERNAME)
    correct_pass = secrets.compare_digest(credentials.password, settings.CHAT_PASSWORD)
    if not (correct_user and correct_pass):
        raise HTTPException(status_code=401, detail="Invalid credentials", headers={"WWW-Authenticate": "Basic"})
    return credentials.username


async def _get_or_create_network(user_name: str, agent_name: str) -> tuple[str, str, str]:
    """Get or create a private network via the SDK, with in-memory caching."""
    key = (user_name, agent_name)
    if key not in _network_cache:
        client = get_intuno_client()
        # Look up the agent's registry ID so the participant gets linked,
        # which enables invocation logging on the Intuno side.
        target_agent_id = None
        try:
            agents = await client.discover(agent_name, limit=5)
            for a in agents:
                if a.name == agent_name and a.is_active:
                    target_agent_id = str(a.id)
                    break
        except Exception:
            pass  # Proceed without — network still works, just no invocation logs
        result = await client.ensure_network(
            caller_name=user_name,
            target_name=agent_name,
            caller_type="persona",
            target_agent_id=target_agent_id,
            callback_base_url=settings.AGENTS_BASE_URL,
        )
        _network_cache[key] = result
    return _network_cache[key]


# ── API endpoints ───────────────────────────────────────────────────


@router.get("/api/agents")
async def list_available_agents(
    _: str = Depends(_verify_credentials),
) -> JSONResponse:
    """List agents registered on Intuno that can be chatted with."""
    client = get_intuno_client()
    agents = await client.discover("", limit=50)
    result = [
        {"id": a.id, "name": a.name, "description": a.description}
        for a in agents
        if a.is_active
    ]
    return JSONResponse(result)


@router.get("/api/messages")
async def get_messages(
    agent: str | None = None,
    limit: int = 100,
    user: str = Depends(_verify_credentials),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Fetch messages from local DB — the entity owns its data."""
    agent = agent or get_entity().name
    network_id, _, _ = await _get_or_create_network(user, agent)
    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.agent_name == agent,
            ConversationMessage.network_id == network_id,
        )
        .order_by(ConversationMessage.created_at.desc())
        .limit(limit)
    )
    messages = list(reversed(result.scalars().all()))
    return JSONResponse([
        {
            "id": str(m.id),
            "network_id": str(m.network_id),
            "sender_participant_id": get_entity().display_name if m.sender_name == get_entity().name else m.sender_name,
            "content": m.content,
            "channel": m.channel,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in messages
    ])


@router.post("/api/send")
async def send_message(
    request: Request,
    user: str = Depends(_verify_credentials),
) -> JSONResponse:
    """Send a message — transport via Intuno, agent logs on callback."""
    body = await request.json()
    content = body.get("content", "").strip()
    agent_name = body.get("agent") or get_entity().name
    image = body.get("image")  # Optional base64 image data

    if not content and not image:
        raise HTTPException(status_code=400, detail="Content or image is required")

    if not content:
        content = "[shared a photo]"

    network_id, user_pid, agent_pid = await _get_or_create_network(user, agent_name)

    # Pass image through metadata so it doesn't pollute the text content
    metadata = None
    if image:
        metadata = {"image": image}

    client = get_intuno_client()
    result = await client.network_send(
        network_id=network_id,
        sender_participant_id=user_pid,
        recipient_participant_id=agent_pid,
        content=content,
        metadata=metadata,
    )
    return JSONResponse({"status": "sent"}, status_code=201)


@router.get("/api/participants")
async def get_participants(
    agent: str | None = None,
    user: str = Depends(_verify_credentials),
) -> JSONResponse:
    """List participants in the private network."""
    agent = agent or get_entity().name
    network_id, _, _ = await _get_or_create_network(user, agent)
    client = get_intuno_client()
    participants = await client.list_participants(network_id)
    return JSONResponse([p.model_dump() for p in participants])


@router.get("/api/network-info")
async def get_network_info(
    user: str = Depends(_verify_credentials),
) -> JSONResponse:
    """Return all networks involving this user and their participants."""
    client = get_intuno_client()
    all_networks = await client.list_networks(limit=100)

    result = []
    for net in all_networks:
        if net.status != "active":
            continue
        participants = await client.list_participants(net.id)
        active = [p for p in participants if p.status == "active"]
        names = [p.name for p in active]

        # Determine network category
        has_user = user in names
        has_assistant = get_entity().name in names
        if not has_user and not has_assistant:
            continue

        if has_user and has_assistant and len(active) == 2:
            category = "conversation"
        elif has_user and not has_assistant:
            category = "direct"
        elif has_assistant and not has_user:
            category = "agent-channel"
        else:
            category = "group"

        result.append({
            "id": net.id,
            "name": net.name,
            "topology": net.topology_type,
            "category": category,
            "participants": [
                {"id": p.id, "name": p.name, "type": p.participant_type}
                for p in active
            ],
            "created_at": net.created_at,
        })

    return JSONResponse(result)


@router.get("/api/memories")
async def get_memories(
    category: str | None = None,
    limit: int = 200,
    _: str = Depends(_verify_credentials),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """The entity's inner world — memories, reflections, preferences."""
    stmt = (
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name)
    )
    if category:
        stmt = stmt.where(AgentMemory.category == category)
    stmt = stmt.order_by(AgentMemory.created_at.desc()).limit(limit)

    result = await session.execute(stmt)
    memories = list(result.scalars().all())
    return JSONResponse([
        {
            "id": str(m.id),
            "category": m.category,
            "content": m.content,
            "metadata": m.metadata_ if m.metadata_ else None,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in memories
    ])


@router.delete("/api/memories/{memory_id}")
async def delete_memory(
    memory_id: str,
    _: str = Depends(_verify_credentials),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Delete a specific memory."""
    from uuid import UUID
    from sqlalchemy import delete as sql_delete
    result = await session.execute(
        sql_delete(AgentMemory).where(AgentMemory.id == UUID(memory_id))
    )
    await session.commit()
    if result.rowcount > 0:
        return JSONResponse({"deleted": True})
    raise HTTPException(status_code=404, detail="Memory not found")


@router.delete("/api/messages/{message_id}")
async def delete_message(
    message_id: str,
    _: str = Depends(_verify_credentials),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Delete a specific message."""
    from uuid import UUID
    from sqlalchemy import delete as sql_delete
    result = await session.execute(
        sql_delete(ConversationMessage).where(ConversationMessage.id == UUID(message_id))
    )
    await session.commit()
    if result.rowcount > 0:
        return JSONResponse({"deleted": True})
    raise HTTPException(status_code=404, detail="Message not found")


@router.get("/api/media")
async def get_media(
    limit: int = 50,
    user: str = Depends(_verify_credentials),
    session: AsyncSession = Depends(get_db),
) -> JSONResponse:
    """Messages containing generated images."""
    result = await session.execute(
        select(ConversationMessage)
        .where(
            ConversationMessage.agent_name == get_entity().name,
            ConversationMessage.content.contains("data:image/"),
        )
        .order_by(ConversationMessage.created_at.desc())
        .limit(limit)
    )
    messages = list(result.scalars().all())
    return JSONResponse([
        {
            "id": str(m.id),
            "sender": m.sender_name,
            "content": m.content,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in messages
    ])


# ── HTML Chat UI ────────────────────────────────────────────────────


@router.get("", response_class=HTMLResponse)
async def chat_ui(_: str = Depends(_verify_credentials)) -> HTMLResponse:
    entity = get_entity()
    html = (
        CHAT_HTML
        .replace("{{entity_display_name}}", entity.display_name)
        .replace("{{entity_name}}", entity.name)
        .replace("{{primary_user_name}}", entity.primary_user_name)
    )
    return HTMLResponse(html)


CHAT_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>{{entity_display_name}}</title>
<style>
:root {
  --bg: #0c0a09;
  --surface: #1c1917;
  --surface2: #292524;
  --border: #44403c;
  --text: #fafaf9;
  --text2: #a8a29e;
  --text3: #78716c;
  --accent: #d97706;
  --accent2: #b45309;
  --accent-glow: #f59e0b;
}
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif; background: var(--bg); color: var(--text); height: 100dvh; display: flex; flex-direction: column; }

/* Entity — abstract geometric shape */
.orb {
  position: relative;
  flex-shrink: 0;
  filter: drop-shadow(0 0 12px rgba(245,158,11,0.3));
  animation: entity-breathe 4s ease-in-out infinite;
}
.orb-sm { width: 28px; height: 28px; }
.orb-lg { width: 80px; height: 80px; }
.orb-xs { width: 16px; height: 16px; }

/* Three overlapping geometric layers */
.orb::before, .orb::after, .orb .core {
  content: '';
  position: absolute;
  inset: 0;
}
.orb::before {
  background: linear-gradient(135deg, #fde68a, #d97706);
  clip-path: polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%);
  animation: entity-spin 12s linear infinite;
  opacity: 0.7;
}
.orb::after {
  background: linear-gradient(225deg, #f59e0b, #92400e);
  clip-path: polygon(50% 5%, 88% 28%, 88% 72%, 50% 95%, 12% 72%, 12% 28%);
  animation: entity-spin-rev 8s linear infinite;
  opacity: 0.6;
}
.orb .core {
  background: radial-gradient(circle at 40% 35%, #fde68a 0%, #f59e0b 40%, #b45309 80%);
  clip-path: polygon(50% 8%, 85% 30%, 85% 70%, 50% 92%, 15% 70%, 15% 30%);
  animation: entity-morph 6s ease-in-out infinite;
  z-index: 1;
}

@keyframes entity-breathe {
  0%, 100% { transform: scale(1); filter: drop-shadow(0 0 12px rgba(245,158,11,0.3)); }
  50% { transform: scale(1.06); filter: drop-shadow(0 0 20px rgba(245,158,11,0.45)); }
}
@keyframes entity-spin { to { transform: rotate(360deg); } }
@keyframes entity-spin-rev { to { transform: rotate(-360deg); } }
@keyframes entity-morph {
  0%, 100% { clip-path: polygon(50% 8%, 85% 30%, 85% 70%, 50% 92%, 15% 70%, 15% 30%); opacity: 0.9; }
  33% { clip-path: polygon(50% 2%, 90% 25%, 82% 75%, 50% 98%, 18% 75%, 10% 25%); opacity: 1; }
  66% { clip-path: polygon(50% 10%, 80% 32%, 90% 68%, 50% 88%, 10% 68%, 20% 32%); opacity: 0.85; }
}

.orb.thinking { animation: entity-think 1.5s ease-in-out infinite; }
.orb.thinking::before { animation: entity-spin 3s linear infinite; }
.orb.thinking::after { animation: entity-spin-rev 2s linear infinite; }
@keyframes entity-think {
  0%, 100% { transform: scale(1); filter: drop-shadow(0 0 16px rgba(245,158,11,0.5)); }
  50% { transform: scale(1.12); filter: drop-shadow(0 0 28px rgba(245,158,11,0.7)); }
}

/* Header */
header { padding: 14px 20px; background: linear-gradient(to bottom, var(--surface), var(--bg)); border-bottom: 1px solid var(--border); display: flex; align-items: center; justify-content: space-between; flex-shrink: 0; }
header .left { display: flex; align-items: center; gap: 12px; }
.header-identity { display: flex; flex-direction: column; gap: 1px; }
.header-name { font-size: 15px; font-weight: 600; letter-spacing: -0.3px; color: var(--text); }
.header-status { font-size: 11px; color: var(--text3); letter-spacing: 0.2px; transition: color 0.3s; }
.header-btn { background: var(--surface2); border: 1px solid var(--border); color: var(--text2); border-radius: 8px; padding: 5px 10px; font-size: 12px; cursor: pointer; display: flex; align-items: center; gap: 5px; }
.header-btn:hover { border-color: var(--text3); color: var(--text); }
.header-btn .dot { width: 6px; height: 6px; border-radius: 50%; background: #22c55e; }

/* Network panel */
#panel-overlay { display: none; position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(4px); z-index: 10; }
#network-panel { position: fixed; top: 0; right: -340px; width: 320px; max-width: 85vw; height: 100dvh; background: var(--surface); border-left: 1px solid var(--border); z-index: 11; transition: right 0.25s ease; overflow-y: auto; }
#network-panel.open { right: 0; }
#panel-overlay.open { display: block; }
.panel-header { padding: 16px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
.panel-header h2 { font-size: 14px; font-weight: 600; }
.panel-close { background: none; border: none; color: var(--text3); font-size: 20px; cursor: pointer; padding: 4px; }
.panel-close:hover { color: var(--text); }
.net-card { padding: 14px 16px; border-bottom: 1px solid var(--border); }
.net-card .net-name { font-size: 12px; font-weight: 600; color: var(--text); margin-bottom: 6px; display: flex; align-items: center; gap: 6px; }
.net-card .net-name .topo { font-size: 10px; color: var(--text3); background: var(--surface2); padding: 1px 6px; border-radius: 100px; font-weight: 400; }
.net-card .net-time { font-size: 10px; color: var(--text3); margin-bottom: 8px; }
.net-card .participants { display: flex; flex-wrap: wrap; gap: 4px; }
.net-card .participant { font-size: 11px; padding: 2px 8px; border-radius: 100px; border: 1px solid var(--border); color: var(--text2); }
.net-card .participant.agent { border-color: rgba(217,119,6,0.3); color: #fbbf24; }
.net-card .participant.persona { border-color: #1e3a2a; color: #86efac; }
.panel-section { padding: 12px 16px; }
.panel-section h3 { font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text3); margin-bottom: 8px; }
.panel-stat { display: flex; justify-content: space-between; font-size: 12px; color: var(--text2); padding: 4px 0; }
.panel-stat .val { color: var(--text); font-weight: 500; }

/* Messages */
#messages { flex: 1; overflow-y: auto; padding: 16px 20px; display: flex; flex-direction: column; gap: 2px; scroll-behavior: smooth; background: radial-gradient(ellipse at 50% 0%, rgba(217,119,6,0.03) 0%, transparent 60%); }
#messages::-webkit-scrollbar { width: 4px; }
#messages::-webkit-scrollbar-track { background: transparent; }
#messages::-webkit-scrollbar-thumb { background: var(--border); border-radius: 4px; }
.msg-group { display: flex; flex-direction: column; gap: 2px; margin-bottom: 8px; }
.msg-group .meta { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; padding: 0 2px; }
.msg-group .meta .name { font-size: 12px; font-weight: 600; color: var(--text2); }
.msg-group .meta .time { font-size: 10px; color: var(--text3); }
.msg-group .meta .badge { font-size: 9px; padding: 1px 6px; border-radius: 100px; font-weight: 500; }
.msg-group .meta .badge.agent { background: rgba(217,119,6,0.15); color: #fbbf24; }
.msg-group .meta .badge.you { background: #1e3a2a; color: #86efac; }
.msg-group.self { align-items: flex-end; }
.msg-group.self .meta { flex-direction: row-reverse; }

.bubble { max-width: min(85%, 520px); padding: 10px 14px; font-size: 14px; line-height: 1.55; word-wrap: break-word; white-space: pre-wrap; }
.msg-group.self .bubble { background: var(--accent); color: #fffbeb; border-radius: 18px 18px 4px 18px; }
.msg-group.other .bubble { background: var(--surface2); color: var(--text); border-radius: 18px 18px 18px 4px; border-left: 2px solid rgba(245,158,11,0.2); }
.via-tag { display: inline-block; font-size: 10px; font-weight: 500; padding: 1px 7px; border-radius: 100px; background: rgba(217,119,6,0.1); color: #d97706; letter-spacing: 0.2px; }
.via-tag::before { content: '\\2197 '; }
.bubble img { max-width: 100%; border-radius: 12px; margin-top: 4px; display: block; }

/* Typing indicator */
.typing { padding: 8px 20px; display: none; align-items: center; gap: 8px; }
.typing .label { font-size: 12px; color: var(--text3); font-style: italic; }

/* Input */
#input-area { padding: 12px 20px 20px; background: var(--surface); border-top: 1px solid var(--border); flex-shrink: 0; }
#input-row { display: flex; gap: 8px; align-items: flex-end; }
#input { flex: 1; background: var(--surface2); color: var(--text); border: 1px solid var(--border); border-radius: 22px; padding: 11px 18px; font-size: 15px; outline: none; resize: none; max-height: 120px; line-height: 1.4; font-family: inherit; }
#input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(217,119,6,0.1); }
#input::placeholder { color: var(--text3); }
#send-btn { background: var(--accent); color: #fffbeb; border: none; border-radius: 50%; width: 42px; height: 42px; font-size: 18px; cursor: pointer; display: flex; align-items: center; justify-content: center; flex-shrink: 0; transition: opacity 0.15s; }
#send-btn:disabled { opacity: 0.3; cursor: default; }
#send-btn:not(:disabled):hover { background: var(--accent2); }

/* Empty state */
.empty { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px; color: var(--text3); }
.empty-greeting { font-size: 18px; font-weight: 500; color: var(--text); margin-top: 8px; }
.empty-sub { font-size: 13px; text-align: center; max-width: 300px; line-height: 1.6; color: var(--text2); }

/* Debug panels (memories & media) */
.header-actions { display: flex; gap: 6px; align-items: center; }
.slide-panel { position: fixed; top: 0; right: -420px; width: 400px; max-width: 90vw; height: 100dvh; background: var(--surface); border-left: 1px solid var(--border); z-index: 12; transition: right 0.25s ease; overflow-y: auto; display: flex; flex-direction: column; }
.slide-panel.open { right: 0; }

/* Memory items */
.mem-card { padding: 12px 16px; border-bottom: 1px solid var(--border); }
.mem-card .mem-cat { font-size: 10px; text-transform: uppercase; letter-spacing: 0.5px; font-weight: 600; padding: 2px 8px; border-radius: 100px; display: inline-block; margin-bottom: 6px; }
.mem-card .mem-cat.core, .mem-card .mem-cat.fact { background: rgba(217,119,6,0.15); color: #fbbf24; }
.mem-card .mem-cat.preference { background: rgba(168,85,247,0.15); color: #c084fc; }
.mem-card .mem-cat.consolidated { background: rgba(59,130,246,0.15); color: #93c5fd; }
.mem-card .mem-cat.reflection { background: rgba(236,72,153,0.15); color: #f9a8d4; }
.mem-card .mem-cat.note, .mem-card .mem-cat.task { background: rgba(34,197,94,0.15); color: #86efac; }
.mem-card .mem-cat.self { background: rgba(251,191,36,0.15); color: #fde68a; }
.mem-card .mem-cat.feeling { background: rgba(244,114,182,0.15); color: #f9a8d4; }
.mem-card .mem-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.mem-card .mem-del { background: none; border: none; color: var(--text3); font-size: 14px; cursor: pointer; padding: 2px 4px; line-height: 1; opacity: 0; transition: opacity 0.15s; }
.mem-card:hover .mem-del { opacity: 1; }
.mem-card .mem-del:hover { color: #ef4444; }
.mem-card .mem-content { font-size: 13px; line-height: 1.5; color: var(--text); }
.mem-card .mem-time { font-size: 10px; color: var(--text3); margin-top: 4px; }
.mem-filter { display: flex; flex-wrap: wrap; gap: 4px; padding: 12px 16px; border-bottom: 1px solid var(--border); }
.mem-filter button { background: var(--surface2); border: 1px solid var(--border); color: var(--text2); border-radius: 100px; padding: 3px 10px; font-size: 11px; cursor: pointer; }
.mem-filter button:hover, .mem-filter button.active { border-color: var(--accent); color: var(--accent-glow); }
.panel-empty { padding: 40px 16px; text-align: center; color: var(--text3); font-size: 13px; }

/* Media items */
.media-card { padding: 12px 16px; border-bottom: 1px solid var(--border); }
.media-card img { width: 100%; border-radius: 10px; display: block; margin-bottom: 8px; }
.media-card .media-text { font-size: 12px; color: var(--text2); line-height: 1.4; }
.media-card .media-time { font-size: 10px; color: var(--text3); margin-top: 4px; }
</style>
</head>
<body>

<header>
  <div class="left">
    <div class="orb orb-sm" id="header-orb"><div class="core"></div></div>
    <div class="header-identity">
      <span class="header-name">{{entity_display_name}}</span>
      <span class="header-status" id="header-status">present</span>
    </div>
  </div>
  <div class="header-actions">
    <button class="header-btn" onclick="toggleMemories()">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
      <span>Memories</span>
    </button>
    <button class="header-btn" onclick="toggleMedia()">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>
      <span>Media</span>
    </button>
    <button class="header-btn" onclick="togglePanel()">
      <span class="dot"></span>
      <span id="net-count">0 networks</span>
    </button>
  </div>
</header>

<div id="panel-overlay" onclick="closeAllPanels()"></div>

<!-- Memories panel -->
<div class="slide-panel" id="memories-panel">
  <div class="panel-header">
    <h2>{{entity_display_name}}'s Inner World</h2>
    <button class="panel-close" onclick="toggleMemories()">&times;</button>
  </div>
  <div class="mem-filter" id="mem-filter">
    <button class="active" data-cat="">All</button>
    <button data-cat="core">Core</button>
    <button data-cat="fact">Facts</button>
    <button data-cat="preference">Preferences</button>
    <button data-cat="consolidated">Consolidated</button>
    <button data-cat="self">{{entity_display_name}}'s Own</button>
    <button data-cat="feeling">Feelings</button>
    <button data-cat="reflection">Reflections</button>
    <button data-cat="note">Notes</button>
    <button data-cat="task">Tasks</button>
  </div>
  <div id="memories-list"></div>
</div>

<!-- Media panel -->
<div class="slide-panel" id="media-panel">
  <div class="panel-header">
    <h2>Generated Media</h2>
    <button class="panel-close" onclick="toggleMedia()">&times;</button>
  </div>
  <div id="media-list"></div>
</div>

<div id="network-panel">
  <div class="panel-header">
    <h2>Network Activity</h2>
    <button class="panel-close" onclick="togglePanel()">&times;</button>
  </div>
  <div class="panel-section">
    <h3>Overview</h3>
    <div class="panel-stat"><span>Active networks</span><span class="val" id="stat-networks">-</span></div>
    <div class="panel-stat"><span>Connected agents</span><span class="val" id="stat-agents">-</span></div>
  </div>
  <div id="networks-list"></div>
</div>

<div id="messages">
  <div class="empty">
    <div class="orb orb-lg"><div class="core"></div></div>
    <p class="empty-greeting">Hey, I'm {{entity_display_name}}.</p>
    <p class="empty-sub">I remember our conversations, I think about things between them, and I know people on the network who can help when I can't.</p>
  </div>
</div>

<div class="typing" id="typing">
  <div class="orb orb-xs thinking"><div class="core"></div></div>
  <span class="label">{{entity_display_name}} is thinking</span>
</div>

<div id="image-preview" style="display:none; padding: 8px 16px;">
  <div style="position:relative; display:inline-block;">
    <img id="preview-img" style="max-height:120px; border-radius:8px; border:1px solid var(--border);">
    <button id="remove-img" onclick="removeImage()" style="position:absolute; top:-6px; right:-6px; background:var(--surface2); border:1px solid var(--border); color:var(--text2); border-radius:50%; width:20px; height:20px; font-size:12px; cursor:pointer; display:flex; align-items:center; justify-content:center;">&times;</button>
  </div>
</div>
<div id="input-area">
  <div id="input-row">
    <input type="file" id="image-input" accept="image/*" style="display:none" onchange="handleImageSelect(event)">
    <button id="image-btn" onclick="document.getElementById('image-input').click()" style="background:none; border:none; color:var(--text3); cursor:pointer; padding:8px; display:flex; align-items:center;">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>
    </button>
    <textarea id="input" rows="1" placeholder="Message {{entity_display_name}}..." autocomplete="off"></textarea>
    <button id="send-btn" onclick="sendMessage()" disabled>
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg>
    </button>
  </div>
</div>

<script>
const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send-btn');
const typingEl = document.getElementById('typing');
const headerOrb = document.getElementById('header-orb');
const headerStatus = document.getElementById('header-status');

let knownIds = new Set();
let participants = {};
let lastMsgCount = 0;
let waitingForReply = false;
let pendingImage = null;
const currentAgent = 'assistant';
const userName = '{{primary_user_name}}';

function handleImageSelect(e) {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = function(ev) {
    pendingImage = ev.target.result;
    document.getElementById('preview-img').src = pendingImage;
    document.getElementById('image-preview').style.display = 'block';
    sendBtn.disabled = false;
  };
  reader.readAsDataURL(file);
}

function removeImage() {
  pendingImage = null;
  document.getElementById('image-preview').style.display = 'none';
  document.getElementById('image-input').value = '';
  if (!inputEl.value.trim()) sendBtn.disabled = true;
}

function setThinking(on) {
  if (on) {
    headerOrb.classList.add('thinking');
    headerStatus.textContent = 'thinking...';
    typingEl.style.display = 'flex';
  } else {
    headerOrb.classList.remove('thinking');
    headerStatus.textContent = 'present';
    typingEl.style.display = 'none';
  }
}

// Auto-resize textarea
inputEl.addEventListener('input', () => {
  inputEl.style.height = 'auto';
  inputEl.style.height = Math.min(inputEl.scrollHeight, 120) + 'px';
  sendBtn.disabled = !inputEl.value.trim() && !pendingImage;
});
inputEl.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey && !sendBtn.disabled) { e.preventDefault(); sendMessage(); }
});

// Panel management
const overlay = document.getElementById('panel-overlay');
const allPanels = ['network-panel', 'memories-panel', 'media-panel'];

function closeAllPanels() {
  allPanels.forEach(id => document.getElementById(id).classList.remove('open'));
  overlay.classList.remove('open');
}

function openPanel(id, onOpen) {
  const panel = document.getElementById(id);
  const isOpen = panel.classList.contains('open');
  closeAllPanels();
  if (!isOpen) {
    panel.classList.add('open');
    overlay.classList.add('open');
    if (onOpen) onOpen();
  }
}

function togglePanel() { openPanel('network-panel', loadNetworkInfo); }
function toggleMemories() { openPanel('memories-panel', loadMemories); }
function toggleMedia() { openPanel('media-panel', loadMedia); }

// Memory filter
let currentMemCat = '';
document.getElementById('mem-filter').addEventListener('click', e => {
  const btn = e.target.closest('button');
  if (!btn) return;
  currentMemCat = btn.dataset.cat;
  document.querySelectorAll('#mem-filter button').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  loadMemories();
});

async function loadMemories() {
  try {
    const url = '/chat/api/memories' + (currentMemCat ? '?category=' + currentMemCat : '');
    const r = await fetch(url);
    const data = await r.json();
    const list = document.getElementById('memories-list');
    if (data.length === 0) {
      list.innerHTML = '<div class="panel-empty">No memories yet.</div>';
      return;
    }
    list.innerHTML = '';
    for (const m of data) {
      const card = document.createElement('div');
      card.className = 'mem-card';
      card.dataset.id = m.id;
      const time = m.created_at ? new Date(m.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';
      const delBtn = document.createElement('button');
      delBtn.className = 'mem-del';
      delBtn.innerHTML = '&times;';
      delBtn.title = 'Delete';
      delBtn.onclick = () => deleteMemory(m.id, delBtn);

      const top = document.createElement('div');
      top.className = 'mem-top';
      const cat = document.createElement('span');
      cat.className = 'mem-cat ' + m.category;
      cat.textContent = m.category;
      top.appendChild(cat);
      top.appendChild(delBtn);

      const contentEl = document.createElement('div');
      contentEl.className = 'mem-content';
      contentEl.textContent = m.content;

      const timeEl = document.createElement('div');
      timeEl.className = 'mem-time';
      timeEl.textContent = time;

      card.appendChild(top);
      card.appendChild(contentEl);
      card.appendChild(timeEl);
      list.appendChild(card);
    }
  } catch(e) { console.error('Failed to load memories', e); }
}

async function deleteMemory(id, btn) {
  if (!confirm('Delete this memory?')) return;
  try {
    const r = await fetch('/chat/api/memories/' + id, { method: 'DELETE' });
    if (r.ok) {
      const card = btn.closest('.mem-card');
      card.style.opacity = '0';
      card.style.transition = 'opacity 0.2s';
      setTimeout(() => card.remove(), 200);
    }
  } catch(e) { console.error('Failed to delete memory', e); }
}

async function loadMedia() {
  try {
    const r = await fetch('/chat/api/media');
    const data = await r.json();
    const list = document.getElementById('media-list');
    if (data.length === 0) {
      list.innerHTML = '<div class="panel-empty">No images generated yet.</div>';
      return;
    }
    list.innerHTML = '';
    for (const m of data) {
      const card = document.createElement('div');
      card.className = 'media-card';
      const time = m.created_at ? new Date(m.created_at).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '';

      // Extract image and surrounding text
      const imgMatch = m.content.match(/(data:image\\/[^"'\\s]+)/);
      let html = '';
      if (imgMatch) {
        const textBefore = m.content.substring(0, m.content.indexOf(imgMatch[1])).trim();
        const textAfter = m.content.substring(m.content.indexOf(imgMatch[1]) + imgMatch[1].length).trim();
        if (textBefore) html += '<div class="media-text">' + escapeHtml(textBefore) + '</div>';
        html += '<img src="' + imgMatch[1] + '" alt="Generated by {{entity_display_name}}" loading="lazy">';
        if (textAfter) html += '<div class="media-text">' + escapeHtml(textAfter) + '</div>';
      } else {
        html += '<div class="media-text">' + escapeHtml(m.content.substring(0, 200)) + '</div>';
      }
      html += '<div class="media-time">' + time + '</div>';
      card.innerHTML = html;
      list.appendChild(card);
    }
  } catch(e) { console.error('Failed to load media', e); }
}

function escapeHtml(s) {
  const d = document.createElement('div');
  d.textContent = s;
  return d.innerHTML;
}

async function loadNetworkInfo() {
  try {
    const r = await fetch('/chat/api/network-info');
    const networks = await r.json();
    document.getElementById('stat-networks').textContent = networks.length;
    const allAgents = new Set();
    networks.forEach(n => n.participants.forEach(p => { if (p.type === 'agent') allAgents.add(p.name); }));
    document.getElementById('stat-agents').textContent = allAgents.size;
    document.getElementById('net-count').textContent = networks.length + ' network' + (networks.length !== 1 ? 's' : '');

    const list = document.getElementById('networks-list');
    list.innerHTML = '';

    const categories = {
      'conversation': {label: 'Your conversations', items: []},
      'direct': {label: 'Direct connections', items: []},
      'agent-channel': {label: 'Agent-to-agent', items: []},
      'group': {label: 'Group networks', items: []},
    };
    for (const net of networks) {
      const cat = categories[net.category] || categories['group'];
      cat.items.push(net);
    }

    for (const [key, cat] of Object.entries(categories)) {
      if (cat.items.length === 0) continue;
      const section = document.createElement('div');
      section.className = 'panel-section';
      const h3 = document.createElement('h3');
      h3.textContent = cat.label + ' (' + cat.items.length + ')';
      section.appendChild(h3);

      for (const net of cat.items) {
        const card = document.createElement('div');
        card.className = 'net-card';

        const nameEl = document.createElement('div');
        nameEl.className = 'net-name';
        const label = net.name.replace('private-', '').replace(/-/g, ' \\u2194 ');
        nameEl.innerHTML = label + ' <span class="topo">' + net.topology + '</span>';

        const parts = document.createElement('div');
        parts.className = 'participants';
        for (const p of net.participants) {
          const chip = document.createElement('span');
          chip.className = 'participant ' + p.type;
          chip.textContent = p.name;
          parts.appendChild(chip);
        }

        card.appendChild(nameEl);
        card.appendChild(parts);
        section.appendChild(card);
      }
      list.appendChild(section);
    }
  } catch(e) { console.error('Failed to load network info', e); }
}

async function loadParticipants() {
  try {
    const r = await fetch('/chat/api/participants?agent=' + currentAgent);
    const data = await r.json();
    participants = {};
    for (const p of data) participants[p.id] = p.name;
    // Also fetch network count for the button
    loadNetworkInfo();
  } catch(e) {}
}

async function loadMessages() {
  try {
    const r = await fetch('/chat/api/messages?agent=' + currentAgent + '&limit=100');
    const data = await r.json();

    if (data.length === 0 && knownIds.size === 0) return;

    // Remove empty state on first messages
    const empty = messagesEl.querySelector('.empty');
    if (empty && data.length > 0) empty.remove();

    let added = false;
    for (const msg of data) {
      if (knownIds.has(msg.id)) continue;
      knownIds.add(msg.id);
      appendMessage(msg);
      added = true;
    }

    if (added) {
      messagesEl.scrollTop = messagesEl.scrollHeight;
      if (data.length > lastMsgCount && waitingForReply) {
        const lastSender = data[data.length-1]?.sender_participant_id || '';
        if (lastSender !== userName) {
          waitingForReply = false;
          setThinking(false);
        }
      }
    }
    lastMsgCount = data.length;
  } catch(e) { console.error('Poll failed', e); }
}

let lastSender = null;
let lastGroup = null;

function parseVia(content) {
  // Strip optional "assistant: " or "agentname: " prefix the LLM sometimes adds
  let c = content;
  const colonIdx = c.indexOf(': ');
  if (colonIdx > 0 && colonIdx < 20 && c.substring(colonIdx + 2).startsWith('[via ')) {
    c = c.substring(colonIdx + 2);
  }
  // Parse [via agent-name]
  if (c.startsWith('[via ')) {
    const endIdx = c.indexOf(']');
    if (endIdx > 5) {
      return { agent: c.substring(5, endIdx), content: c.substring(endIdx + 1).trimStart() };
    }
  }
  return { agent: null, content: content };
}

function appendMessage(msg) {
  // sender_participant_id is now the sender name from local DB
  const senderName = msg.sender_participant_id || '?';
  const isSelf = senderName.toLowerCase() === userName.toLowerCase();
  const displayName = senderName;

  // Parse via-tag from content
  const parsed = isSelf ? { agent: null, content: msg.content || '' } : parseVia(msg.content || '');
  const viaAgent = parsed.agent;
  const content = parsed.content;

  // Key for grouping: sender + via source
  const groupKey = senderName + (viaAgent || '');
  if (groupKey !== lastSender) {
    lastGroup = document.createElement('div');
    lastGroup.className = 'msg-group ' + (isSelf ? 'self' : 'other');

    const meta = document.createElement('div');
    meta.className = 'meta';

    const nameEl = document.createElement('span');
    nameEl.className = 'name';
    nameEl.textContent = isSelf ? 'you' : displayName;

    const badge = document.createElement('span');
    badge.className = 'badge ' + (isSelf ? 'you' : 'agent');
    badge.textContent = isSelf ? 'you' : 'samantha';

    meta.appendChild(nameEl);
    meta.appendChild(badge);

    if (viaAgent) {
      const viaEl = document.createElement('span');
      viaEl.className = 'via-tag';
      viaEl.textContent = 'via ' + viaAgent;
      meta.appendChild(viaEl);
    }

    const timeEl = document.createElement('span');
    timeEl.className = 'time';
    if (msg.created_at) {
      const d = new Date(msg.created_at);
      timeEl.textContent = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }
    meta.appendChild(timeEl);

    lastGroup.appendChild(meta);
    messagesEl.appendChild(lastGroup);
    lastSender = groupKey;
  }

  const bubble = document.createElement('div');
  bubble.className = 'bubble';

  // Check for inline images (data URL)
  if (content.includes('data:image/')) {
    const imgMatch = content.match(/(data:image\/[^"'\s]+)/);
    if (imgMatch) {
      const textBefore = content.substring(0, content.indexOf(imgMatch[1])).trim();
      const textAfter = content.substring(content.indexOf(imgMatch[1]) + imgMatch[1].length).trim();
      if (textBefore) { const t = document.createElement('span'); t.textContent = textBefore; bubble.appendChild(t); }
      const img = document.createElement('img'); img.src = imgMatch[1]; img.alt = '{{entity_display_name}}'; bubble.appendChild(img);
      if (textAfter) { const t = document.createElement('span'); t.textContent = textAfter; bubble.appendChild(t); }
    } else {
      bubble.textContent = content;
    }
  } else {
    bubble.textContent = content;
  }

  lastGroup.appendChild(bubble);
}

async function sendMessage() {
  const content = inputEl.value.trim();
  if (!content && !pendingImage) return;

  sendBtn.disabled = true;
  inputEl.value = '';
  inputEl.style.height = 'auto';
  const imageToSend = pendingImage;
  removeImage();

  try {
    const payload = { content: content || '', agent: currentAgent };
    if (imageToSend) payload.image = imageToSend;
    await fetch('/chat/api/send', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    waitingForReply = true;
    setThinking(true);
    // Rapid polling after send
    setTimeout(loadMessages, 300);
    setTimeout(loadMessages, 1500);
    setTimeout(loadMessages, 3000);
    setTimeout(loadMessages, 6000);
    setTimeout(loadMessages, 10000);
  } catch(e) {
    console.error('Send failed', e);
  } finally {
    inputEl.focus();
  }
}

// Init
(async () => {
  await loadParticipants();
  await loadMessages();
  setInterval(loadMessages, 3000);
})();
</script>
</body>
</html>
"""
