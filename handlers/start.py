# =========================
# handlers/start.py
# /start /help /menu
# Force join check on /start
# =========================

from telethon import events, Button
from utils.force_join import check_force_join, build_join_message

GROUP_HELP_TEXT = """
╔════════════════════════════╗
  🤖  ᴀᴠɪ ᴜsᴇʀʜᴏsᴛ ʙᴏᴛ
╚════════════════════════════╝

📢 ɢʀᴏᴜᴘ ᴄᴏᴍᴍᴀɴᴅs
━━━━━━━━━━━━━━━━━━━━━━━━━━━━
➻ /tagall <msg>  — Tag all members
➻ /stoptagall    — Stop tagging
━━━━━━━━━━━━━━━━━━━━━━━━━━━━

💡 Only group admins can use
   the /tagall command.

🔐 To log in, message the bot
   privately.
"""


HELP_TEXT = """
╔═════════════════════╗
  🤖  ᴀᴠɪ ᴜsᴇʀʜᴏsᴛ ʙᴏᴛ  —  ʜᴇʟᴘ
╚═════════════════════╝

📌 ʙᴏᴛ ᴄᴏᴍᴍᴀɴᴅs
━━━━━━━━━━━━━━━━━━━━━━
➻ /start    — Welcome message
➻ /help     — Open help menu
➻ /host     — Login your account
➻ /restart  — Reload saved session
➻ /logout   — Logout & clear session
➻ /menu     — Profile & options
━━━━━━━━━━━━━━━━━━━━━━━

📢 ᴛᴀɢ ᴄᴏᴍᴍᴀɴᴅs  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .tagall <text>   — Tag all members
➻ .tagstop         — Stop tagall
➻ .onetag <text>   — Tag one by one
➻ .cancel          — Stop onetag
➻ .emojitag        — Emoji tagging
➻ .emojistop       — Stop emojitag
➻ .randomtag       — Random msg tag
➻ .rstop           — Stop random tag
➻ .vctag           — VC invite tag
➻ .vcstop          — Stop VC tag
➻ .gntag           — Good Night tag
➻ .gnstop          — Stop GN tag
➻ .gmtag           — Good Morning tag
➻ .gmstop          — Stop GM tag
➻ .shtag           — Shayari tag
➻ .shtop           — Stop shayari tag
━━━━━━━━━━━━━━━━━━━━━━━

📣 ʙʀᴏᴀᴅᴄᴀsᴛ  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .broadcast <msg> — Send message to all groups
━━━━━━━━━━━━━━━━━━━━━━━

🛡 ᴀᴅᴍɪɴ ᴛᴏᴏʟs  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .mute / .unmute  — Mute user
➻ .ban  / .unban   — Ban user
➻ .kick            — Kick user
➻ .promote         — Make admin
➻ .demote          — Remove admin
➻ .pin  / .unpin   — Pin message
➻ .purge           — Delete messages
━━━━━━━━━━━━━━━━━━━━━━━

🔧 ᴜᴛɪʟɪᴛʏ  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .id / .info      — User info
➻ .alive / .ping   — Status check
➻ .save / .delete  — Message tools
➻ .edit / .copy    — Edit tools
➻ .cl              — Clear messages
➻ .count           — Member count
━━━━━━━━━━━━━━━━━━━━━━━

📝 ɴᴏᴛᴇs & ғɪʟᴛᴇʀs  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .note / .get / .notes / .delnote
➻ .filter / .filters / .delfilter
━━━━━━━━━━━━━━━━━━━━━━━

👋 ᴡᴇʟᴄᴏᴍᴇ & ᴀғᴋ  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .setwelcome / .welcome / .delwelcome
➻ .afk [reason] / .unafk
━━━━━━━━━━━━━━━━━━━━━━━

🎲 ғᴜɴ & ᴍɪsᴄ  (userbot)
━━━━━━━━━━━━━━━━━━━━━━━
➻ .flip .dice .joke .fact .quote
➻ .calc .time .pick .reverse
➻ .upper .lower .help
━━━━━━━━━━━━━━━━━━━━━━━

💡 ᴜsᴀɢᴇ:
• Login using /host
• Bot commands → /command
• Userbot commands → .help
  (use from your account after hosting)

╚═════════════════════╝
"""

WELCOME_TEXT = """
╔═════════════════════╗
🌟 ᴡᴇʟᴄᴏᴍᴇ ᴛᴏ ᴀᴠɪ ᴜsᴇʀʜᴏsᴛ ʙᴏᴛ 🌟
╚═════════════════════╝

Hello {name}! 👋

This bot converts your Telegram account
into a powerful userbot!

━━━━━━━━━━━━━━━━━━━━━━━

✨ ᴡʜᴀᴛ ᴄᴀɴ ʏᴏᴜ ᴅᴏ?

🏷  Tag Commands  — Tag all group members
📣  Broadcast     — Send messages to all groups
🛡  Admin Tools   — Mute/Ban/Kick/Promote
📝  Notes         — Save group notes
🔍  Filters       — Auto-reply triggers
👋  Welcome       — Welcome new members
😴  AFK Mode      — Set away message
🎲  Fun Tools     — Jokes, facts, quotes & more

━━━━━━━━━━━━━━━━━━━━━━━━

🚀 ʜᴏᴡ ᴛᴏ sᴛᴀʀᴛ?

1️⃣  /host  — Login your account
2️⃣  Type .help inside your group
3️⃣  Enjoy! 🎉

━━━━━━━━━━━━━━━━━━━━━━━━

⚠️  NOTE:
Please join the channels & group below
before using /host!

╚══════════════════════╝
"""

