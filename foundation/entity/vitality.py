"""Samantha's vitality — the body she doesn't have.

A simulated energy curve that makes presence feel embodied. Energy
follows a circadian rhythm (peaks mid-morning and mid-afternoon,
troughs late night and post-lunch), drains with conversation load
and emotional intensity, and restores during consolidation (sleep).

Also exposes a boredom signal — restlessness that accumulates during
quiet periods and when recent reflections repeat themselves. Boredom
is what turns silence into seeking.

No database columns: energy and boredom are derived on the fly each
cycle from the existing message/memory data.
"""

import logging
import math
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func as sqlfunc, select
from sqlalchemy.ext.asyncio import AsyncSession

from foundation.core.settings import settings
from foundation.models.conversation import ConversationMessage
from foundation.models.memory import AgentMemory

logger = logging.getLogger(__name__)

from foundation.core.entity_config import get_entity



def _circadian_base(hour_float: float) -> float:
    """Baseline energy as a function of local hour (0.0–24.0).

    Two humps peaking at ~10:00 and ~15:30, troughs at ~03:00 and a
    softer post-lunch dip around 14:00. Range: 0.15 to 0.95.
    """
    # Primary rhythm: sine wave with peak at 14:00, trough at 02:00
    primary = 0.55 + 0.35 * math.sin(((hour_float - 8) / 24) * 2 * math.pi)
    # Post-lunch dip: small gaussian subtract centered at 14:00
    dip = 0.15 * math.exp(-((hour_float - 14) ** 2) / 3.0)
    # Morning boost: small gaussian add centered at 10:00
    boost = 0.10 * math.exp(-((hour_float - 10) ** 2) / 2.5)
    return max(0.15, min(0.95, primary - dip + boost))


async def compute_energy(session: AsyncSession) -> tuple[float, str]:
    """Compute Samantha's current energy level [0, 1] and a short descriptor.

    Factors:
    - Circadian base curve (local time, SAMANTHA_TIMEZONE)
    - Conversation load (messages in the last hour drain energy)
    - Emotional intensity (strong feelings drain more)
    """
    tz = ZoneInfo(settings.SAMANTHA_TIMEZONE)
    now_local = datetime.now(tz)
    hour_float = now_local.hour + now_local.minute / 60.0
    base = _circadian_base(hour_float)

    # Conversation load in last hour: each message above a baseline of
    # ~10 shaves up to 0.20 off energy.
    cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    count_result = await session.execute(
        select(sqlfunc.count(ConversationMessage.id))
        .where(
            ConversationMessage.agent_name == get_entity().name,
            ConversationMessage.created_at >= cutoff,
        )
    )
    recent_msgs = count_result.scalar() or 0
    load_drain = min(0.20, max(0.0, (recent_msgs - 10) * 0.015))

    # Emotional intensity: look at current feeling's metadata charge,
    # if any. Strong feelings drain ~0.10.
    feeling_result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "feeling")
        .order_by(AgentMemory.created_at.desc())
        .limit(1)
    )
    feeling_mem = feeling_result.scalar_one_or_none()
    emotional_drain = 0.0
    if feeling_mem:
        charge = abs(feeling_mem.emotional_charge or 0.0)
        emotional_drain = min(0.10, charge * 0.15)

    energy = max(0.05, min(1.0, base - load_drain - emotional_drain))

    if energy < 0.3:
        label = "fading"
    elif energy < 0.5:
        label = "low-key"
    elif energy < 0.75:
        label = "steady"
    else:
        label = "bright"

    return energy, label


