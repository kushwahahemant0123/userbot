# =========================
# userbot/modules/utility.py
# .id .info .alive .ping
# .save .delete .edit
# .copy .forward .cl
# =========================

import time
from telethon import events
from telethon.tl.functions.users import GetFullUserRequest


def register(client):

    # ── .id ───────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.id$"))
    async def get_id(event):
        if event.is_reply:
            msg  = await event.get_reply_message()
            user = await client.get_entity(msg.sender_id)
            await event.reply(
                f"👤 **{user.first_name}**\n"
                f"🆔 User ID: `{user.id}`\n"
                f"📨 Message ID: `{msg.id}`\n"
                f"💬 Chat ID: `{event.chat_id}`"
            )
        else:
            await event.reply(f"💬 Chat ID: `{event.chat_id}`")

    # ── .info ─────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.info$"))
    async def info(event):
        target = None
        if event.is_reply:
            msg    = await event.get_reply_message()
            target = await client.get_entity(msg.sender_id)
        else:
            me = await client.get_me()
            target = me

        full = await client(GetFullUserRequest(target.id))
        u    = target
        bio  = full.full_user.about or "No bio"

        await event.reply(
            f"╔══ 👤 USER INFO ══╗\n\n"
            f"🪪 Name: {u.first_name} {u.last_name or ''}\n"
            f"🆔 ID: `{u.id}`\n"
            f"📱 Username: @{u.username or 'None'}\n"
            f"📝 Bio: {bio}\n"
            f"🤖 Bot: {'Yes' if u.bot else 'No'}\n"
            f"✅ Verified: {'Yes' if u.verified else 'No'}\n\n"
            f"╚══════════════════╝"
        )

    # ── .alive ────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.alive$"))
    async def alive(event):
        me = await client.get_me()
        await event.reply(
            f"✅ **Bot is Alive!**\n\n"
            f"👤 Logged as: {me.first_name}\n"
            f"🆔 ID: `{me.id}`\n"
            f"⚡ Status: Running 😌"
        )

    # ── .ping ─────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.ping$"))
    async def ping(event):
        t1  = time.time()
        msg = await event.reply("🏓 Pinging...")
        ms  = round((time.time() - t1) * 1000, 2)
        await msg.edit(f"🏓 Pong!\n⚡ `{ms}ms`")

    # ── .save ─────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.save$"))
    async def save(event):
        if not event.is_reply:
            return await event.reply("❌ Reply to a message to save it")
        msg = await event.get_reply_message()
        await client.forward_messages("me", msg)
        await event.reply("💾 Saved to Saved Messages!")

    # ── .delete ───────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.delete$"))
    async def delete(event):
        if not event.is_reply:
            return await event.reply("❌ Reply to a message to delete it")
        msg = await event.get_reply_message()
        await msg.delete()
        await event.delete()

    # ── .edit <new text> ──────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.edit (.+)"))
    async def edit(event):
        if not event.is_reply:
            return await event.reply("❌ Reply to your message to edit it")
        new_text = event.pattern_match.group(1)
        msg = await event.get_reply_message()
        await msg.edit(new_text)
        await event.delete()

    # ── .copy ─────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.copy$"))
    async def copy(event):
        if not event.is_reply:
            return await event.reply("❌ Reply to a message")
        msg = await event.get_reply_message()
        await client.send_message(event.chat_id, msg.text or "")
        await event.delete()

    # ── .cl ───────────────────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.cl$"))
    async def cl(event):
        """Delete own last 10 messages in this chat."""
        deleted = 0
        async for msg in client.iter_messages(event.chat_id, from_user="me", limit=10):
            await msg.delete()
            deleted += 1
        # send then auto-delete confirmation
        confirm = await client.send_message(event.chat_id, f"🗑 Cleared {deleted} messages.")
        await client.delete_messages(event.chat_id, [confirm.id])
