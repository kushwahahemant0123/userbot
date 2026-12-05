# =========================
# userbot/modules/notes.py
# .note <name> <text>
# .get <name>
# .notes
# .delnote <name>
# Per-chat notes stored in DB
# =========================

from telethon import events
from database.mongo import _db

notes_col = _db["notes"]


async def _save(chat_id, name, text):
    await notes_col.update_one(
        {"chat_id": chat_id, "name": name},
        {"$set": {"text": text}},
        upsert=True
    )

async def _get(chat_id, name):
    doc = await notes_col.find_one({"chat_id": chat_id, "name": name})
    return doc["text"] if doc else None

async def _del(chat_id, name):
    await notes_col.delete_one({"chat_id": chat_id, "name": name})

async def _list(chat_id):
    return [d["name"] async for d in notes_col.find({"chat_id": chat_id})]


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.note (\w+) (.+)"))
    async def save_note(event):
        name = event.pattern_match.group(1)
        text = event.pattern_match.group(2)
        await _save(event.chat_id, name, text)
        await event.reply(f"📝 Note `{name}` saved!")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.get (\w+)"))
    async def get_note(event):
        name = event.pattern_match.group(1)
        text = await _get(event.chat_id, name)
        if text:
            await event.reply(f"📌 **{name}**\n\n{text}")
        else:
            await event.reply(f"❌ Note `{name}` not found.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.notes$"))
    async def list_notes(event):
        names = await _list(event.chat_id)
        if names:
            await event.reply("📋 **Notes:**\n" + "\n".join(f"• `{n}`" for n in names))
        else:
            await event.reply("ℹ️ No notes saved here.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.delnote (\w+)"))
    async def del_note(event):
        name = event.pattern_match.group(1)
        await _del(event.chat_id, name)
        await event.reply(f"🗑 Note `{name}` deleted.")
