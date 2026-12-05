# =========================
# handlers/restart.py
# /restart — reload session
# Real-time force join check
# =========================

from utils import errors
from telethon import events
from database.mongo import get_user_session, delete_user_session, set_session_active
from utils.client_builder import build_user_client
from utils.state import active_clients
from utils.force_join import check_force_join, build_join_message
import asyncio


def register(bot):

    @bot.on(events.NewMessage(pattern="/restart"))
    async def restart_session(event):
        # ── Group mein block ──────────────────
        if event.is_group:
            return await event.reply(
                "❌ This command does not work in groups.\n"
                "🔐 Message the bot privately: /restart"
            )		
        from userbot.features import load_userbot_features
        from userbot.announcement import load_announcement_features
        user_id = event.sender_id

        # Real-time join check
        not_joined = await check_force_join(bot, user_id)
        if not_joined:
            await event.reply(
                build_join_message(not_joined),
                link_preview=False
            )
            return

        session_doc = await get_user_session(user_id)

        if not session_doc or not session_doc.get("session_string"):
            await event.reply(
                "❌ No saved session found.\nUse /host first."
            )
            return

        # Disconnect old client
        if user_id in active_clients:
            try:
                await active_clients[user_id].disconnect()
            except Exception:
                pass
            del active_clients[user_id]

        try:
            client = build_user_client(session_doc["session_string"])
            await client.connect()

            if not await client.is_user_authorized():
                await event.reply(
                    "❌ Session expired.\nPlease /host again."
                )
                await delete_user_session(user_id)
                return

            active_clients[user_id] = client
            await set_session_active(user_id, True)
            await load_userbot_features(client)
            await load_announcement_features(client)
            me = await client.get_me()

            frames = [
    "🔄 Restarting.",
    "🔄 Restarting..",
    "🔄 Restarting...",
]

            msg = await event.reply(
                "🔄 Restarting"
            )

            # Animation
            for _ in range(2):

                for frame in frames:

                    try:

                        await asyncio.sleep(0.5)

                        await msg.edit(frame)

                    except Exception:
                        pass


            # Loading steps
            steps = [
                "📡 Connecting to database...",
                "🧠 Reloading modules...",
                "📂 Restoring sessions...",
                "⚡ Syncing userbot...",
                "🚀 Deploying restart..."
            ]

            for step in steps:

                try:

                    await asyncio.sleep(0.8)

                    await msg.edit(step)

                except Exception:
                    pass


            # Final success
            await asyncio.sleep(1)

            await msg.edit(
                f"✅ **Session Restarted Successfully!** 😌\n\n"
                f"🗄 Session restored from Database\n"
                f"⚡ Modules loaded successfully\n\n"
                f"👤 User: {me.first_name}\n"
                f"🆔 ID: `{me.id}`\n\n"
                f"🚀 Userbot is now active."
            )

        except Exception as e:
            await errors.report("restart", e, user_id)
            await event.reply("❌ We couldn't restart your session. Please try again later.")
