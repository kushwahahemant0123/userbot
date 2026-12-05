# =========================
# handlers/help_menu.py
# /help  /commands  — button based help
#
#   /help  ──►  [🤖 Bot Commands] [👤 Userbot Commands]
#                    │
#                    └──► module list (2 per row) ──► module page (how-to)
#
# All text comes from utils/help_data.py (one place to edit).
# Callback data prefix: "hlp:"  (does not clash with start.py / font1.py)
# =========================

from telethon import events, Button
from telethon.errors import MessageNotModifiedError

from config.settings import OWNER_ID
from utils import help_data as H

GROUP_HELP_TEXT = (
    "🤖 **Avi Userhost Bot**\n\n"
    "📢 **Group commands**\n"
    "• `/tagall <msg>` — tag everyone (admins)\n"
    "• `/ftagall <msg>` — tag 5 members at a time (admins)\n"
    "• `/stoptagall` , `/stopftagall` — stop\n"
    "• `/font <text>` — fancy fonts\n\n"
    "🔐 For login and the full help, open the bot in **private** and send `/help`"
)


def main_buttons():
    return [
        [Button.inline("🤖 Bot Commands",      b"hlp:s:bot"),
         Button.inline("👤 Userbot Commands",  b"hlp:s:userbot")],
        [Button.inline("🏠 Start Menu",        b"back_start")],
    ]


def list_buttons(scope: str, user_id: int):
    keys = H.module_keys(scope, include_owner_only=(user_id == OWNER_ID))
    rows, row = [], []
    for key in keys:
        row.append(Button.inline(H.button_label(key), f"hlp:m:{key}:0".encode()))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([Button.inline("⬅️ Back", b"hlp:main")])
    return rows


def module_buttons(key: str, page: int, total: int):
    scope = H.MODULES[key]["scope"]
    rows = []
    if total > 1:
        nav = []
        if page > 0:
            nav.append(Button.inline("◀️ Prev", f"hlp:m:{key}:{page - 1}".encode()))
        nav.append(Button.inline(f"{page + 1}/{total}", b"hlp:noop"))
        if page < total - 1:
            nav.append(Button.inline("Next ▶️", f"hlp:m:{key}:{page + 1}".encode()))
        rows.append(nav)
    rows.append([
        Button.inline("⬅️ Back", f"hlp:s:{scope}".encode()),
        Button.inline("🏠 Help Home", b"hlp:main"),
    ])
    return rows


def register(bot):

    # ── /help  /commands ───────────────────────
    @bot.on(events.NewMessage(pattern=r"(?i)^/(?:help|commands)(?:@\w+)?\s*$"))
    async def help_cmd(event):
        if event.is_group:
            me = await bot.get_me()
            return await event.reply(
                GROUP_HELP_TEXT,
                buttons=[[Button.url("📩 Open in private", f"https://t.me/{me.username}")]],
            )
        await event.respond(H.main_text(), buttons=main_buttons())

    # ── button presses ─────────────────────────
    @bot.on(events.CallbackQuery(pattern=rb"^hlp:"))
    async def help_callback(event):
        parts = event.data.decode().split(":")
        action = parts[1] if len(parts) > 1 else ""
        user_id = event.sender_id

        try:
            if action == "noop":
                return await event.answer()

            if action == "main":
                return await event.edit(H.main_text(), buttons=main_buttons())

            if action == "s" and len(parts) > 2 and parts[2] in H.ORDER:
                scope = parts[2]
                return await event.edit(
                    H.list_text(scope), buttons=list_buttons(scope, user_id))

            if action == "m" and len(parts) > 2 and parts[2] in H.MODULES:
                key = parts[2]
                if H.MODULES[key].get("owner_only") and user_id != OWNER_ID:
                    return await event.answer("🔒 This module is for the bot owner only.", alert=True)
                page = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
                text, total = H.render_module(key, page)
                page = max(0, min(page, total - 1))
                return await event.edit(text, buttons=module_buttons(key, page, total))

            await event.answer("❌ This button has expired — please send /help again.", alert=True)

        except MessageNotModifiedError:
            await event.answer()
