# =========================
# userbot/modules/admin.py
# Group admin tools:
# .mute .unmute .ban .unban
# .kick .promote .demote
# .pin .unpin .purge
# =========================

from telethon import events
from telethon.tl.functions.channels import (
    EditBannedRequest, EditAdminRequest,
    GetParticipantRequest
)
from telethon.tl.types import (
    ChatBannedRights, ChatAdminRights
)


MUTE_RIGHTS  = ChatBannedRights(until_date=None, send_messages=True)
BAN_RIGHTS   = ChatBannedRights(until_date=None, view_messages=True)
UNBAN_RIGHTS = ChatBannedRights(until_date=None)

ADMIN_RIGHTS = ChatAdminRights(
    change_info=True, post_messages=True,
    edit_messages=True, delete_messages=True,
    ban_users=True, invite_users=True,
    pin_messages=True, add_admins=False
)


async def _get_target(event):
    """Return target user from reply or mention."""
    if event.is_reply:
        msg = await event.get_reply_message()
        return await event.client.get_entity(msg.sender_id)
    parts = event.raw_text.split(maxsplit=1)
    if len(parts) > 1:
        return await event.client.get_entity(parts[1].strip())
    return None


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.mute$"))
    async def mute(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditBannedRequest(event.chat_id, user.id, MUTE_RIGHTS))
        await event.reply(f"🔇 {user.first_name} muted.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.unmute$"))
    async def unmute(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditBannedRequest(event.chat_id, user.id, UNBAN_RIGHTS))
        await event.reply(f"🔊 {user.first_name} unmuted.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.ban$"))
    async def ban(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditBannedRequest(event.chat_id, user.id, BAN_RIGHTS))
        await event.reply(f"🚫 {user.first_name} banned.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.unban$"))
    async def unban(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditBannedRequest(event.chat_id, user.id, UNBAN_RIGHTS))
        await event.reply(f"✅ {user.first_name} unbanned.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.kick$"))
    async def kick(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        kick_rights = ChatBannedRights(until_date=None, view_messages=True)
        await client(EditBannedRequest(event.chat_id, user.id, kick_rights))
        await client(EditBannedRequest(event.chat_id, user.id, UNBAN_RIGHTS))
        await event.reply(f"👢 {user.first_name} kicked.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.promote$"))
    async def promote(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditAdminRequest(event.chat_id, user.id, ADMIN_RIGHTS, rank="Admin"))
        await event.reply(f"👑 {user.first_name} promoted to admin.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.demote$"))
    async def demote(event):
        if not event.is_group: return await event.reply("❌ Group only")
        user = await _get_target(event)
        if not user: return await event.reply("❌ Reply to a user or give username")
        await client(EditAdminRequest(
            event.chat_id, user.id,
            ChatAdminRights(), rank=""
        ))
        await event.reply(f"⬇️ {user.first_name} demoted.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.pin$"))
    async def pin(event):
        if not event.is_reply: return await event.reply("❌ Reply to a message to pin")
        msg = await event.get_reply_message()
        await client.pin_message(event.chat_id, msg.id, notify=False)
        await event.reply("📌 Message pinned.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.unpin$"))
    async def unpin(event):
        await client.unpin_message(event.chat_id)
        await event.reply("📌 Message unpinned.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.purge$"))
    async def purge(event):
        if not event.is_reply:
            return await event.reply("❌ Reply to the message to start purge from")
        replied = await event.get_reply_message()
        ids = list(range(replied.id, event.id + 1))
        await client.delete_messages(event.chat_id, ids)
