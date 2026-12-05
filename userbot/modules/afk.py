# =========================
# userbot/modules/afk.py
# .afk [reason]
# .unafk
# Auto-reply when AFK
# =========================

import time
from telethon import events

_afk_status: dict = {}   # user_id -> {reason, time}


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.afk(.*)"))
    async def set_afk(event):
        me     = await client.get_me()
        reason = event.pattern_match.group(1).strip() or "AFK"
        _afk_status[me.id] = {"reason": reason, "since": time.time()}
        await event.reply(f"😴 AFK mode ON\nReason: {reason}")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.unafk$"))
    async def unset_afk(event):
        me = await client.get_me()
        if me.id in _afk_status:
            elapsed = int(time.time() - _afk_status[me.id]["since"])
            del _afk_status[me.id]
            await event.reply(f"✅ AFK mode OFF\nWas AFK for {elapsed}s")
        else:
            await event.reply("ℹ️ You were not AFK.")

    @client.on(events.NewMessage(incoming=True))
    async def afk_reply(event):
        me = await client.get_me()
        if me.id not in _afk_status:
            return
        if not event.is_private and not (event.mentioned):
            return
        data    = _afk_status[me.id]
        elapsed = int(time.time() - data["since"])
        await event.reply(
            f"😴 I'm currently AFK\n"
            f"📝 Reason: {data['reason']}\n"
            f"⏱ Since: {elapsed}s ago"
        )
