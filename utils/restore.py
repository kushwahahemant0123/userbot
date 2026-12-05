# =========================
# utils/restore.py
# Bring every active hosted userbot back when the bot process starts.
#
# Without this, every redeploy / restart / crash would silently switch all
# hosted userbots off until each user sent /restart.
#
#   - Only sessions with active = True are restored (/disconnect and /logout
#     switch a session off on purpose, so they stay off).
#   - Accounts are started one after another with a small delay so many
#     logins at once do not trigger Telegram flood limits.
#   - A failure for one account never stops the others, and users never see
#     technical errors; details go to the log and to the bot owner.
# =========================

import asyncio
import logging

from config import settings
from database.mongo import get_active_sessions
from utils import errors
from utils.client_builder import build_user_client
from utils.state import active_clients

log = logging.getLogger("avi.restore")


async def restore_all_sessions() -> None:
    # Imported here so the modules are only loaded once the bot is up.
    from userbot.features import load_userbot_features
    from userbot.announcement import load_announcement_features

    try:
        docs = await get_active_sessions()
    except Exception as exc:
        await errors.report("restore.load_sessions", exc)
        return

    restored = failed = skipped = 0
    log.info("Restoring %d active session(s)...", len(docs))

    for doc in docs:
        user_id = doc.get("user_id")
        session_string = doc.get("session_string")

        if not user_id or not session_string or user_id in active_clients:
            skipped += 1
            continue

        client = None
        try:
            client = build_user_client(session_string)
            await client.connect()

            if not await client.is_user_authorized():
                # Session was revoked from Telegram. Keep the record; the user
                # gets a normal "please /host again" message on /restart.
                log.warning("Session for user %s is no longer authorized; skipped.", user_id)
                await client.disconnect()
                skipped += 1
                continue

            active_clients[user_id] = client
            await load_userbot_features(client)
            await load_announcement_features(client)
            restored += 1

        except asyncio.CancelledError:
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    pass
            raise
        except Exception as exc:
            failed += 1
            active_clients.pop(user_id, None)
            errors.log_error("restore.session", exc, user_id)
            if client is not None:
                try:
                    await client.disconnect()
                except Exception:
                    pass

        await asyncio.sleep(settings.RESTORE_DELAY)

    log.info("Restore finished: %d restored, %d failed, %d skipped.", restored, failed, skipped)
    await errors.notify_owner(
        f"♻️ Startup restore finished\n✅ Restored: {restored}\n❌ Failed: {failed}\n⏭ Skipped: {skipped}",
        key="restore.summary",
    )
