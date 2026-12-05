"""
userbot/modules/features.py
────────────────────────────────────────────────────────────────
Shared sticker-cloning utilities used by both the userbot module
(kanguser.py) and the bot handler (kangbot.py).

Responsibilities
─────────────────
• Detect sticker type  (static / animated TGS / video WEBM)
• Fetch every document in the source StickerSet via MTProto
• Upload & register each sticker into a brand-new StickerSet
• Auto-split when Telegram limits are hit
• FloodWait handling & detailed progress callbacks
• Unique short_name / title helpers

Telegram sticker pack limits (as of 2024)
───────────────────────────────────────────
  Static   : 120 stickers per pack
  Animated : 50  stickers per pack
  Video    : 50  stickers per pack

MTProto methods used
─────────────────────
  messages.GetStickerSet   – fetch source pack metadata + documents
  stickers.CreateStickerSet – create the new pack (first batch)
  stickers.AddStickerToSet  – append remaining stickers
"""

from __future__ import annotations

import asyncio
import io
import logging
import random
import string
import time
from typing import AsyncGenerator, Callable, Optional

from telethon import TelegramClient
from telethon.errors import (
    FloodWaitError,
    StickerDocumentInvalidError,
    StickerEmojiInvalidError,
    StickerFileInvalidError,
    StickerIdInvalidError,
    StickerInvalidError,
    StickerMimeInvalidError,
    StickersTooMuchError,
    StickersetInvalidError,
)
from telethon.tl.functions.messages import GetStickerSetRequest
from telethon.tl.functions.stickers import (
    AddStickerToSetRequest,
    CreateStickerSetRequest,
)
from telethon.tl.types import (
    Document,
    DocumentAttributeFilename,
    DocumentAttributeSticker,
    DocumentAttributeVideo,
    InputDocument,
    InputStickerSetID,
    InputStickerSetItem,
    InputStickerSetShortName,
)

log = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

STATIC_LIMIT    = 120   # max stickers in a static pack
ANIMATED_LIMIT  = 120    # max stickers in an animated (.tgs) pack
VIDEO_LIMIT     = 120    # max stickers in a video (.webm) pack

MIME_STATIC     = "image/webp"
MIME_ANIMATED   = "application/x-tgsticker"
MIME_VIDEO      = "video/webm"

DEFAULT_EMOJI   = "🌟"


# ─────────────────────────────────────────────────────────────────────────────
# Type helpers
# ─────────────────────────────────────────────────────────────────────────────

class StickerType:
    STATIC   = "static"
    ANIMATED = "animated"
    VIDEO    = "video"


class UserFacingError(ValueError):
    """Raised for problems that are safe (and useful) to show to the user."""


def detect_sticker_type(document: Document) -> str:
    """Return the StickerType constant for a given Document."""
    mime = getattr(document, "mime_type", "") or ""
    if mime == MIME_ANIMATED:
        return StickerType.ANIMATED
    if mime == MIME_VIDEO:
        return StickerType.VIDEO
    return StickerType.STATIC


def pack_limit_for_type(stype: str) -> int:
    """Return the maximum stickers allowed per pack for *stype*."""
    return {
        StickerType.ANIMATED: ANIMATED_LIMIT,
        StickerType.VIDEO:    VIDEO_LIMIT,
    }.get(stype, STATIC_LIMIT)


def extension_for_type(stype: str) -> str:
    return {
        StickerType.ANIMATED: "tgs",
        StickerType.VIDEO:    "webm",
    }.get(stype, "webp")


# ─────────────────────────────────────────────────────────────────────────────
# Name / short_name utilities
# ─────────────────────────────────────────────────────────────────────────────

def random_suffix(length: int = 5) -> str:
    """Return a random alphanumeric suffix, e.g. 'a3k9x'."""
    return "".join(random.choices(string.ascii_lowercase + string.digits, k=length))


def sanitize_short_name(raw: str, bot_username: str) -> str:
    """
    Build a valid Telegram short_name.
    Rules: 5-64 chars, alphanumeric + underscore, ends with _by_<botusername>.
    """
    cleaned = "".join(c if c.isalnum() or c == "_" else "_" for c in raw)
    cleaned = cleaned.strip("_") or "pack"
    bot_user = bot_username.lower().replace("@", "")
    suffix   = f"_by_{bot_user}"
    max_base = 64 - len(suffix)
    base     = cleaned[:max_base]
    return f"{base}{suffix}"


