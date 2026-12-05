# userbot/modules/translate.py

from utils import errors
import asyncio
import time

from telethon import events
from deep_translator import GoogleTranslator, MyMemoryTranslator
from langdetect import detect


LANG_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "ru": "Russian",
    "ar": "Arabic",
    "ja": "Japanese",
    "ko": "Korean",
    "zh-cn": "Chinese",
    "it": "Italian",
    "pt": "Portuguese",
    "tr": "Turkish",
    "bn": "Bengali",
    "ur": "Urdu",
}

# Some libraries expect different casing/codes
GOOGLE_CODES = {"zh-cn": "zh-CN"}
MYMEMORY_CODES = {
    "en": "en-GB",
    "hi": "hi-IN",
    "fr": "fr-FR",
    "de": "de-DE",
    "es": "es-ES",
    "ru": "ru-RU",
    "ar": "ar-SA",
    "ja": "ja-JP",
    "ko": "ko-KR",
    "zh-cn": "zh-CN",
    "it": "it-IT",
    "pt": "pt-PT",
    "tr": "tr-TR",
    "bn": "bn-IN",
    "ur": "ur-PK",
}

# ---------------------------------------------------------------------
# Rate limiting / cache settings
# ---------------------------------------------------------------------
MIN_GAP = 1.5          # seconds between requests
MAX_RETRIES = 3
MAX_CHUNK = 4500       # Google free endpoint limit is ~5000 chars
CACHE_LIMIT = 500

_lock = asyncio.Lock()
_last_call = 0.0
_cache = {}


def get_lang_name(code: str) -> str:
    if not code:
        return "Unknown"
    return LANG_NAMES.get(code.lower(), code.upper())


def is_lang_code(text: str) -> bool:
    return text.lower() in LANG_NAMES


def split_text(text: str, limit: int = MAX_CHUNK):
    """Split long text into chunks, preferring newline/space boundaries."""
    if len(text) <= limit:
        return [text]

    chunks = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut == -1:
            cut = text.rfind(" ", 0, limit)
        if cut == -1:
            cut = limit
        chunks.append(text[:cut])
        text = text[cut:].lstrip("\n ")
    if text:
        chunks.append(text)
    return chunks


def _translate_sync(text: str, target: str, source: str = "auto") -> str:
    try:
        return GoogleTranslator(
            source="auto",
            target=GOOGLE_CODES.get(target, target)
        ).translate(text)
    except Exception as google_error:
        # MyMemory does NOT accept "auto" - it needs a real source language
        if not source or source == "auto":
            raise google_error
        if source.lower() == target.lower():
            return text
        try:
            result = MyMemoryTranslator(
                source=MYMEMORY_CODES.get(source.lower(), source),
                target=MYMEMORY_CODES.get(target, target)
            ).translate(text)
        except Exception:
            raise google_error

        # MyMemory sometimes returns error messages as the "translation"
        bad = ("INVALID", "LANGPAIR", "MYMEMORY WARNING", "QUERY LENGTH", "NO CONTENT")
        if not result or any(b in result.upper() for b in bad):
            raise google_error
        return result


async def _translate_chunk(text: str, target: str, source: str = "auto") -> str:
    global _last_call

    key = (text, target)
    if key in _cache:
        return _cache[key]

    async with _lock:
        for attempt in range(MAX_RETRIES):
            wait = MIN_GAP - (time.time() - _last_call)
            if wait > 0:
                await asyncio.sleep(wait)

            try:
                # Run in a thread so Telethon's event loop isn't blocked
                result = await asyncio.to_thread(_translate_sync, text, target, source)
                _last_call = time.time()

                if len(_cache) >= CACHE_LIMIT:
                    _cache.pop(next(iter(_cache)))
                _cache[key] = result
                return result

            except Exception:
                _last_call = time.time()
                if attempt == MAX_RETRIES - 1:
                    raise
                await asyncio.sleep(2 ** (attempt + 1))


async def safe_translate(text: str, target: str, source: str = "auto") -> str:
    parts = []
    for chunk in split_text(text):
        parts.append(await _translate_chunk(chunk, target, source))
    return "\n".join(p for p in parts if p)


async def safe_detect(text: str) -> str:
    try:
        return await asyncio.to_thread(detect, text)
    except Exception:
        return "auto"


def register(client):

    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"(?i)^\.tr(?:\s+(.*))?$"
        )
    )
    async def translate_handler(event):

        args = (event.pattern_match.group(1) or "").strip()

        try:
            # =====================================================
            # CASE 1
            #
            # Reply + .tr
            # Reply + .tr hi
            #
            # Translate replied message
            # Edit command message
            # =====================================================

            if event.is_reply and (
                not args or
                (len(args.split()) == 1 and is_lang_code(args))
            ):

                target_lang = "en"

                if args:
                    target_lang = args.lower()

                reply = await event.get_reply_message()

                if not reply or not reply.raw_text:
                    await event.edit("❌ Replied message contains no text.")
                    return

                original_text = reply.raw_text

                source_lang = await safe_detect(original_text)

                translated = await safe_translate(original_text, target_lang, source_lang)

                await event.edit(
                    f"🌐 Translated: "
                    f"{get_lang_name(source_lang)} → "
                    f"{get_lang_name(target_lang)}\n\n"
                    f"{translated}"
                )
                return

            # =====================================================
            # CASE 2
            #
            # .tr hello
            # .tr hi hello
            #
            # Delete command
            # Send translated message
            # =====================================================

            if not args:
                await event.edit(
                    "Usage:\n\n"
                    "Reply Translation:\n"
                    ".tr\n"
                    ".tr hi\n\n"
                    "Message Translation:\n"
                    ".tr hello\n"
                    ".tr hi hello"
                )
                return

            parts = args.split(maxsplit=1)

            if (
                len(parts) == 2
                and is_lang_code(parts[0])
            ):
                target_lang = parts[0].lower()
                text = parts[1]
            else:
                target_lang = "en"
                text = args

            source_lang = await safe_detect(text)
            translated = await safe_translate(text, target_lang, source_lang)

            reply_to = None

            if event.is_reply:
                reply = await event.get_reply_message()
                if reply:
                    reply_to = reply.id

            await event.delete()

            await client.send_message(
                event.chat_id,
                translated,
                reply_to=reply_to
            )

        except Exception as e:
            try:
                await errors.report("translate", e)
                await event.edit("❌ Translation failed. Please try again later.")
            except Exception:
                pass

