# =========================
# utils/force_join.py
# Shared force-join checker
# Used by /start /host /restart
# =========================

from telethon.tl.functions.channels import GetParticipantRequest
from telethon.errors import UserNotParticipantError, ChatAdminRequiredError
from config.settings import FORCE_JOIN


async def check_force_join(bot, user_id: int) -> list[str]:
    """
    Real-time check — fetches live participant status from Telegram.
    Returns list of chats user has NOT joined.
    Empty list = all joined = allow proceed.
    """
    not_joined = []

    for chat in FORCE_JOIN:
        try:
            await bot(GetParticipantRequest(chat, user_id))
            # ✅ User is a participant — continue
        except UserNotParticipantError:
            # ❌ Definitely not joined
            not_joined.append(chat)
        except ChatAdminRequiredError:
            # Bot is not admin in this chat — skip check
            pass
        except Exception:
            # Any other error (private channel etc) — block to be safe
            not_joined.append(chat)

    return not_joined


def build_join_message(not_joined: list[str]) -> str:
    """Build stylish force-join message."""

    links = "\n".join(
        f"🔗 [Join {c.lstrip('@')}](https://t.me/{c.lstrip('@')})"
        for c in not_joined
    )

    return (
        "╔═════════════════════╗\n"
        "        ⚠️ ᴊᴏɪɴ ʀᴇǫᴜɪʀᴇᴅ ⚠️\n"
        "╚═════════════════════╝\n\n"

        "To continue using this bot,\n"
        "please join the required channels/groups below.\n\n"

        "━━━━━━━━━━━━━━━━━━━━━━\n"
        f"{links}\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"

        "✅ After joining all channels,\n"
        "click the button below and try again.\n\n"

        "💖 Thank you for supporting us!"
    )
