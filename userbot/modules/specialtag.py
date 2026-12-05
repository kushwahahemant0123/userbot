# ======================================
# userbot/modules/specialtag.py
# .randomtag/.rstop  .vctag/.vcstop
# .gntag/.gnstop     .gmtag/.gmstop
# .shtag/.shtop
# ======================================

import asyncio
import random
from telethon import events
from utils.state import (
    running_randomtag, running_vctag,
    running_gntag, running_gmtag, running_shtag
)


def _key(e): return (e.chat_id, e.sender_id)

async def _members(client, chat_id):
    async for u in client.iter_participants(chat_id):
        if not u.bot and not u.deleted:
            yield u

def _mention(u):
    return f"@{u.username}" if u.username else f"[{u.first_name}](tg://user?id={u.id})"


RANDOM_MSGS = [
    "How are you doing? 😄", "We were just thinking of you! 💭",
    "Hello sunshine ☀️", "Say something, friend 💬",
    "Ping! 🏓", "Wassup? 🤙", "Miss you here! 💫",
    "You've been summoned 🧙", "Attention please! 📣",
    "Please reply at least once 😅"
]

VC_MSGS = [
    "🎙 Join the voice chat!", "🔊 Come join the VC!",
    "📞 Call waiting for you!", "🎤 Mic on, the VC is live!",
    "🎵 Music is playing in the VC, come join!"
]

GN_MSGS = [
    "🌙 Good Night! Sweet dreams ✨",
    "😴 Time to sleep, see you tomorrow 🌟",
    "🌛 Sleep well all night, Good Night 💤",
    "🌜 Have a peaceful night! 🙏",
    "✨ Drift off into dreamland — Good Night! 🌙"
]

GM_MSGS = [
    "🌅 Good Morning! New day, new energy ☀️",
    "☕ Grab some tea and start your day! 🌸",
    "🌞 Wake up! The world is waiting for you 💪",
    "🌻 This morning's light is for you — Good Morning! 🙏",
    "⚡ Rise and shine! 🌄"
]

SHAYARI_MSGS = [
    "🌹 There is a path from heart to heart,\nThose we meet stay in our memory... 💫",
    "✨ Life is a lovely journey,\nWho knows what tomorrow will bring... 🌙",
    "💎 We got lost in the shadows of time,\nYet in my heart it is still you... 🌸",
    "🔥 Love is a light, my dear,\nThat brightens the darkness of the heart... ⚡",
    "🌊 There is a whole world in your eyes,\nJust looking at you is my prayer... 🌹"
]


async def _run_tag(client, event, flag_dict, messages):
    if not event.is_group:
        return await event.reply("❌ Group only")
    key = _key(event)
    flag_dict[key] = True
    count = 0
    await event.reply("📢 Tagging started...")
    async for u in _members(client, event.chat_id):
        if not flag_dict.get(key):
            break
        try:
            msg = random.choice(messages)
            await client.send_message(
                event.chat_id,
                f"{_mention(u)}\n{msg}",
                parse_mode="md"
            )
            count += 1
            await asyncio.sleep(3)
        except Exception:
            pass
    await event.reply(f"✅ Done — {count} tagged.")


def register(client):

    # ── .randomtag / .rstop ───────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.randomtag$"))
    async def randomtag(event):
        await _run_tag(client, event, running_randomtag, RANDOM_MSGS)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.rstop$"))
    async def rstop(event):
        if not event.is_group: return await event.reply("❌ Group only")
        running_randomtag[_key(event)] = False
        await event.reply("🛑 RandomTag stopped.")

    # ── .vctag / .vcstop ─────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.vctag$"))
    async def vctag(event):
        await _run_tag(client, event, running_vctag, VC_MSGS)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.vcstop$"))
    async def vcstop(event):
        if not event.is_group: return await event.reply("❌ Group only")
        running_vctag[_key(event)] = False
        await event.reply("🛑 VcTag stopped.")

    # ── .gntag / .gnstop ─────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.gntag$"))
    async def gntag(event):
        await _run_tag(client, event, running_gntag, GN_MSGS)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.gnstop$"))
    async def gnstop(event):
        if not event.is_group: return await event.reply("❌ Group only")
        running_gntag[_key(event)] = False
        await event.reply("🛑 GoodNight tagging stopped.")

    # ── .gmtag / .gmstop ─────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.gmtag$"))
    async def gmtag(event):
        await _run_tag(client, event, running_gmtag, GM_MSGS)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.gmstop$"))
    async def gmstop(event):
        if not event.is_group: return await event.reply("❌ Group only")
        running_gmtag[_key(event)] = False
        await event.reply("🛑 GoodMorning tagging stopped.")

    # ── .shtag / .shtop ──────────────────────
    @client.on(events.NewMessage(outgoing=True, pattern=r"\.shtag$"))
    async def shtag(event):
        await _run_tag(client, event, running_shtag, SHAYARI_MSGS)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.shtop$"))
    async def shtop(event):
        if not event.is_group: return await event.reply("❌ Group only")
        running_shtag[_key(event)] = False
        await event.reply("🛑 Shayari tagging stopped.")
