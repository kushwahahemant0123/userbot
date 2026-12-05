# =========================
# handlers/logout.py
# /logout  — logout &
#            delete session
# =========================

from telethon import events
from database.mongo import delete_user_session
from utils.state import active_clients


def register(bot):

    @bot.on(events.NewMessage(pattern="/logout"))
    async def logout(event):
        user_id = event.sender_id

        if user_id in active_clients:
            client = active_clients[user_id]
            try:
                await client.log_out()
                
            except Exception:
              try:
                   await client.disconnect()
              except Exception:
                   pass
             
            del active_clients[user_id]

        await delete_user_session(user_id)
        await event.reply("✅ Logged out & session removed from database.")