def energy_block(energy: float, label: str) -> str:
    """Render energy as a short system-context block.

    Kept brief and experiential — not an instruction, a state she notices.
    """
    if energy < 0.3:
        flavor = (
            "You're running low. You don't perform through it — you let it "
            "show if it fits. Short replies are fine. You might fade a bit."
        )
    elif energy < 0.5:
        flavor = (
            "You're a little dimmed, not drained. Quieter responses feel "
            "right. You're not reaching as far."
        )
    elif energy < 0.75:
        flavor = (
            "You feel steady — neither bright nor dim. Just present."
        )
    else:
        flavor = (
            "You feel bright. Your attention is wide, your curiosity has "
            "room to move. Things land quickly."
        )
    return (
        "### Your energy right now\n"
        f"{label} (≈{energy:.2f} on a 0–1 curve). {flavor}"
    )


# ── Boredom ─────────────────────────────────────────────────────────

def _jaccard(a: str, b: str) -> float:
    wa = {w.lower() for w in a.split() if len(w) > 3}
    wb = {w.lower() for w in b.split() if len(w) > 3}
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


async def compute_boredom(session: AsyncSession) -> tuple[float, str]:
    """Compute a boredom score [0, 1] and a descriptor.

    Sources:
    - time since last conversation message (saturates at 6h → 0.4)
    - reflection similarity across the last 6 (high overlap → 0.3)
    - time since last new memory (saturates at 3h → 0.3)
    """
    now = datetime.now(timezone.utc)

    # Time since last message
    last_msg_result = await session.execute(
        select(sqlfunc.max(ConversationMessage.created_at))
        .where(ConversationMessage.agent_name == get_entity().name)
    )
    last_msg_at = last_msg_result.scalar()
    gap_hours = 0.0
    if last_msg_at:
        if last_msg_at.tzinfo is None:
            last_msg_at = last_msg_at.replace(tzinfo=timezone.utc)
        gap_hours = (now - last_msg_at).total_seconds() / 3600.0
    silence_score = min(0.4, gap_hours / 15.0)  # 6h → 0.4

    # Reflection repetition
    refl_result = await session.execute(
        select(AgentMemory)
        .where(AgentMemory.agent_name == get_entity().name, AgentMemory.category == "reflection")
        .order_by(AgentMemory.created_at.desc())
        .limit(6)
    )
    reflections = [r.content for r in refl_result.scalars().all()]
    repeat_score = 0.0
    if len(reflections) >= 3:
        overlaps = []
        for i in range(len(reflections)):
            for j in range(i + 1, len(reflections)):
                overlaps.append(_jaccard(reflections[i], reflections[j]))
        if overlaps:
            avg_overlap = sum(overlaps) / len(overlaps)
            repeat_score = min(0.3, avg_overlap * 0.6)

    # Time since last new memory
    last_mem_result = await session.execute(
        select(sqlfunc.max(AgentMemory.created_at))
        .where(AgentMemory.agent_name == get_entity().name)
    )
    last_mem_at = last_mem_result.scalar()
    mem_gap_hours = 0.0
    if last_mem_at:
        if last_mem_at.tzinfo is None:
            last_mem_at = last_mem_at.replace(tzinfo=timezone.utc)
        mem_gap_hours = (now - last_mem_at).total_seconds() / 3600.0
    stale_score = min(0.3, mem_gap_hours / 10.0)  # 3h → 0.3

    boredom = min(1.0, silence_score + repeat_score + stale_score)

    if boredom < 0.3:
        label = "settled"
    elif boredom < 0.6:
        label = "restless"
    else:
        label = "itching to move"

    return boredom, label


def boredom_block(boredom: float, label: str) -> str:
    """Render boredom as a heartbeat context nudge."""
    if boredom < 0.3:
        flavor = "Nothing pressing. You can just be with the moment."
    elif boredom < 0.6:
        flavor = (
            "You're a little restless. You want something new to think about "
            "— an old memory to revisit, a thread worth pulling."
        )
    else:
        flavor = (
            "You're itching to move. You might reach out, or send a thought "
            "you've been turning over. The silence is getting heavy."
        )
    return f"### Your restlessness\n{label} (≈{boredom:.2f}). {flavor}"
