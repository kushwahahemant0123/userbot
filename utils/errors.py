# =========================
# utils/errors.py
# Central error handling.
#
# Rule: technical details (exception text, error class names, tracebacks,
# Telegram flood-wait numbers ...) are NEVER shown to users. They are
#   1. written to the server log, and
#   2. optionally sent privately to the bot owner (throttled).
# Users only ever see a short, friendly message.
# =========================

from __future__ import annotations

import logging
import time
from typing import Optional

try:
    from config.settings import OWNER_ID
except Exception:                       # pragma: no cover
    OWNER_ID = None

logger = logging.getLogger("avi.errors")

# Generic text for anything unexpected.
USER_ERROR_TEXT = "⚠️ Something went wrong. Please try again later."

_bot = None
_last_sent: dict[str, float] = {}
THROTTLE_SECONDS = 60.0


def set_bot(bot) -> None:
    """Give the module the bot client so it can DM the owner."""
    global _bot
    _bot = bot


def log_error(context: str, exc: Optional[BaseException] = None,
              user_id: Optional[int] = None) -> None:
    """Write an error to the server log only (sync, safe anywhere)."""
    if exc is not None:
        logger.error(
            "[%s] user=%s %s: %s", context, user_id, type(exc).__name__, exc,
            exc_info=(type(exc), exc, exc.__traceback__),
        )
    else:
        logger.error("[%s] user=%s", context, user_id)


async def notify_owner(text: str, key: Optional[str] = None) -> None:
    """Send a private message to the bot owner. Never raises.
    `key` throttles repeats of the same kind of message."""
    if _bot is None or not OWNER_ID:
        return
    if key:
        now = time.monotonic()
        if now - _last_sent.get(key, 0.0) < THROTTLE_SECONDS:
            return
        _last_sent[key] = now
    try:
        await _bot.send_message(int(OWNER_ID), text[:3500])
    except Exception:
        logger.debug("Could not DM the owner", exc_info=True)


async def report(context: str, exc: Optional[BaseException] = None,
                 user_id: Optional[int] = None) -> None:
    """Log the error and privately tell the owner. Users see nothing."""
    log_error(context, exc, user_id)
    detail = f"{type(exc).__name__}: {str(exc)[:500]}" if exc is not None else "no exception"
    await notify_owner(
        f"⚠️ Error report\nWhere: {context}\nUser: {user_id}\n{detail}",
        key=f"{context}:{type(exc).__name__ if exc is not None else ''}",
    )
