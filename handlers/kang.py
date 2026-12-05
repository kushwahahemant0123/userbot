"""
handlers/kangbot.py
────────────────────────────────────────────────────────────────
Telegram Bot handler: "/kang" command

Usage (in a bot conversation):
  Reply to a sticker, then send:   /kang

The bot will:
  1. Detect the source pack from the replied sticker.
  2. Ask the user for a new pack name via a follow-up message.
  3. Clone every sticker in the source pack into a new pack
     owned by the requesting user.
  4. Auto-split if the pack exceeds Telegram limits.
  5. Send live progress edits to the user.
  6. Reply with the final t.me/addstickers/... link.

Registration
─────────────
Call register(bot) once after creating your bot TelegramClient:

    from handlers import kangbot
    kangbot.register(bot)

Note on bot ownership
──────────────────────
Telegram requires sticker packs to be owned by a *user*, not a bot.
The CreateStickerSetRequest.user_id must be the ID of the human user
requesting the clone, obtained from the incoming event.sender_id.
"""

from __future__ import annotations

from utils import errors
import asyncio
import logging
from typing import Optional

from telethon import TelegramClient, events
from telethon.tl.types import (
    DocumentAttributeSticker,
    InputStickerSetEmpty,
    MessageMediaDocument,
)

from userbot.modules.features import (
    UserFacingError,
    StickerType,
    clone_sticker_pack,
    detect_sticker_type,
    fetch_sticker_set_by_id,
    make_unique_short_name,
    sanitize_short_name,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Per-user conversation state
# Keyed by user_id — stores the pending clone context while we wait for
# the user to reply with a pack name.
# ─────────────────────────────────────────────────────────────────────────────

_pending: dict[int, dict] = {}
# Structure:
#   _pending[user_id] = {
#       "short_name"  : str,          # source pack short_name
#       "stype"       : str,          # StickerType constant
#       "status_id"   : int,          # message id of the "waiting" status msg
#       "chat_id"     : int,
#   }


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_sticker_doc(message):
    """
    Extract (Document, DocumentAttributeSticker) from a sticker message.
    Returns (None, None) if the message is not a sticker.
    """
    media = getattr(message, "media", None)
    if not isinstance(media, MessageMediaDocument):
        return None, None
    doc = getattr(media, "document", None)
    if doc is None:
        return None, None
    for attr in doc.attributes:
        if isinstance(attr, DocumentAttributeSticker):
            return doc, attr
    return None, None


def _get_pack_short_name(sticker_attr: DocumentAttributeSticker) -> Optional[str]:
    """Return the pack short_name from a sticker attribute, or None."""
    stickerset = getattr(sticker_attr, "stickerset", None)
    if stickerset is None or isinstance(stickerset, InputStickerSetEmpty):
        return None
    return getattr(stickerset, "short_name", None)


async def _safe_edit(bot: TelegramClient, chat_id: int, msg_id: int, text: str):
    """Edit a message silently, ignoring not-modified errors."""
    try:
        await bot.edit_message(chat_id, msg_id, text)
    except Exception as e:
        if "not modified" not in str(e).lower():
            log.warning("Edit failed (chat=%s msg=%s): %s", chat_id, msg_id, e)


# ─────────────────────────────────────────────────────────────────────────────
# Registration
# ─────────────────────────────────────────────────────────────────────────────

def register(bot: TelegramClient):
    """
    Register all /kang-related handlers on *bot*.

    Two handlers are registered:
      1. /kang  — initiates the flow (must be a reply to a sticker).
      2. A catch-all for pending users — captures the pack name reply.
    """

    # ── Handler 1: /kang ─────────────────────────────────────────────────────
    @bot.on(events.NewMessage(incoming=True, pattern=r"^/kang$"))
    async def cmd_kang(event: events.NewMessage.Event):
        """
        /kang — initiates sticker pack cloning.
        Must be sent as a reply to a sticker.
        """
        user_id = event.sender_id
        chat_id = event.chat_id

        # ── Guard: must be a reply ──────────────────────────────────────────
        if not event.is_reply:
            await event.reply("❌ Please reply to a sticker to use /kang.")
            return

        replied = await event.get_reply_message()
        doc, sticker_attr = _get_sticker_doc(replied)

        if doc is None:
            await event.reply("❌ The replied message is not a sticker.")
            return

        # ── Detect pack ─────────────────────────────────────────────────────
        short_name = _get_pack_short_name(sticker_attr)

        if not short_name:
            # Try resolving via ID-based lookup
            stickerset = getattr(sticker_attr, "stickerset", None)
            pack_id    = getattr(stickerset, "id", None)
            pack_hash  = getattr(stickerset, "access_hash", None)
            if pack_id and pack_hash:
                try:
                    src_full   = await fetch_sticker_set_by_id(bot, pack_id, pack_hash)
                    short_name = src_full.set.short_name
                except Exception:
                    pass

        if not short_name:
            await event.reply(
                "❌ This sticker has no associated pack — cannot clone.\n"
                "Only stickers that belong to a named pack can be cloned."
            )
            return

        stype = detect_sticker_type(doc)

        # ── Prompt user for new pack name ────────────────────────────────────
        prompt_msg = await event.reply(
            f"📦 Source pack: `{short_name}`\n"
            f"📝 Type: **{stype}**\n\n"
            "✏️ **Reply with the new pack name** (title) within 60 seconds.\n"
            "I will clone all stickers into a new pack owned by you."
        )

        # Store context so the next message handler can pick it up
        _pending[user_id] = {
            "short_name": short_name,
            "stype":      stype,
            "status_id":  prompt_msg.id,
            "chat_id":    chat_id,
        }

        # Auto-expire the pending state after 60 s if user never replies
        async def _expire():
            await asyncio.sleep(65)
            if user_id in _pending and _pending[user_id]["short_name"] == short_name:
                _pending.pop(user_id, None)
                try:
                    await bot.edit_message(
                        chat_id, prompt_msg.id,
                        "⏰ Timed out. Send /kang again to retry."
                    )
                except Exception:
                    pass

        asyncio.ensure_future(_expire())

    # ── Handler 2: capture the pack name reply ────────────────────────────────
    @bot.on(events.NewMessage(incoming=True))
    async def capture_pack_name(event: events.NewMessage.Event):
        """
        Catches the user's reply containing the desired new pack name.
        Only fires when the user has an active pending clone request.
        """
        user_id = event.sender_id
        if user_id not in _pending:
            return

        # Ignore commands (the user might type /cancel etc.)
        text = (event.text or "").strip()
        if not text or text.startswith("/"):
            return

        ctx = _pending.pop(user_id)
        short_name = ctx["short_name"]
        chat_id    = ctx["chat_id"]
        status_id  = ctx["status_id"]

        new_title = text

        # ── Resolve sender's username for short_name ──────────────────────────
        sender = await event.get_sender()
        username = getattr(sender, "username", None) or f"user{user_id}"

        # Retrieve bot's own username for the _by_<bot> suffix
        me = await bot.get_me()
        bot_username = me.username or f"bot{me.id}"

        base_short = sanitize_short_name(new_title, bot_username)

        # ── Update status ─────────────────────────────────────────────────────
        await _safe_edit(
            bot, chat_id, status_id,
            f"🔄 Cloning **{short_name}** → **{new_title}** …\n"
            f"🆔 Short name: `{base_short}`\n\n"
            "⏳ This may take a moment, please wait…"
        )

        last_update = [0.0]

        async def on_progress(text: str):
            """Throttle edits to once per 2 s."""
            now = asyncio.get_event_loop().time()
            if now - last_update[0] >= 2.0 or "🎉" in text or "❌" in text:
                await _safe_edit(bot, chat_id, status_id, text)
                last_update[0] = now

        # ── Clone ─────────────────────────────────────────────────────────────
        # NOTE: user_id here is the *requesting user's* Telegram ID.
        # Telegram assigns pack ownership to this user.
        try:
            urls = await clone_sticker_pack(
                client=bot,
                source_short_name=short_name,
                new_title=new_title,
                new_short_name=base_short,
                bot_user_id=user_id,
                progress_cb=on_progress,
            )
        except UserFacingError as e:
            await _safe_edit(bot, chat_id, status_id, f"❌ {e}")
            return
        except Exception as e:
            log.exception("Unexpected error in capture_pack_name (user=%d)", user_id)
            await errors.report("kang", e, user_id)
            await _safe_edit(bot, chat_id, status_id,
                             "❌ Something went wrong while copying the pack. Please try again later.")
            return

        # ── Final result ──────────────────────────────────────────────────────
        if len(urls) == 1:
            result = (
                f"✅ **Pack cloned successfully!**\n\n"
                f"👤 Owner: [{username}](tg://user?id={user_id})\n"
                f"📛 Title: **{new_title}**\n"
                f"🔗 Link: {urls[0]}"
            )
        else:
            links = "\n".join(f"  Part {i+1}: {u}" for i, u in enumerate(urls))
            result = (
                f"✅ **Pack cloned into {len(urls)} parts!**\n\n"
                f"👤 Owner: [{username}](tg://user?id={user_id})\n"
                f"📛 Title: **{new_title}**\n"
                f"🔗 Links:\n{links}"
            )

        await _safe_edit(bot, chat_id, status_id, result)
        log.info("kang complete (bot): %s → %s (user=%d)", short_name, urls, user_id)

