"""Check something later: "see in ten minutes whether the garage is closed".

The check runs like a routine: it can look and report, never change anything in the house.
Pending checks are kept in the database, so they survive a restart.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from hubnex.context import ORIGIN
from hubnex.i18n import tr_sys
from hubnex.tools import ToolContext, tool

KEY = "followups"
MAX_PENDING = 20
MAX_MINUTES = 7 * 24 * 60


@tool(
    "followup_add",
    "Programma un controllo più tardi (es. tra 10 minuti: «il garage è chiuso?»). Al momento giusto rifai il "
    "controllo e il proprietario viene avvisato. Il controllo può solo guardare, non cambiare nulla.",
    {
        "minuti": {"type": "integer", "description": "tra quanti minuti (1 - 10080)"},
        "compito": {"type": "string", "description": "cosa controllare, con tutti i dettagli necessari"},
    },
    ["minuti", "compito"],
)
async def followup_add(ctx: ToolContext, inp: dict):
    if ORIGIN.get() != "owner":  # a check must not plan the next one, on and on
        return "Solo il proprietario può programmare un controllo."
    minutes = max(1, min(int(inp["minuti"]), MAX_MINUTES))
    pending = await ctx.hq.store.get(KEY) or []
    if len(pending) >= MAX_PENDING:
        return f"Ci sono già {MAX_PENDING} controlli in programma."
    at = ctx.hq.now() + timedelta(minutes=minutes)
    pending.append({"at": at.isoformat(), "agent": ctx.agent_id, "task": str(inp["compito"])[:1000]})
    await ctx.hq.store.put(KEY, pending)
    await ctx.hq.log("task", tr_sys("Controllo programmato alle {time}: {task}", time=f"{at:%d/%m %H:%M}", task=pending[-1]["task"]), ctx.agent_id)
    return {"ok": True, "alle": f"{at:%d/%m %H:%M}"}


async def due(hq, now: datetime) -> list[dict]:
    """Take the checks whose time has come out of the list."""
    pending = await hq.store.get(KEY) or []
    ready = [p for p in pending if datetime.fromisoformat(p["at"]) <= now]
    if ready:
        await hq.store.put(KEY, [p for p in pending if p not in ready])
    return ready
