# =========================
# userbot/modules/help.py
#   .help                 — list of all modules
#   .help <module>        — how-to for one module  (e.g. .help tagall)
#   .help <command>       — also works  (e.g. .help tagemoji)
#   .help <module> <page> — next page of a long module
#
# Text comes from utils/help_data.py (same source as the bot's /help menu).
# A userbot account cannot send inline buttons, so this is the text
# equivalent of the bot's button menu.
# =========================

from telethon import events

from utils import help_data as H


def register(client):

    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"(?i)^\.help(?:\s+(\S+))?(?:\s+(\d+))?$"
    ))
    async def help_cmd(event):
        arg  = event.pattern_match.group(1)
        page = int(event.pattern_match.group(2) or 1) - 1

        if not arg:
            return await event.reply(H.userbot_index_text())

        key = H.find_module(arg, scope="userbot")
        if key is None:
            return await event.reply(
                f"❌ No module or command named `{arg}` was found.\n\n"
                + H.userbot_index_text()
            )

        text, total = H.render_module(key, page)
        page = max(0, min(page, total - 1))
        if total > 1:
            text += f"\n\n📄 Page {page + 1}/{total} — `.help {key} {page + 2 if page + 1 < total else 1}`"
        await event.reply(text)