def make_unique_short_name(base_short: str) -> str:
    """Append a random suffix to guarantee uniqueness."""
    # Insert suffix before the _by_ part so the name stays valid
    if "_by_" in base_short:
        pre, post = base_short.split("_by_", 1)
        return f"{pre}_{random_suffix()}_by_{post}"
    return f"{base_short}_{random_suffix()}"


def split_title(title: str, part: int) -> str:
    """Generate a part-title like 'My Pack (Part 2)'."""
    return f"{title[:50]} (Part {part})"


def split_short_name(short: str, part: int) -> str:
    """Generate a short_name for overflow packs: base_p2_by_bot."""
    if "_by_" in short:
        pre, post = short.split("_by_", 1)
        return f"{pre}_p{part}_by_{post}"
    return f"{short}_p{part}"


# ─────────────────────────────────────────────────────────────────────────────
# MTProto helpers
# ─────────────────────────────────────────────────────────────────────────────

async def _flood_safe(coro, retries: int = 5):
    """
    Await *coro* and transparently handle FloodWaitError by sleeping
    the required duration (+ 2 s buffer) then retrying.
    """
    for attempt in range(retries):
        try:
            return await coro
        except FloodWaitError as e:
            wait = e.seconds + 2
            log.warning("FloodWait: sleeping %d s (attempt %d/%d)", wait, attempt + 1, retries)
            await asyncio.sleep(wait)
    raise RuntimeError("Max FloodWait retries exceeded.")


async def fetch_sticker_set(client: TelegramClient, short_name: str):
    """
    Fetch a StickerSet by short_name.
    Returns the full messages.StickerSet object (contains .set + .documents).
    """
    log.info("Fetching sticker set: %s", short_name)
    result = await _flood_safe(
        client(GetStickerSetRequest(
            stickerset=InputStickerSetShortName(short_name=short_name),
            hash=0,
        ))
    )
    return result


async def fetch_sticker_set_by_id(client: TelegramClient, set_id: int, access_hash: int):
    """Fetch a StickerSet when we only have the numeric ID + access_hash."""
    log.info("Fetching sticker set by ID: %d", set_id)
    result = await _flood_safe(
        client(GetStickerSetRequest(
            stickerset=InputStickerSetID(id=set_id, access_hash=access_hash),
            hash=0,
        ))
    )
    return result


def sticker_emoji_from_pack(sticker_set_full, document: Document) -> str:
    """
    Extract the emoji string for a given document from the pack's
    packs list (list of StickerPack). Falls back to DEFAULT_EMOJI.
    """
    doc_id = document.id
    for pack in getattr(sticker_set_full, "packs", []):
        if doc_id in pack.documents:
            return pack.emoticon or DEFAULT_EMOJI
    return DEFAULT_EMOJI


