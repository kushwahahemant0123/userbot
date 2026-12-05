# =========================
# handlers/broadcast.py
# /broadcast <msg>  (owner only)
# Sends to ALL registered users
# even if they logged out
# =========================

import asyncio
from telethon import events
from config.settings import OWNER_ID
from database.mongo import get_all_user_ids


def register(bot):

    @bot.on(events.NewMessage(
        pattern="/broadcast",
        from_users=OWNER_ID
    ))
    async def broadcast(event):
        msg = event.raw_text.replace("/broadcast", "", 1).strip()

        if not msg:
            return await event.reply(
                "❌ Usage:\n`/broadcast Your message here`"
            )

        user_ids = await get_all_user_ids()

        if not user_ids:
            return await event.reply("❌ No users found in database.")

        status_msg = await event.reply(
            f"📢 Broadcasting to {len(user_ids)} users..."
        )

        sent   = 0
        failed = 0

        for uid in user_ids:
            try:
                await bot.send_message(uid, msg)
                sent += 1
                await asyncio.sleep(0.3)
            except Exception:
                failed += 1

        await status_msg.edit(
            f"✅ **Broadcast Complete!**\n\n"
            f"👥 Total users: `{len(user_ids)}`\n"
            f"📤 Delivered: `{sent}`\n"
            f"❌ Failed: `{failed}`"
        )
