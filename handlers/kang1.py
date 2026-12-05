"""
handlers/kangbot.py
────────────────────────────────────────────────────────────────
Telegram Bot handler: "/kang" command

Conversation flow
──────────────────
  User: /kang  (reply to sticker)  OR  /kang <url>
    ↓
  Bot:  "Send pack title"
    ↓
  User: My Pack
    ↓
  Bot:  [Yes] [No]  — "Do you want a custom link?"
    ↓
  Yes → Bot: "Send link or short name"
        User: https://t.me/addstickers/MyStickers  OR  MyStickers
        Creates: MyStickers_by_aviuserhostbot
  No  → Creates: <random8hex>_by_aviuserhostbot
    ↓
  Title: My Pack :: @tks_updates
  Link:  https://t.me/addstickers/MyStickers_by_aviuserhostbot

Registration
─────────────
    from handlers.kangbot import register
    register(bot)
"""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
from typing import Optional

from telethon import Button, TelegramClient, events
from telethon.tl.types import (
    DocumentAttributeSticker,
    InputStickerSetEmpty,
    MessageMediaDocument,
)

from userbot.modules.features import (
    clone_sticker_pack,
    detect_sticker_type,
    fetch_sticker_set_by_id,
    sanitize_short_name,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Config — edit these to match your deployment
# ─────────────────────────────────────────────────────────────────────────────

CHANNEL_TAG   = "@tks_updates"   # appended to every pack title
CONVERSATION_TIMEOUT = 60        # seconds to wait for each user reply

# ─────────────────────────────────────────────────────────────────────────────
# Per-user conversation state machine
#
# States
# ───────
#   "await_title"      — sent sticker, waiting for title input
#   "await_custom"     — title received, waiting for [Yes]/[No] button press
#   "await_short_name" — user chose Yes, waiting for custom short_name input
#
# _sessions[user_id] = {
#     "state"       : str,
#     "short_name"  : str,          # source pack short_name
#     "title"       : str | None,   # user-provided title
#     "status_id"   : int,          # message id to edit for progress
#     "chat_id"     : int,
#     "timer"       : asyncio.Task, # auto-expiry task
# }
# ─────────────────────────────────────────────────────────────────────────────

_sessions: dict[int, dict] = {}

# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_sticker_doc(message):
    """Return (Document, DocumentAttributeSticker) or (None, None)."""
    media = getattr(message, "media", None)
    if not isinstance(media, MessageMediaDocument):
        return None, None
    doc = getattr(media, "document", None)
    if not doc:
        return None, None
    for attr in doc.attributes:
        if isinstance(attr, DocumentAttributeSticker):
            return doc, attr
    return None, None


def _pack_short_name_from_attr(sticker_attr: DocumentAttributeSticker) -> Optional[str]:
    """Extract pack short_name from sticker attribute, or None."""
    ss = getattr(sticker_attr, "stickerset", None)
    if ss is None or isinstance(ss, InputStickerSetEmpty):
        return None
    return getattr(ss, "short_name", None)


def _extract_short_name(text: str) -> Optional[str]:
    """
    Parse a user-supplied custom link/name into a raw short_name.

    Accepts:
      https://t.me/addstickers/MyStickers
      http://t.me/addstickers/MyStickers
      t.me/addstickers/MyStickers
      MyStickers
    """
    text = text.strip()
    m = re.match(r'(?:https?://)?t\.me/addstickers/([A-Za-z0-9_]{1,64})', text)
    if m:
        return m.group(1)
    if re.match(r'^[A-Za-z0-9_]{1,64}$', text):
        return text
    return None


def _random_short_name() -> str:
    """Generate a random 8-character hex short_name base."""
    return secrets.token_hex(4)   # e.g. "a8d7f2c1"


def _make_title(user_title: str) -> str:
    """Append channel tag to user title."""
    return f"{user_title} :: {CHANNEL_TAG}"


async def _safe_edit(bot: TelegramClient, chat_id: int, msg_id: int, text: str, buttons=None):
    """Edit a message, silently ignoring not-modified errors."""
    try:
        await bot.edit_message(chat_id, msg_id, text, buttons=buttons, parse_mode="md")
    except Exception as e:
        if "not modified" not in str(e).lower():
            log.warning("edit_message failed (chat=%s msg=%s): %s", chat_id, msg_id, e)


def _cancel_timer(user_id: int):
    """Cancel the auto-expiry task for a session if it exists."""
    sess = _sessions.get(user_id)
    if sess and sess.get("timer") and not sess["timer"].done():
        sess["timer"].cancel()


async def _expire_session(bot: TelegramClient, user_id: int, source_short: str, delay: int):
    """Auto-cancel a session after *delay* seconds of inactivity."""
    await asyncio.sleep(delay + 5)
    sess = _sessions.get(user_id)
    if sess and sess.get("short_name") == source_short:
        _sessions.pop(user_id, None)
        try:
            await bot.edit_message(
                sess["chat_id"], sess["status_id"],
                "⏰ Timed out. Use /kang again to retry.",
                buttons=None,
            )
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# Clone runner (shared by all paths)
# ─────────────────────────────────────────────────────────────────────────────

async def _run_clone(
    bot: TelegramClient,
    user_id: int,
    username: str,
    source_short: str,
    user_title: str,
    base_short_name: str,
    chat_id: int,
    status_id: int,
):
    """
    Build final title, run clone_sticker_pack, edit status with result.
    Called once all conversation steps are complete.
    """
    final_title = _make_title(user_title)

    await _safe_edit(
        bot, chat_id, status_id,
        f"🔄 Cloning `{source_short}` …\n"
        f"📛 Title: **{final_title}**\n"
        f"🆔 Short name: `{base_short_name}`\n\n"
        "⏳ Please wait…",
    )

    last_edit = [0.0]

    async def on_progress(text: str):
        now = asyncio.get_event_loop().time()
        if now - last_edit[0] >= 2.0 or any(x in text for x in ("🎉", "✅", "❌")):
            await _safe_edit(bot, chat_id, status_id, text)
            last_edit[0] = now

    try:
        urls = await clone_sticker_pack(
            client=bot,
            source_short_name=source_short,
            new_title=final_title,
            new_short_name=base_short_name,
            bot_user_id=user_id,
            progress_cb=on_progress,
        )
    except ValueError as e:
        await _safe_edit(bot, chat_id, status_id, f"❌ Error: {e}")
        return
    except Exception as e:
        log.exception("clone_sticker_pack failed (user=%d)", user_id)
        await _safe_edit(bot, chat_id, status_id, f"❌ Unexpected error: {e}")
        return

    if len(urls) == 1:
        result = (
            f"✅ **Pack cloned!**\n\n"
            f"👤 Owner: [{username}](tg://user?id={user_id})\n"
            f"📛 Title: **{final_title}**\n"
            f"🔗 {urls[0]}"
        )
    else:
        links = "\n".join(f"  Part {i+1}: {u}" for i, u in enumerate(urls))
        result = (
            f"✅ **Cloned into {len(urls)} parts**\n\n"
            f"👤 Owner: [{username}](tg://user?id={user_id})\n"
            f"📛 Title: **{final_title}**\n"
            f"🔗 Links:\n{links}"
        )

    await _safe_edit(bot, chat_id, status_id, result)
    log.info("kang done: %s → %s (user=%d)", source_short, urls, user_id)


# ─────────────────────────────────────────────────────────────────────────────
# Registration
# ─────────────────────────────────────────────────────────────────────────────

def register(bot: TelegramClient):
    """Register all /kang handlers on *bot*."""

    # ── Step 1: /kang ─────────────────────────────────────────────────────────
    @bot.on(events.NewMessage(incoming=True, pattern=r"^/kang(?:\s+(.+))?$"))
    async def cmd_kang(event: events.NewMessage.Event):
        """
        /kang             — reply to a sticker
        /kang <url>       — provide sticker pack URL directly
        """
        user_id = event.sender_id
        chat_id = event.chat_id
        url_arg = event.pattern_match.group(1)   # may be None

        source_short: Optional[str] = None

        # ── Path A: URL argument ────────────────────────────────────────────
        if url_arg:
            source_short = _extract_short_name(url_arg.strip())
            if not source_short:
                await event.reply(
                    "❌ Invalid URL.\n"
                    "Send a valid pack link like:\n"
                    "`https://t.me/addstickers/PackName`"
                )
                return

        # ── Path B: reply to sticker ────────────────────────────────────────
        elif event.is_reply:
            replied = await event.get_reply_message()
            doc, sticker_attr = _get_sticker_doc(replied)

            if doc is None:
                await event.reply("❌ Reply to a **sticker** to use /kang.")
                return

            source_short = _pack_short_name_from_attr(sticker_attr)

            # Fallback: resolve by ID if no public short_name
            if not source_short:
                ss = getattr(sticker_attr, "stickerset", None)
                pid, phash = getattr(ss, "id", None), getattr(ss, "access_hash", None)
                if pid and phash:
                    try:
                        src = await fetch_sticker_set_by_id(bot, pid, phash)
                        source_short = src.set.short_name
                    except Exception:
                        pass

            if not source_short:
                await event.reply(
                    "❌ This sticker has no public pack.\n"
                    "Try: `/kang https://t.me/addstickers/PackName`"
                )
                return

        # ── Neither ─────────────────────────────────────────────────────────
        else:
            await event.reply(
                "ℹ️ **Usage:**\n"
                "• Reply to a sticker with `/kang`\n"
                "• Or send `/kang https://t.me/addstickers/PackName`"
            )
            return

        # ── Cancel any existing session for this user ───────────────────────
        _cancel_timer(user_id)
        _sessions.pop(user_id, None)

        # ── Ask for title ───────────────────────────────────────────────────
        prompt = await event.reply(
            f"📦 Source: `{source_short}`\n\n"
            "✏️ **Send the pack title** (e.g. `My Pack`):"
        )

        timer = asyncio.ensure_future(
            _expire_session(bot, user_id, source_short, CONVERSATION_TIMEOUT)
        )

        _sessions[user_id] = {
            "state":      "await_title",
            "short_name": source_short,
            "title":      None,
            "status_id":  prompt.id,
            "chat_id":    chat_id,
            "timer":      timer,
        }

    # ── Step 2 & 3: capture text replies ──────────────────────────────────────
    @bot.on(events.NewMessage(incoming=True))
    async def capture_reply(event: events.NewMessage.Event):
        """Handles title input and (optionally) custom short_name input."""
        user_id = event.sender_id
        sess    = _sessions.get(user_id)

        if not sess:
            return

        text = (event.text or "").strip()
        if not text or text.startswith("/"):
            return

        state   = sess["state"]
        chat_id = sess["chat_id"]

        # ── State: waiting for title ────────────────────────────────────────
        if state == "await_title":
            if len(text) > 64:
                await bot.send_message(chat_id, "❌ Title too long (max 64 chars). Try again:")
                return

            sess["title"] = text
            sess["state"] = "await_custom"

            # Reset timer
            _cancel_timer(user_id)
            timer = asyncio.ensure_future(
                _expire_session(bot, user_id, sess["short_name"], CONVERSATION_TIMEOUT)
            )
            sess["timer"] = timer

            await _safe_edit(
                bot, chat_id, sess["status_id"],
                f"📛 Title: **{text}**\n\n"
                "🔗 Do you want a **custom link** for your pack?",
                buttons=[
                    [Button.inline("✅ Yes, custom link", b"kang_yes"),
                     Button.inline("🎲 No, random link", b"kang_no")],
                ],
            )

        # ── State: waiting for custom short_name ────────────────────────────
        elif state == "await_short_name":
            raw_short = _extract_short_name(text)
            if not raw_short:
                await bot.send_message(
                    chat_id,
                    "❌ Invalid format. Send a short name like `MyStickers` "
                    "or a full link `https://t.me/addstickers/MyStickers`:"
                )
                return

            _cancel_timer(user_id)
            _sessions.pop(user_id, None)

            me       = await bot.get_me()
            bot_user = me.username or f"bot{me.id}"
            base     = sanitize_short_name(raw_short, bot_user)

            sender   = await event.get_sender()
            uname    = getattr(sender, "username", None) or f"user{user_id}"

            await _run_clone(
                bot, user_id, uname,
                sess["short_name"], sess["title"],
                base, chat_id, sess["status_id"],
            )

    # ── Step 3 (button path): [Yes] / [No] callback ───────────────────────────
    @bot.on(events.CallbackQuery(data=re.compile(b"^kang_(yes|no)$")))
    async def callback_custom_link(event: events.CallbackQuery.Event):
        """Handles the Yes/No inline button press."""
        user_id = event.sender_id
        sess    = _sessions.get(user_id)

        # Always answer the callback to remove the loading spinner
        await event.answer()

        if not sess or sess["state"] != "await_custom":
            return

        choice  = event.data.decode()     # "kang_yes" or "kang_no"
        chat_id = sess["chat_id"]

        # ── No: generate random short_name, clone immediately ───────────────
        if choice == "kang_no":
            _cancel_timer(user_id)
            _sessions.pop(user_id, None)

            me       = await bot.get_me()
            bot_user = me.username or f"bot{me.id}"
            base     = sanitize_short_name(_random_short_name(), bot_user)

            sender   = await event.get_sender()
            uname    = getattr(sender, "username", None) or f"user{user_id}"

            await _run_clone(
                bot, user_id, uname,
                sess["short_name"], sess["title"],
                base, chat_id, sess["status_id"],
            )

        # ── Yes: ask for custom short_name ───────────────────────────────────
        else:
            sess["state"] = "await_short_name"

            _cancel_timer(user_id)
            timer = asyncio.ensure_future(
                _expire_session(bot, user_id, sess["short_name"], CONVERSATION_TIMEOUT)
            )
            sess["timer"] = timer

            await _safe_edit(
                bot, chat_id, sess["status_id"],
                "🔗 **Send your custom link or short name:**\n\n"
                "Examples:\n"
                "• `https://t.me/addstickers/MyStickers`\n"
                "• `MyStickers`\n\n"
                f"Final link will be: `MyStickers_by_{(await bot.get_me()).username}`",
                buttons=None,
            )