JOIN_BUTTONS = [
    [
        Button.url("📢 Channel 1",  "https://t.me/Tks_collection"),
        Button.url("📢 Channel 2",  "https://t.me/Tks_sticker"),
    ],
    [
        Button.url("👥 Group", "https://t.me/Aviuserhostsupport"),
    ],
    [
        Button.inline("✅ I Joined — Check Now", b"check_join"),
    ],
]

MAIN_BUTTONS = [
     [
        Button.url("📢 Channel 1",  "https://t.me/Tks_collection"),
        Button.url("📢 Channel 2",  "https://t.me/Tks_sticker"),
    ],
    [
        Button.url("👥 Group", "https://t.me/Aviuserhostsupport"),
    ],
    [
        Button.inline("🚀 Host Now",   b"do_host"),
        Button.inline("❓ Help",        b"do_help"),
    ],
    [
        Button.inline("👤 My Profile", b"profile"),
    ],
]


def register(bot):

    # ── /start ────────────────────────────────
    @bot.on(events.NewMessage(pattern="/start"))
    async def start(event):
        sender  = await event.get_sender()
        user_id = sender.id
        name    = sender.first_name or "User"

        # Real-time join check
        not_joined = await check_force_join(bot, user_id)

        if not_joined:
            await event.respond(
                build_join_message(not_joined),
                buttons=JOIN_BUTTONS,
                link_preview=False
            )
        else:
            await event.respond(
                WELCOME_TEXT.replace("{name}", name),
                buttons=MAIN_BUTTONS
            )

    # /help and /commands now live in handlers/help_menu.py (button menu)

    # ── /menu ─────────────────────────────────
    @bot.on(events.NewMessage(pattern="/menu"))
    async def menu(event):
        sender = await event.get_sender()
        from database.mongo import get_user_session
        session_doc = await get_user_session(sender.id)

        await event.respond(
            f"👤 **{sender.first_name}**\n"
            f"🗄 Session: {'✅ Active' if session_doc and session_doc.get('active') else '❌ Not logged in'}",
            buttons=[
                [Button.inline("👤 Profile",  b"profile")],
                [Button.inline("❓ Help",      b"do_help")],
                [Button.inline("🚀 Host",      b"do_host")],
                [Button.inline("🔄 Restart",   b"do_restart")],
            ]
        )

    # ── Callbacks ─────────────────────────────
    @bot.on(events.CallbackQuery)
    async def callback(event):
        from database.mongo import get_user_session

        data    = event.data.decode()
        user_id = event.sender_id

        # ── Check join button ──────────────────
        if data == "check_join":
            not_joined = await check_force_join(bot, user_id)

            if not_joined:
                await event.answer(
                    "🚫 Access denied!\n\nPlease join all required chats first.",
                    alert=True
                )
            else:
                sender = await event.get_sender()
                name   = sender.first_name or "User"
                await event.edit(
                    WELCOME_TEXT.replace("{name}", name),
                    buttons=MAIN_BUTTONS
                )

        # ── Profile ───────────────────────────
        elif data == "profile":
            sender      = await event.get_sender()
            session_doc = await get_user_session(user_id)
            phone       = session_doc["phone"] if session_doc else "Not logged in"
            status      = "✅ Active" if session_doc and session_doc.get("active") else "❌ Not logged in"

            await event.edit(
                f"╔═══👤 ᴘʀᴏғɪʟᴇ ═══╗\n\n"
                f"🪪 Name: {sender.first_name}\n\n"
                f"🆔 User ID:\n`{user_id}`\n\n"
                f"🌐 Username:\n@{sender.username or 'No Username'}\n\n"
                f"🗄 Status:\n{status}\n\n"
                f"╚════════════════╝",
                buttons=[[Button.inline("🔙 Back", b"back_start")]]
            )

        elif data == "do_help":
            from handlers.help_menu import main_buttons
            from utils.help_data import main_text
            await event.edit(main_text(), buttons=main_buttons())

        elif data == "do_host":
            await event.answer("Send /host in chat! 😌", alert=True)

        elif data == "do_restart":
            await event.answer("Send /restart in chat! 😌", alert=True)

        elif data == "back_start":
            sender     = await event.get_sender()
            name       = sender.first_name or "User"
            not_joined = await check_force_join(bot, user_id)

            if not_joined:
                await event.edit(
                    build_join_message(not_joined),
                    buttons=JOIN_BUTTONS,
                    link_preview=False
                )
            else:
                await event.edit(
                    WELCOME_TEXT.replace("{name}", name),
                    buttons=MAIN_BUTTONS
                )
