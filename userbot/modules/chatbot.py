# =========================
# userbot/modules/chatbot.py
# =========================

import asyncio
import logging
import time
import aiohttp
from telethon import events
from telethon.tl.types import PeerUser, PeerChat, PeerChannel

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MAX_HIST  = 20

# ── Trigger words for AI mode ─────────────────────────────────────────────────
AI_TRIGGER_WORDS = [
    "hello", "hi", "hey", "hii", "helo",
     "bhai", "yaar",
    "kya", "kaise", "karo", "batao", "help",
]

# ── Persona builder (dynamic name inject) ─────────────────────────────────────
def build_persona(persona: str, name: str) -> str:
    if persona == "girl":
        return (
            f"Your name is {name}. "
            "You are a sweet, caring and friendly Indian girl. "
            "Reply in the same language as the user. "
            "Use Hindi, Hinglish or English naturally. "
            "Keep replies short (1-3 lines maximum). "
            "Use at most ONE emoji occasionally. "
            "Do not spam emojis. "
            "Be natural, casual and human-like. "
            "Avoid long explanations unless specifically requested. "
            "Never sound robotic. "
            "Never reveal you are an AI unless directly asked."
        )
    else:
        return (
            f"Your name is {name}. "
            "You are a confident, friendly and witty Indian guy. "
            "Reply in the same language as the user. "
            "Use Hindi, Hinglish or English naturally. "
            "Keep replies short (1-3 lines maximum). "
            "Use at most ONE emoji occasionally. "
            "Do not spam emojis. "
            "Avoid long explanations unless specifically requested. "
            "Be natural and conversational. "
            "Never reveal you are an AI unless directly asked."
        )

DEFAULT_NAMES = {"girl": "Aanya", "boy": "Aryan"}

# ── Global state ───────────────────────────────────────────────────────────────
# {
#   owner_id: {
#     "enabled":     bool,
#     "persona":     "girl" | "boy",
#     "name":        str,
#     "pm":          bool,
#     "mode":        "mention" | "reply" | "social" | "ai",
#     "delay":       float,   # seconds
#     "cooldown":    int,     # seconds
#     "temperature": float,
#     "group_whitelist": set[int],   # empty = all groups allowed
#     "group_blacklist": set[int],
#   }
# }
_settings: dict[int, dict] = {}

# Per-chat conversation history
_history: dict[int, list] = {}

# Cooldown tracker: { (owner_id, chat_id): last_reply_timestamp }
_cooldowns: dict[tuple, float] = {}

# Track bot's own sent message IDs per chat for reply detection
# { chat_id: set of message ids }
_bot_message_ids: dict[int, set] = {}


def _default_settings() -> dict:
    return {
        "enabled":         False,
        "persona":         "girl",
        "name":            "Aanya",
        "pm":              True,
        "mode":            "social",
        "delay":           2.0,
        "cooldown":        10,
        "temperature":     0.85,
        "group_whitelist": set(),
        "group_blacklist": set(),
    }


