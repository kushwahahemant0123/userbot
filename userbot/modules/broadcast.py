# =========================
# userbot/modules/broadcast.py
# .broadcast <msg>
# Sends to all groups
# =========================

import asyncio
from telethon import events
from telethon.tl.types import Channel, Chat


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.broadcast(.+)"))
    async def broadcast(event):
        msg = event.pattern_match.group(1).strip()
        if event.is_reply and not msg:
            replied = await event.get_reply_message()
            msg = replied.text

        if not msg:
            return await event.reply("❌ Usage: .broadcast <message>")

        sent = 0
        failed = 0

        await event.reply("📢 Broadcasting...")

        async for dialog in client.iter_dialogs():
            entity = dialog.entity
            if not isinstance(entity, (Channel, Chat)):
                continue
            try:
                await client.send_message(entity.id, msg)
                sent += 1
                await asyncio.sleep(2)
            except Exception:
                failed += 1

        await event.reply(
            f"✅ Broadcast complete!\n"
            f"📤 Sent: {sent}\n"
            f"❌ Failed: {failed}"
        )
