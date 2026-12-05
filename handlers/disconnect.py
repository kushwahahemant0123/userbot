# =========================
# handlers/disconnect.py
# /disconnect — disconnect only
# =========================

from utils import errors
from telethon import events
from utils.state import active_clients
from database.mongo import set_session_active


def register(bot):

    @bot.on(events.NewMessage(pattern="/disconnect"))
    async def disconnect_client(event):
        user_id = event.sender_id

        if user_id not in active_clients:
            return await event.reply(
                "❌ No active session found."
            )

        try:
            await active_clients[user_id].disconnect()

            # memory se remove
            del active_clients[user_id]
            await set_session_active(user_id, False)

            await event.reply(
                "✅ Session disconnected successfully.\n"
                "Session is still in database.\n You can reconnect using /restart command"
            )

        except Exception as e:
            await errors.report("disconnect", e, user_id)
            await event.reply("❌ We couldn't disconnect your session. Please try again later.")
