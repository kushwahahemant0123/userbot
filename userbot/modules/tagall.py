# =========================
# userbot/modules/tagall.py
# .tagall / .tagstop
# .onetag / .cancel
# =========================

import asyncio
import random
from telethon import events
from utils.state import running_tagall, running_onetag


EMOJIS = ["😌","🔥","✨","⚡","🚀","🌸","💫","🎯","👑","💥"]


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

    # ── .tagall ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"(?s)\.tagall\s+(.+)"))
    async def tagall(event):
        if not event.is_group:
            return await event.reply("❌ Group only")
        
        perms = await client.get_permissions(event.chat_id, "me")
        if not perms.is_admin :
            return await event.reply("❌ Admin only")

        msg = event.pattern_match.group(1).strip()
        if event.is_reply:
            replied = await event.get_reply_message()
            msg = replied.text or msg
        if not msg:
            msg = "Hey! 👋"

        key = _key(event)
        running_tagall[key] = True
        count = 0
        await event.reply("📢 TagAll started...")

        async for user in _iter_members(client, event.chat_id):
            if not running_tagall.get(key):
                break
            try:
                m = await _mention(user)
                await client.send_message(
                    event.chat_id,
                    f"{m} {msg} {random.choice(EMOJIS)}",
                    parse_mode="md"
                )
                count += 1
                await asyncio.sleep(3)
            except Exception:
                pass

        await event.reply(f"✅ TagAll done — {count} tagged.")

    # ── .tagstop ──────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.tagstop$"))
    async def tagstop(event):
        if not event.is_group:
            return await event.reply("❌ Group only")
        running_tagall[_key(event)] = False
        await event.reply("🛑 TagAll stopped.")

    # ── .onetag ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"(?s)\.onetag\s+(.+)"))
    async def onetag(event):
        if not event.is_group:
            return await event.reply("❌ Group only")

        msg = event.pattern_match.group(1).strip()
        if event.is_reply:
            replied = await event.get_reply_message()
            msg = replied.text or msg
        if not msg:
            msg = "Hey! 👋"

        key = _key(event)
        running_onetag[key] = True
        count = 0
        await event.reply("📢 OneTag started...")

        async for user in _iter_members(client, event.chat_id):
            if not running_onetag.get(key):
                break
            try:
                m = await _mention(user)
                await client.send_message(
                    event.chat_id,
                    f"{m}\n{msg}",
                    parse_mode="md"
                )
                count += 1
                await asyncio.sleep(3)
            except Exception:
                pass

        await event.reply(f"✅ OneTag done — {count} tagged.")

    # ── .cancel ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.cancel$"))
    async def cancel(event):
        if not event.is_group:
            return await event.reply("❌ Group only")
        running_onetag[_key(event)] = False
        await event.reply("🛑 OneTag cancelled.")
