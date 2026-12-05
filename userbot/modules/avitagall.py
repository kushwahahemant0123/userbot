# =========================
# userbot/modules/avitagall.py
# .avitagall / .cancel
# =========================

import asyncio
from telethon import events
from utils.state import running_avitagall


def _key(event):
    return (event.chat_id, event.sender_id)


async def _iter_members(client, chat_id):
    async for user in client.iter_participants(chat_id):
        if not user.bot and not user.deleted:
            yield user


async def _mention(user):
    if user.username:
        return f"@{user.username}"
    return f"[{user.first_name}](tg://user?id={user.id})"


def register(client):

   
    # ── .avitagall ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"(?s)\.avitagall\s+(.+)"))
    async def avitagall(event):
        if not event.is_group:
            return await event.reply("❌ Group only")

        msg = event.pattern_match.group(1).strip()
        if event.is_reply:
            replied = await event.get_reply_message()
            msg = replied.text or msg
        if not msg:
            msg = "Hey! 👋"

        key = _key(event)
        running_avitagall[key] = True
        count = 0
        await event.delete()
        msg1 =  await event.reply("📢 Avi tag all started...")

        await asyncio.sleep(1)

        await msg1.delete() 

        async for user in _iter_members(client, event.chat_id):
            if user.id == event.sender_id:
                continue
            if not running_avitagall.get(key):
                break
            try:
                m = await _mention(user)
                await client.send_message(
                    event.chat_id,
                    f"{m}\n{msg}",
                    parse_mode="md"
                )
                count += 1
                await asyncio.sleep(11)
            except Exception:
                pass

        msg2 = await client.send_message(
    event.chat_id,
    f"✅ Avitagall done — {count} tagged."
)
        await asyncio.sleep(0.5)
        await msg2.delete()

    # ── .avicancel ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.avicancel$"))
    async def avicancel(event):
        await event.delete()
        if not event.is_group:
            return await event.reply("❌ Group only")
        running_avitagall[_key(event)] = False
       # await asyncio.sleep(1.5)
        
        msg3 = await client.send_message(
    event.chat_id,
    "🛑 AviTagall cancelled."
)
        await asyncio.sleep(0.5)	
        await msg3.delete()
