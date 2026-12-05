# =========================
# userbot/modules/filter_words.py
# .filter <word> <reply>
# .filters
# .delfilter <word>
# Auto-replies on trigger words
# =========================

from telethon import events
from database.mongo import _db

filters_col = _db["filters"]

_cache: dict = {}   # chat_id -> {word: reply}


async def _load(chat_id):
    _cache[chat_id] = {}
    async for doc in filters_col.find({"chat_id": chat_id}):
        _cache[chat_id][doc["word"]] = doc["reply"]


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.filter (\S+) (.+)"))
    async def add_filter(event):
        word  = event.pattern_match.group(1).lower()
        reply = event.pattern_match.group(2)
        await filters_col.update_one(
            {"chat_id": event.chat_id, "word": word},
            {"$set": {"reply": reply}},
            upsert=True
        )
        _cache.setdefault(event.chat_id, {})[word] = reply
        await event.reply(f"✅ Filter `{word}` saved.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.filters$"))
    async def list_filters(event):
        await _load(event.chat_id)
        words = list(_cache.get(event.chat_id, {}).keys())
        if words:
            await event.reply("📋 **Filters:**\n" + "\n".join(f"• `{w}`" for w in words))
        else:
            await event.reply("ℹ️ No filters here.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.delfilter (\S+)"))
    async def del_filter(event):
        word = event.pattern_match.group(1).lower()
        await filters_col.delete_one({"chat_id": event.chat_id, "word": word})
        _cache.get(event.chat_id, {}).pop(word, None)
        await event.reply(f"🗑 Filter `{word}` removed.")

    @client.on(events.NewMessage(incoming=True))
    async def check_filter(event):
        chat_id = event.chat_id
        if chat_id not in _cache:
            await _load(chat_id)
        text = (event.raw_text or "").lower()
        for word, reply in _cache.get(chat_id, {}).items():
            if word in text:
                await event.reply(reply)
                break
