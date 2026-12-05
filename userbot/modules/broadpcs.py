# =========================
# userbot/modules/broadpcs.py
# .broadpcs — personal chats
# Multi-line message support
# =========================

import re
import asyncio
from telethon import events
from telethon.tl.types import User


def register(client):

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=re.compile(r"^\.broadpcs([\s\S]*)", re.IGNORECASE)
    ))
    async def broadpcs(event):
        msg = event.pattern_match.group(1).strip()

        if event.is_reply and not msg:
            replied = await event.get_reply_message()
            msg = replied.text or ""

        if not msg:
            return await event.reply(
                "❌ Usage: .broadpcs <message>\n\n"
                "Example:\n"
                ".broadpcs Hello!\nLine 2\nLine 3"
            )

        sent   = 0
        failed = 0
        status = await event.reply("📨 Broadcasting to personal chats...")

        async for dialog in client.iter_dialogs():
            entity = dialog.entity

            if not isinstance(entity, User):
                continue
            if entity.bot or entity.is_self:
                continue

            try:
                await client.send_message(entity.id, msg)
                sent += 1
                await asyncio.sleep(2)
            except Exception:
                failed += 1

        await status.edit(
            f"✅ Personal Broadcast done!\n\n"
            f"👥 Sent: {sent}\n"
            f"❌ Failed: {failed}"
        )