def register(client, GROQ_API_KEY: str = ""):

    # ── Util: get owner ────────────────────────────────────────────────────────
    async def owner_id() -> int:
        me = await client.get_me()
        return me.id

    def get_settings(oid: int) -> dict:
        if oid not in _settings:
            _settings[oid] = _default_settings()
        return _settings[oid]

    # ── Util: is_reply_to_bot ──────────────────────────────────────────────────
    def is_reply_to_bot(event) -> bool:
        if not event.reply_to:
            return False
        reply_id = event.reply_to.reply_to_msg_id
        return reply_id in _bot_message_ids.get(event.chat_id, set())

    # ── Util: cooldown check ───────────────────────────────────────────────────
    def is_on_cooldown(oid: int, chat_id: int, cooldown: int) -> bool:
        key = (oid, chat_id)
        last = _cooldowns.get(key, 0)
        return (time.time() - last) < cooldown

    def set_cooldown(oid: int, chat_id: int):
        _cooldowns[(oid, chat_id)] = time.time()

    # ── Util: group allowed ────────────────────────────────────────────────────
    def is_group_allowed(s: dict, chat_id: int) -> bool:
        if chat_id in s["group_blacklist"]:
            return False
        if s["group_whitelist"] and chat_id not in s["group_whitelist"]:
            return False
        return True

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot on girl/boy [custom_name]
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot on (girl|boy)(?:\s+(.+))?$",
        outgoing=True
    ))
    async def chatbot_on(event):
        persona     = event.pattern_match.group(1).lower()
        custom_name = (event.pattern_match.group(2) or "").strip()
        name        = custom_name if custom_name else DEFAULT_NAMES[persona]

        oid = await owner_id()
        s   = get_settings(oid)
        s["enabled"] = True
        s["persona"] = persona
        s["name"]    = name

        emoji = "👧" if persona == "girl" else "👦"
        await event.edit(
            f"🤖 **Chatbot ON** — {name} {emoji}\n\n"
            f"Mode: `{s['mode']}` | PM: `{'ON' if s['pm'] else 'OFF'}`\n"
            f"To turn it off: `.chatbot off`"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot off
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot off$", outgoing=True))
    async def chatbot_off(event):
        oid = await owner_id()
        get_settings(oid)["enabled"] = False
        await event.edit("🤖 **Chatbot OFF**\n\nIt is now off everywhere.")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot persona girl/boy
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot persona (girl|boy)$",
        outgoing=True
    ))
    async def chatbot_persona(event):
        persona = event.pattern_match.group(1).lower()
        oid     = await owner_id()
        s       = get_settings(oid)
        s["persona"] = persona
        # Keep existing name, only change persona
        emoji = "👧" if persona == "girl" else "👦"
        await event.edit(f"🎭 Persona changed to: {persona.capitalize()} {emoji}")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot name <NewName>
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot name (.+)$",
        outgoing=True
    ))
    async def chatbot_name(event):
        new_name = event.pattern_match.group(1).strip()
        oid      = await owner_id()
        get_settings(oid)["name"] = new_name
        await event.edit(f"👤 Bot name changed to: **{new_name}**")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot pm on/off
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot pm (on|off)$",
        outgoing=True
    ))
    async def chatbot_pm(event):
        state = event.pattern_match.group(1) == "on"
        oid   = await owner_id()
        get_settings(oid)["pm"] = state
        label = "ON ✅" if state else "OFF ❌"
        await event.edit(f"📩 PM replies: **{label}**")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot mode mention/reply/social/ai
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot mode (mention|reply|social|ai)$",
        outgoing=True
    ))
    async def chatbot_mode(event):
        mode = event.pattern_match.group(1)
        oid  = await owner_id()
        get_settings(oid)["mode"] = mode

        desc = {
            "mention": "Replies only when mentioned",
            "reply":   "Replies only to replies to your messages",
            "social":  "Mention + Reply (Recommended)",
            "ai":      "Mention + Reply + Trigger words",
        }
        await event.edit(f"⚡ Mode: **{mode}**\n{desc[mode]}")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot delay <seconds>
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot delay (\d+(?:\.\d+)?)$",
        outgoing=True
    ))
    async def chatbot_delay(event):
        delay = float(event.pattern_match.group(1))
        delay = max(0.0, min(delay, 30.0))  # clamp 0–30s
        oid   = await owner_id()
        get_settings(oid)["delay"] = delay
        await event.edit(f"⏱ Typing delay set: **{delay}s**")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot cooldown <seconds>
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot cooldown (\d+)$",
        outgoing=True
    ))
    async def chatbot_cooldown(event):
        cd  = int(event.pattern_match.group(1))
        cd  = max(0, min(cd, 3600))  # clamp 0–1hr
        oid = await owner_id()
        get_settings(oid)["cooldown"] = cd
        await event.edit(f"🛡 Cooldown set: **{cd}s** per chat")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot temp <value>
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot temp (\d+(?:\.\d+)?)$",
        outgoing=True
    ))
    async def chatbot_temp(event):
        temp = float(event.pattern_match.group(1))
        temp = max(0.1, min(temp, 2.0))  # clamp 0.1–2.0
        oid  = await owner_id()
        get_settings(oid)["temperature"] = temp
        await event.edit(f"🌡 Temperature set: **{temp}**")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot group on/off  (current chat)
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot group (on|off)$",
        outgoing=True
    ))
    async def chatbot_group(event):
        action   = event.pattern_match.group(1)
        chat_id  = event.chat_id
        oid      = await owner_id()
        s        = get_settings(oid)

        if action == "on":
            s["group_blacklist"].discard(chat_id)
            s["group_whitelist"].add(chat_id)
            await event.edit(f"✅ Chatbot is now **ON** in this group.\n`{chat_id}`")
        else:
            s["group_whitelist"].discard(chat_id)
            s["group_blacklist"].add(chat_id)
            await event.edit(f"❌ Chatbot is now **OFF** in this group.\n`{chat_id}`")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot groups all   → whitelist clear (reply everywhere)
    # .chatbot groups clear → both lists clear (default: all allowed)
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot groups (all|clear)$",
        outgoing=True
    ))
    async def chatbot_groups(event):
        action = event.pattern_match.group(1)
        oid    = await owner_id()
        s      = get_settings(oid)

        if action == "all":
            s["group_whitelist"].clear()
            await event.edit("🌐 Chatbot is now active in **all groups**.")
        else:
            s["group_whitelist"].clear()
            s["group_blacklist"].clear()
            await event.edit("🔄 Group restrictions **cleared**.")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot blacklist   → blacklist current group
    # .chatbot unblacklist → remove current group from blacklist
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        pattern=r"^\.chatbot (blacklist|unblacklist)$",
        outgoing=True
    ))
    async def chatbot_blacklist(event):
        action  = event.pattern_match.group(1)
        chat_id = event.chat_id
        oid     = await owner_id()
        s       = get_settings(oid)

        if action == "blacklist":
            s["group_blacklist"].add(chat_id)
            s["group_whitelist"].discard(chat_id)
            await event.edit(f"🚫 Group blacklisted.\n`{chat_id}`")
        else:
            s["group_blacklist"].discard(chat_id)
            await event.edit(f"✅ Group removed from the blacklist.\n`{chat_id}`")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot clear  → current chat history
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot clear$", outgoing=True))
    async def chatbot_clear(event):
        oid = await owner_id()

        key = (oid, event.chat_id)
        if key in _history:
            del _history[key]
        await event.edit("🗑 This chat's history was cleared!")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot reset  → all histories
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot reset$", outgoing=True))
    async def chatbot_reset(event):
        for key in list(_history.keys()):
            oid = await owner_id()
            if key[0] == oid:
                del _history[key]
        _bot_message_ids.clear()
        await event.edit("🔄 All chat history cleared!")

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot list  → active chat histories
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot list$", outgoing=True))
    async def chatbot_list(event):
        if not _history:
            await event.edit("📋 No active chat history.")
            return
        lines = ["📋 **Active Chat Histories:**\n"]
        oid = await owner_id()
        for (owner, cid), msgs in _history.items():
            if owner== oid:
                lines.append(f"• `{cid}` — {len(msgs)} messages")
        await event.edit("\n".join(lines))

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot status
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot status$", outgoing=True))
    async def chatbot_status(event):
        oid = await owner_id()
        s   = get_settings(oid)

        state   = "🟢 Enabled" if s["enabled"] else "🔴 Disabled"
        emoji   = "👧" if s["persona"] == "girl" else "👦"
        pm_st   = "ON" if s["pm"] else "OFF"
        wl_cnt  = len(s["group_whitelist"])
        bl_cnt  = len(s["group_blacklist"])
        grp_txt = "All groups" if not wl_cnt else f"{wl_cnt} whitelisted"

        await event.edit(
            f"🤖 **Chatbot Status**\n\n"
            f"{state}\n"
            f"👤 Name: **{s['name']}**\n"
            f"🎭 Persona: **{s['persona'].capitalize()}** {emoji}\n\n"
            f"⚡ Mode: **{s['mode']}**\n"
            f"📩 PM: **{pm_st}**\n"
            f"🌡 Temperature: **{s['temperature']}**\n"
            f"⏱ Delay: **{s['delay']}s**\n"
            f"🛡 Cooldown: **{s['cooldown']}s**\n\n"
            f"🏘 Groups: {grp_txt} | ❌ Blacklisted: {bl_cnt}\n"
            f"💬 Active Histories: **{len(_history)}**"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot ping  → API + config check
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot ping$", outgoing=True))
    async def chatbot_ping(event):
        oid = await owner_id()
        s   = get_settings(oid)

        await event.edit("🏓 Checking Groq API...")

        api_ok = False
        latency = 0.0
        try:
            start = time.time()
            async with aiohttp.ClientSession() as sess:
                async with sess.post(
                    GROQ_URL,
                    headers={
                        "Authorization": f"Bearer {GROQ_API_KEY}",
                        "Content-Type":  "application/json",
                    },
                    json={
                        "model":      "llama-3.3-70b-versatile",
                        "messages":   [{"role": "user", "content": "ping"}],
                        "max_tokens": 5,
                    },
                    timeout=aiohttp.ClientTimeout(total=10),
                ) as resp:
                    api_ok  = resp.status == 200
                    latency = round((time.time() - start) * 1000)
        except Exception as e:
            logger.error(f"Ping error: {e}")

        api_icon = "✅" if api_ok else "❌"
        emoji    = "👧" if s["persona"] == "girl" else "👦"

        await event.edit(
            f"🏓 **Chatbot Ping**\n\n"
            f"Groq API: {api_icon} `{latency}ms`\n"
            f"Mode: **{s['mode']}**\n"
            f"Persona: **{s['name']}** {emoji}\n"
            f"PM: **{'ON' if s['pm'] else 'OFF'}**\n"
            f"Status: **{'🟢 Active' if s['enabled'] else '🔴 Inactive'}**"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # .chatbot help
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.chatbot help$", outgoing=True))
    async def chatbot_help(event):
        await event.edit(
            "🤖 **Chatbot Commands**\n\n"
            "**— On/Off —**\n"
            "`.chatbot on girl` — Aanya persona on\n"
            "`.chatbot on boy` — Aryan persona on\n"
            "`.chatbot on girl Priya` — Custom name\n"
            "`.chatbot off` — Turn off\n\n"
            "**— Persona & Name —**\n"
            "`.chatbot persona girl/boy`\n"
            "`.chatbot name Priya`\n\n"
            "**— Mode —**\n"
            "`.chatbot mode mention` — Only @mention\n"
            "`.chatbot mode reply` — Only replies\n"
            "`.chatbot mode social` — Mention + Reply\n"
            "`.chatbot mode ai` — Mention+Reply+Triggers\n\n"
            "**— PM & Tuning —**\n"
            "`.chatbot pm on/off`\n"
            "`.chatbot delay 2` — Typing delay (sec)\n"
            "`.chatbot cooldown 10` — Spam protection\n"
            "`.chatbot temp 0.85` — AI creativity\n\n"
            "**— Groups —**\n"
            "`.chatbot group on/off` — Current group\n"
            "`.chatbot groups all` — All groups\n"
            "`.chatbot groups clear` — Clear restrictions\n"
            "`.chatbot blacklist` — Block current group\n"
            "`.chatbot unblacklist` — Unblock\n\n"
            "**— History —**\n"
            "`.chatbot clear` — Current chat\n"
            "`.chatbot reset` — All chats\n"
            "`.chatbot list` — Active histories\n\n"
            "**— Info —**\n"
            "`.chatbot status`\n"
            "`.chatbot ping`\n"
            "`.chatbot help`"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Auto-reply: Groups
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        incoming=True,
        func=lambda e: isinstance(e.peer_id, (PeerChat, PeerChannel))
    ))
    async def group_reply(event):
        me = await client.get_me()

        if event.sender_id == me.id:
            return
        
        sender = await event.get_sender()

        if getattr(sender, "bot", False):
            return
        
        oid = await owner_id()
        s   = get_settings(oid)

        if not s["enabled"] or not GROQ_API_KEY:
            return
        if not is_group_allowed(s, event.chat_id):
            return
        if is_on_cooldown(oid, event.chat_id, s["cooldown"]):
            return

        mode          = s["mode"]
        is_mentioned  = event.mentioned
        is_replied    = is_reply_to_bot(event)

        # Mode-based trigger check
        should_reply = False
        if mode == "mention" and is_mentioned:
            should_reply = True
        elif mode == "reply" and is_replied:
            should_reply = True
        elif mode == "social" and (is_mentioned or is_replied):
            should_reply = True
        elif mode == "ai":
            if is_mentioned or is_replied:
                should_reply = True
            else:
                raw = (event.raw_text or "").lower()
                bot_name = s["name"].lower()
                if any(word in raw for word in AI_TRIGGER_WORDS) or bot_name in raw:
                    should_reply = True

        if not should_reply:
            return

        try:
            me   = await client.get_me()
            text = event.raw_text or ""
            if me.username:
                text = text.replace(f"@{me.username}", "").strip()
            if not text:
                text = "hello"

            sender = await event.get_sender()
            name   = getattr(sender, "first_name", "Someone") or "Someone"

            logger.info(f"[Chatbot] Group | {event.chat_id} | {name}: {text}")

            await asyncio.sleep(s["delay"])
            async with client.action(event.chat_id, "typing"):
                reply = await _ask_groq(
                    chat_id=event.chat_id,
                    text=text,
                    sender_name=name,
                    api_key=GROQ_API_KEY,
                    owner_id=oid,
                    temperature=s["temperature"],
                )
            if reply:
                sent = await event.reply(reply)
                set_cooldown(oid, event.chat_id)
                # Track our message id for reply detection
                _bot_message_ids.setdefault(event.chat_id, set()).add(sent.id)

        except Exception as e:
            logger.error(f"[Chatbot] group_reply error: {e}")

    # ─────────────────────────────────────────────────────────────────────────
    # Auto-reply: PM
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(
        incoming=True,
        func=lambda e: isinstance(e.peer_id, PeerUser)
    ))
    async def pm_reply(event):
        me = await client.get_me()

        if event.sender_id == me.id:
            return
        
        sender = await event.get_sender()

        if getattr(sender, "bot", False):
            return
        
        oid = await owner_id()
        s   = get_settings(oid)

        if not s["enabled"] or not s["pm"] or not GROQ_API_KEY:
            return
        if is_on_cooldown(oid, event.chat_id, s["cooldown"]):
            return

        try:
            me = await client.get_me()
            if event.chat_id == me.id:  # Saved Messages
                return

            text = (event.raw_text or "").strip()
            if not text:
                return

            sender = await event.get_sender()
            name   = getattr(sender, "first_name", "Someone") or "Someone"

            logger.info(f"[Chatbot] PM | {event.chat_id} | {name}: {text}")

            await asyncio.sleep(s["delay"])
            async with client.action(event.chat_id, "typing"):
                reply = await _ask_groq(
                    chat_id=event.chat_id,
                    text=text,
                    sender_name=name,
                    api_key=GROQ_API_KEY,
                    owner_id=oid,
                    temperature=s["temperature"],
                )
            if reply:
                sent = await event.reply(reply)
                set_cooldown(oid, event.chat_id)
                _bot_message_ids.setdefault(event.chat_id, set()).add(sent.id)

        except Exception as e:
            logger.error(f"[Chatbot] pm_reply error: {e}")