def build_input_document(document: Document) -> InputDocument:
    """Convert a full Document into an InputDocument reference."""
    return InputDocument(
        id=document.id,
        access_hash=document.access_hash,
        file_reference=document.file_reference,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Core clone engine
# ─────────────────────────────────────────────────────────────────────────────

async def clone_sticker_pack(
    client: TelegramClient,
    source_short_name: str,
    new_title: str,
    new_short_name: str,
    bot_user_id: int,          # InputUser / int accepted by CreateStickerSetRequest
    progress_cb: Optional[Callable[[str], None]] = None,
) -> list[str]:
    """
    Clone every sticker from *source_short_name* into one or more new packs.

    Parameters
    ──────────
    client           : authenticated TelegramClient (bot or userbot)
    source_short_name: short_name of the pack to clone
    new_title        : human-readable title for the new pack
    new_short_name   : desired short_name (will be made unique if taken)
    bot_user_id      : Telegram user/bot ID that will own the new pack
    progress_cb      : optional async-friendly callback(str) for status updates

    Returns
    ───────
    List of t.me/addstickers/<short_name> URLs (one per created pack).
    """

    async def notify(msg: str):
        log.info(msg)
        if progress_cb:
            try:
                await progress_cb(msg)
            except Exception:
                pass

    # ── 1. Fetch source pack ────────────────────────────────────────────────
    await notify(f"📥 Fetching source pack: `{source_short_name}` …")
    try:
        src = await fetch_sticker_set(client, source_short_name)
    except StickersetInvalidError:
        raise UserFacingError(f"Source pack `{source_short_name}` not found or invalid.")

    documents: list[Document] = src.documents
    total = len(documents)
    await notify(f"📦 Found **{total}** sticker(s) in source pack.")

    if not documents:
        raise UserFacingError("Source pack has no stickers.")

    # Detect pack type from the first sticker
    stype     = detect_sticker_type(documents[0])
    per_pack  = pack_limit_for_type(stype)
    await notify(f"🔍 Pack type: **{stype}** (limit {per_pack}/pack)")

    # ── 2. Chunk stickers to respect per-pack limits ────────────────────────
    chunks = [documents[i:i + per_pack] for i in range(0, total, per_pack)]
    created_urls: list[str] = []

    for chunk_idx, chunk in enumerate(chunks):
        part_num  = chunk_idx + 1
        is_split  = len(chunks) > 1

        # Build title / short_name for this chunk
        c_title  = split_title(new_title, part_num) if is_split else new_title
        c_short  = split_short_name(new_short_name, part_num) if is_split else new_short_name

        if is_split:
            await notify(f"✂️ Splitting into Part {part_num}/{len(chunks)} — `{c_short}`")

        # ── 3. Build the first sticker item for CreateStickerSetRequest ─────
        first_doc   = chunk[0]
        first_emoji = sticker_emoji_from_pack(src, first_doc)
        first_item  = InputStickerSetItem(
            document=build_input_document(first_doc),
            emoji=first_emoji,
        )

        # ── 4. Create the pack ──────────────────────────────────────────────
        await notify(f"🆕 Creating pack `{c_short}` …")
        created = False
        retries = 3
        for attempt in range(retries):
            try:
                # NOTE: Telethon 1.28+ / 1.43.x dropped the `animated` and
                # `videos` keyword arguments from CreateStickerSetRequest.
                # The sticker format (static / animated / video) is now inferred
                # automatically from the uploaded document's MIME type, so we
                # simply omit those flags entirely.
                new_set = await _flood_safe(
                    client(CreateStickerSetRequest(
                        user_id=bot_user_id,
                        title=c_title,
                        short_name=c_short,
                        stickers=[first_item],
                    ))
                )
                created = True
                break
            except Exception as e:
                err_str = str(e).lower()
                if "short_name" in err_str or "already" in err_str or "invalid" in err_str:
                    # short_name taken — generate a new unique one
                    c_short = make_unique_short_name(c_short)
                    await notify(f"⚠️ Name taken — retrying with `{c_short}` …")
                else:
                    log.exception("CreateStickerSet failed (attempt %d): %s", attempt + 1, e)
                    if attempt == retries - 1:
                        raise

        if not created:
            raise RuntimeError(f"Could not create pack after {retries} attempts.")

        await notify(f"✅ Pack created: `{c_short}`")

        # ── 5. Add remaining stickers ───────────────────────────────────────
        new_set_input = InputStickerSetShortName(short_name=c_short)

        for idx, doc in enumerate(chunk[1:], start=2):
            emoji = sticker_emoji_from_pack(src, doc)
            item  = InputStickerSetItem(
                document=build_input_document(doc),
                emoji=emoji,
            )
            try:
                await _flood_safe(
                    client(AddStickerToSetRequest(
                        stickerset=new_set_input,
                        sticker=item,
                    ))
                )
            except (StickerDocumentInvalidError, StickerFileInvalidError,
                    StickerIdInvalidError, StickerInvalidError,
                    StickerMimeInvalidError) as e:
                log.warning("Skipping sticker %d (%s): %s", idx, doc.id, e)
                await notify(f"⚠️ Skipped sticker {idx} (not supported).")
                continue
            except StickersTooMuchError:
                await notify(f"⚠️ Pack full at sticker {idx} — stopping this chunk.")
                break

            # Progress update every 10 stickers
            if idx % 10 == 0 or idx == len(chunk):
                pct = int(idx / len(chunk) * 100)
                await notify(f"⏳ Progress: {idx}/{len(chunk)} ({pct}%)")

            # Small anti-flood pause
            await asyncio.sleep(0.4)

        url = f"https://t.me/addstickers/{c_short}"
        created_urls.append(url)
        await notify(f"🎉 Pack ready: {url}")

    return created_urls


# ─────────────────────────────────────────────────────────────────────────────
# Conversation helper
# ─────────────────────────────────────────────────────────────────────────────

async def ask_for_pack_name(
    client: TelegramClient,
    chat_id: int,
    prompt: str,
    timeout: int = 60,
) -> Optional[str]:
    """
    Send *prompt* to *chat_id* and wait up to *timeout* seconds for a reply.
    Returns the text of the reply, or None on timeout.
    """
    await client.send_message(chat_id, prompt)
    try:
        reply = await client.wait_for_message(
            chats=chat_id,
            timeout=timeout,
        )
        return reply.text.strip() if reply and reply.text else None
    except asyncio.TimeoutError:
        return None

