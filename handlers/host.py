# =========================
# handlers/host.py
# /host — login flow
# Real-time force join check
# =========================

from utils import errors
from telethon import events
from telethon.errors import SessionPasswordNeededError, AuthRestartError
from database.mongo import save_user_session,get_user_session
from utils.client_builder import build_user_client
from utils.state import user_state, pending_login, active_clients
from utils.force_join import check_force_join, build_join_message
from config.settings import FORCE_JOIN
import asyncio


def register(bot):

    # ── /host trigger ─────────────────────────
    @bot.on(events.NewMessage(pattern="/host"))
    async def host(event):


        # ── Group mein block ──────────────────
        if event.is_group:
            return await event.reply(
                "❌ This command does not work in groups.\n"
                "🔐 Message the bot privately: /host"
            )

        user_id = event.sender_id
        session_doc = await get_user_session(user_id)

        

        if session_doc and session_doc.get("active"):

            return await event.reply(
                "⚠️ You already have an active hosted session.\n\n"
                "Use:\n"
                "➻ /restart  — Reload your userbot\n"
                "➻ /logout   — Remove current session"
            )


        # Real-time join check
        not_joined = await check_force_join(bot, user_id)
        if not_joined:
            await event.reply(
                build_join_message(not_joined),
                link_preview=False
            )
            return

        # Clean stale state
        user_state.pop(user_id, None)
        pending_login.pop(user_id, None)

        user_state[user_id] = "waiting_phone"
        await event.reply(
            "✅ Join verified!\n\n"
            "📱 Enter your phone number\n\n"
            "Example: +919999999999"
        )

    # ── Unified login flow handler ─────────────
    @bot.on(events.NewMessage(
        func=lambda e: (
            not e.raw_text.startswith("/") and
            e.sender_id in user_state
        )
    ))
    async def login_flow(event):
        user_id = event.sender_id
        step    = user_state.get(user_id)

        # ── Phone ─────────────────────────────
        if step == "waiting_phone":
            phone = event.raw_text.strip().replace(" ", "")

            if not phone.startswith("+") or not phone[1:].isdigit():
                return await event.reply(
                    "❌ Invalid format.\nExample: +919999999999"
                )

            try:
                client = build_user_client()
                await client.connect()

                try:
                    sent = await client.send_code_request(phone=phone, force_sms=False)
                except AuthRestartError:
                    await client.disconnect()
                    client = build_user_client()
                    await client.connect()
                    sent = await client.send_code_request(phone=phone, force_sms=False)

                pending_login[user_id] = {
                    "client":          client,
                    "phone":           phone,
                    "phone_code_hash": sent.phone_code_hash,
                }
                user_state[user_id] = "waiting_otp"
                msg = await event.reply("⚡ Initializing host system..."
                )

                await asyncio.sleep(1)

                await msg.edit(
                    "📡 Connecting to Telegram servers..."
                )

                await asyncio.sleep(1)

                await msg.edit(
                    "🔐 Sending OTP request..."
                )
                await asyncio.sleep(0.5)
                await msg.edit(
                "✅ OTP sent successfully!\n\n"
                "📨 Enter the OTP:\n"
                "Example: `1 2 3 4 5`\n\n"
                "Note:- ✅ OTP must be space separated"
)

            except Exception as e:
                user_state.pop(user_id, None)
                pending_login.pop(user_id, None)
                await errors.report("host.send_otp", e, user_id)
                await event.reply(
                    "❌ We couldn't send the OTP.\n"
                    "Please check your phone number and try again with /host."
                )

        # ── OTP ───────────────────────────────
        elif step == "waiting_otp":

            if user_id not in pending_login:
                user_state.pop(user_id, None)
                return await event.reply("❌ Session expired. Please /host again.")

            otp = event.raw_text.strip().replace(" ", "")

            if not otp.isdigit():
                return await event.reply("❌ Invalid OTP format. Only Digits Accepted\n\n"
                                        "✅ OTP must be space separated.\n\n"
                                        "Example:\n"
                                        "`1 2 3 4 5`")

            data            = pending_login[user_id]
            client          = data["client"]
            phone           = data["phone"]
            phone_code_hash = data["phone_code_hash"]

            try:
                await client.sign_in(
                    phone=phone,
                    code=otp,
                    phone_code_hash=phone_code_hash,
                )
                await _finalize_login(event, user_id, client, phone)

            except SessionPasswordNeededError:
                user_state[user_id] = "waiting_password"
                await event.reply(
                    "🔐 2-Step Verification enabled.\n\n"
                    "🔑 Enter your Telegram password:"
                )

            except Exception as e:
                errors.log_error("host.verify_otp", e, user_id)
                await event.reply("❌ That code didn't work. Please check it and try again.")

        # ── 2FA password ──────────────────────
        elif step == "waiting_password":

            if user_id not in pending_login:
                user_state.pop(user_id, None)
                return await event.reply("❌ Session expired. Please /host again.")

            data     = pending_login[user_id]
            client   = data["client"]
            phone    = data["phone"]

            try:
                await client.sign_in(password=event.raw_text.strip())
                await _finalize_login(event, user_id, client, phone)

            except Exception as e:
                errors.log_error("host.password", e, user_id)
                await event.reply("❌ That password didn't work. Please try again.")


# ── Finalize helper ───────────────────────────

async def _finalize_login(event, user_id, client, phone):
    from userbot.features import load_userbot_features
    from userbot.announcement import load_announcement_features

    try:
        session_string = client.session.save()
        await save_user_session(user_id, phone, session_string)
        active_clients[user_id] = client
        await load_userbot_features(client)
        await load_announcement_features(client)
    except Exception as e:
        await errors.report("host.finalize_login", e, user_id)
        await event.reply(
            "⚠️ You're logged in, but we couldn't finish starting your userbot.\n"
            "Please send /restart in a moment."
        )
        return

    finally:
        user_state.pop(user_id, None)
        pending_login.pop(user_id, None)

    msg = await event.reply(
    "⚡ Finalizing host..."
)

    await asyncio.sleep(1)

    await msg.edit(
        "🧠 Loading userbot modules..."
    )

    await asyncio.sleep(1)

    await msg.edit(
        "📂 Saving session securely..."
    )

    await asyncio.sleep(1)

    await msg.edit(
        "🚀 Deploying your userbot..."
    )

    await asyncio.sleep(1)

    await msg.edit(
        "✅ **Userbot Hosted Successfully!** 😌\n\n"
        "🗄 Session saved securely.\n"
        "⚡ Modules loaded successfully.\n\n"
        "Now go to any group and type:\n"
        "`.help` 🚀"
    )