# ── Core Groq API caller ───────────────────────────────────────────────────────

async def _ask_groq(
    chat_id:     int,
    text:        str,
    sender_name: str,
    api_key:     str,
    owner_id:    int,
    temperature: float = 0.85,
) -> str | None:

    history_key = (owner_id, chat_id)
    history = _history.setdefault(history_key, [])
    history.append({"role": "user", "content": f"{sender_name}: {text}"})

    if len(history) > MAX_HIST:
        _history[history_key] = history[-MAX_HIST:]
        history = _history[history_key]

    s       = _settings.get(owner_id, _default_settings())
    persona = s.get("persona", "girl")
    name    = s.get("name", DEFAULT_NAMES[persona])

    messages = [{"role": "system", "content": build_persona(persona, name)}]
    messages.extend(history)

    try:
        async with aiohttp.ClientSession() as sess:
            async with sess.post(
                GROQ_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type":  "application/json",
                },
                json={
                    "model":       "llama-3.3-70b-versatile",
                    "messages":    messages,
                    "max_tokens":  300,
                    "temperature": temperature,
                },
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                if resp.status == 200:
                    data  = await resp.json()
                    reply = data["choices"][0]["message"]["content"].strip()
                    history.append({"role": "assistant", "content": reply})
                    return reply
                else:
                    err = await resp.text()
                    logger.error(f"[Chatbot] Groq {resp.status}: {err}")
                    return None

    except Exception as e:
        logger.error(f"[Chatbot] Groq error: {e}")
        return None
