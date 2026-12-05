# =========================
# utils/help_data.py
# Single source of truth for help pages (English).
#
# Used by:
#   handlers/help_menu.py      -> bot  /help  button menu
#   userbot/modules/help.py    -> userbot  .help  /  .help <module>
#
# To document a NEW module, add one entry to MODULES and its key to ORDER.
# Text is Telegram Markdown (**bold**, `code`) — the default Telethon parse mode.
# =========================

from __future__ import annotations

import re
from typing import Optional

PAGE_LIMIT = 3500   # Telegram hard limit is 4096; keep headroom

SCOPE_TITLES = {
    "bot":     "🤖 Bot Commands",
    "userbot": "👤 Userbot Commands",
}

# commands: list of (command, description)
# steps   : numbered "how to use" steps
# notes   : things to keep in mind
MODULES: dict[str, dict] = {

    # ══════════════════════════ BOT ══════════════════════════

    "host": {
        "scope": "bot", "icon": "🔐", "title": "Host / Login",
        "about": "Host your own Telegram account. After you log in, all the `.` commands "
                 "work from your own account.",
        "commands": [
            ("/host",       "Start the login (private chat with the bot only)"),
            ("/restart",    "Reload your userbot from the saved session"),
            ("/disconnect", "Stop your userbot (the saved session stays in the database)"),
            ("/logout",     "Log out from Telegram and delete the saved session"),
        ],
        "steps": [
            "Send `/host` to the bot in a private chat (it does not work in groups).",
            "Join the required channels/groups — the bot checks this live.",
            "Send your phone number in this format: `+919999999999`",
            "Send the OTP you receive from Telegram **with spaces**, for example `1 2 3 4 5`.",
            "If you use Two-Step Verification, send your password when asked.",
            "When you see \"Userbot Hosted Successfully\", send `.help` in any chat.",
        ],
        "notes": [
            "If you are already hosted, `/host` will refuse — use `/restart` or `/logout` instead.",
            "After the bot is restarted, your userbot comes back by itself; if it does not, send `/restart`.",
            "After `/disconnect` you can reconnect with `/restart`.",
            "Never share your OTP or password with anyone.",
        ],
    },

    "start": {
        "scope": "bot", "icon": "🏠", "title": "Start / Menu / Help",
        "about": "The bot's main menu and help.",
        "commands": [
            ("/start",    "Welcome message and join buttons"),
            ("/help",     "This button-based help menu"),
            ("/commands", "Same as `/help`"),
            ("/menu",     "Your profile, host status and quick buttons"),
        ],
        "steps": [
            "Send `/help` and choose **Bot** or **Userbot**.",
            "Tap a module to open its guide.",
            "Use **Back** to return to the list.",
        ],
        "notes": [
            "In a group, `/help` shows a short help only. Open the bot in private for the full menu.",
        ],
    },

    "bot_tagall": {
        "scope": "bot", "icon": "📢", "title": "Bot TagAll",
        "about": "The bot mentions the members of a group one by one.",
        "commands": [
            ("/tagall <message>", "Tag everyone (multi-line messages work)"),
            ("/stoptagall",       "Stop a running tagall"),
        ],
        "steps": [
            "Add the bot to your group and make it **admin**.",
            "You must be a group admin too.",
            "Send in the group: `/tagall Good morning everyone`",
            "To stop: `/stoptagall`",
        ],
        "notes": [
            "Groups only, and only for group admins.",
            "You must have joined the required force-join chats.",
            "There is a 3-second gap between tags; one tagall per user per chat at a time.",
            "Bots and deleted accounts are skipped.",
        ],
    },

    "ftagall": {
        "scope": "bot", "icon": "⚡", "title": "Fast TagAll (5 per msg)",
        "about": "Mentions 5 members in one message — much faster than normal tagall.",
        "commands": [
            ("/ftagall <message>", "Tag 5 members at a time (multi-line works)"),
            ("/stopftagall",       "Stop it"),
        ],
        "steps": [
            "Add the bot to your group (making it admin is best).",
            "You must be a group admin — only admins can run this command.",
            "Send: `/ftagall Hello team`",
            "To stop: `/stopftagall`",
        ],
        "notes": [
            "Groups only. There is a 2-second gap after every 5 members.",
        ],
    },

    "font": {
        "scope": "bot", "icon": "🔤", "title": "Fancy Fonts",
        "about": "Turn your text into many stylish fonts.",
        "commands": [
            ("/font <text>",  "Get style buttons for your text"),
            ("/fonts <text>", "Same as `/font`"),
        ],
        "steps": [
            "Send: `/font Avi`",
            "The bot replies with a list of styles.",
            "Use the **Next / Back** buttons to see more styles.",
            "Tap the style you like to copy the text.",
            "Press the close button when you are done.",
        ],
        "notes": [
            "Your command message is deleted automatically.",
        ],
    },

    "kang": {
        "scope": "bot", "icon": "🎨", "title": "Sticker Kang",
        "about": "Copy any sticker pack into a new pack that you own.",
        "commands": [
            ("/kang", "Send it as a reply to a sticker"),
        ],
        "steps": [
            "Send or forward a sticker to the bot in private.",
            "**Reply** to that sticker with `/kang`.",
            "The bot asks for a name for the new pack — send it.",
            "The bot copies all the stickers and shows the progress.",
            "At the end you get a `t.me/addstickers/...` link.",
        ],
        "notes": [
            "The new pack is created under your account (a Telegram rule).",
            "Very large packs are split into several packs automatically.",
            "The sticker must belong to a sticker pack.",
        ],
    },

    "forcesub": {
        "scope": "bot", "icon": "🚫", "title": "Force Subscribe", "owner_only": True,
        "about": "Only members who have joined your channel can talk in the group.",
        "commands": [
            ("/forcesub on @channel", "Turn force-subscribe on in this group"),
            ("/forcesub off",         "Turn it off"),
        ],
        "steps": [
            "Make the bot an admin in the group (with permission to delete messages).",
            "Make the bot an admin in the channel too, so it can check membership.",
            "Send in the group: `/forcesub on @yourchannel`",
        ],
        "notes": [
            "Only the bot owner can use it, and only in groups.",
            "A message from a non-member is deleted at once and a 15-second warning with a Join button appears.",
            "Admins, the owner and bots are not affected.",
            "The setting is kept in memory — turn it on again after the bot restarts.",
        ],
    },

    "bot_broadcast": {
        "scope": "bot", "icon": "📣", "title": "Bot Broadcast", "owner_only": True,
        "about": "Send a message to all of the bot's registered users (including users who logged out).",
        "commands": [
            ("/broadcast <message>", "Send the message to everyone"),
        ],
        "steps": [
            "In the bot's private chat send: `/broadcast New update is live!`",
            "The bot shows progress and the delivered/failed counts at the end.",
        ],
        "notes": [
            "Bot owner only (`OWNER_ID`).",
            "There is a 0.3-second gap between messages.",
            "Users who blocked the bot are counted as failed.",
        ],
    },

    # ══════════════════════ USERBOT (dot commands) ══════════════════════
    # After hosting, send these from your own account in any chat.

    "tagall": {
        "scope": "userbot", "icon": "📢", "title": "TagAll / OneTag / AviTag",
        "about": "Three ways to tag group members.",
        "commands": [
            (".tagall <text>",    "Tag everyone one by one (every 3 sec)"),
            (".tagstop",          "Stop tagall"),
            (".onetag <text>",    "A separate message for each member: mention + text (3 sec)"),
            (".cancel",           "Stop onetag"),
            (".avitagall <text>", "Silent tagall — the command and status are deleted (11 sec gap)"),
            (".avicancel",        "Stop avitagall"),
        ],
        "steps": [
            "Send in the group: `.tagall Good morning`",
            "If you **reply** to a message, that message's text is used.",
            "To stop use `.tagstop` (`.cancel` for onetag, `.avicancel` for avitagall).",
        ],
        "notes": [
            "Groups only. The text is required (`.tagall` alone does not work).",
            "`.tagall` needs your account to be an admin of the group; `.onetag` and `.avitagall` do not.",
            "Bots and deleted accounts are skipped. `.avitagall` also skips you.",
        ],
    },

    "emojitag": {
        "scope": "userbot", "icon": "😎", "title": "Emoji Tag",
        "about": "Tags members in random order using an emoji (the emoji itself is the clickable mention).",
        "commands": [
            (".tagemoji [text]", "Start emoji tag (default text is \"Hello\")"),
            (".stopemoji",       "Stop it"),
        ],
        "steps": [
            "Send in the group: `.tagemoji Let's talk`",
            "The members are shuffled and one is tagged every 3 seconds.",
            "To stop: `.stopemoji`",
        ],
        "notes": [
            "Only one emoji-tag can run per chat.",
        ],
    },

    "specialtag": {
        "scope": "userbot", "icon": "🎭", "title": "Special Tags",
        "about": "Tag members with ready-made messages — random, VC, Good Night/Morning and shayari.",
        "commands": [
            (".randomtag / .rstop", "Random friendly messages"),
            (".vctag / .vcstop",    "Invitations to join the voice chat"),
            (".gntag / .gnstop",    "Good Night messages"),
            (".gmtag / .gmstop",    "Good Morning messages"),
            (".shtag / .shtop",     "Shayari messages"),
        ],
        "steps": [
            "Send the command in the group, for example `.gmtag`.",
            "Each member is mentioned with a random preset message (3 sec gap).",
            "To stop, send its stop command (for example `.gmstop`).",
        ],
        "notes": [
            "Groups only. You do not write the text — the messages are built in.",
        ],
    },

    "admin": {
        "scope": "userbot", "icon": "🛡", "title": "Admin Tools",
        "about": "Group moderation from your own account.",
        "commands": [
            (".mute / .unmute",  "Mute / unmute a user"),
            (".ban / .unban",    "Ban / unban"),
            (".kick",            "Remove from the group (the user can join again)"),
            (".promote",         "Make an admin"),
            (".demote",          "Remove admin rights"),
            (".pin / .unpin",    "Pin / unpin a message"),
            (".purge",           "Delete everything from the replied message down"),
        ],
        "steps": [
            "**Reply** to a message of the user you want to act on.",
            "Send the command in your reply, for example `.mute`.",
            "For `.pin`, reply to the message you want to pin.",
            "For `.purge`, reply to the first message — everything from there to the end is deleted.",
        ],
        "notes": [
            "Your account needs admin rights in the group.",
            "These commands currently work by **reply** only (not `.mute @user`).",
            "`.promote` gives: change info, post, edit, delete, ban, invite and pin rights (not the right to add admins).",
        ],
    },

    "utility": {
        "scope": "userbot", "icon": "🔧", "title": "Utility",
        "about": "Small everyday tools.",
        "commands": [
            (".id",            "Chat ID (reply to also get the user ID and message ID)"),
            (".info",          "User info (reply = that user, otherwise yours)"),
            (".alive",         "Check that the userbot is running"),
            (".ping",          "Response time"),
            (".save",          "Send the replied message to Saved Messages"),
            (".delete",        "Delete the replied message"),
            (".edit <text>",   "Change the text of your replied message"),
            (".copy",          "Send the replied message's text again"),
            (".cl",            "Delete your last 10 messages in this chat"),
        ],
        "steps": [
            "`.id` / `.info` — send directly or as a reply to a message.",
            "`.edit New text` — as a reply to **your own** message.",
        ],
        "notes": [
            "`.cl` only removes your own messages, and only the last 10.",
        ],
    },

    "notes": {
        "scope": "userbot", "icon": "📝", "title": "Notes",
        "about": "Notes saved per chat in the database.",
        "commands": [
            (".note <name> <text>", "Save a note"),
            (".get <name>",         "Show a note"),
            (".notes",             "List the notes of this chat"),
            (".delnote <name>",    "Delete a note"),
        ],
        "steps": [
            "Save: `.note rules Be kind, no spam`",
            "Read: `.get rules`",
        ],
        "notes": [
            "A note name must be a single word (letters/numbers/_).",
            "Notes are per chat: a note from one chat does not show in another.",
        ],
    },

    "filters": {
        "scope": "userbot", "icon": "🔍", "title": "Filters (Auto-reply)",
        "about": "Automatically reply to any message that contains a trigger word.",
        "commands": [
            (".filter <word> <reply>", "Add a filter"),
            (".filters",               "List the filters of this chat"),
            (".delfilter <word>",      "Remove a filter"),
        ],
        "steps": [
            "`.filter hello Hi there! How are you?`",
            "Now any message containing \"hello\" gets this reply.",
        ],
        "notes": [
            "The trigger must be a single word; matching is case-insensitive and works anywhere in the message.",
            "Only the first matching filter replies to each message.",
            "Filters are per chat.",
        ],
    },

    "welcome": {
        "scope": "userbot", "icon": "👋", "title": "Welcome Message",
        "about": "Greet new members automatically.",
        "commands": [
            (".setwelcome <text>", "Set the welcome message"),
            (".welcome",           "Show the current welcome message"),
            (".delwelcome",        "Remove it"),
        ],
        "steps": [
            "`.setwelcome Welcome {name} 🎉 Please read the rules`",
            "`{name}` is replaced by the new member's clickable name.",
        ],
        "notes": [
            "Per-chat setting. Works when someone joins or is added.",
        ],
    },

    "afk": {
        "scope": "userbot", "icon": "😴", "title": "AFK Mode",
        "about": "Automatic replies while you are busy.",
        "commands": [
            (".afk [reason]", "Turn AFK on"),
            (".unafk",        "Turn AFK off"),
        ],
        "steps": [
            "`.afk Studying, back in 2 hours`",
            "When someone messages you or mentions you, they get your reason and how long you have been away.",
            "When you are back, send `.unafk`.",
        ],
        "notes": [
            "The AFK status is kept in memory — it resets when the bot restarts.",
        ],
    },

    "fun": {
        "scope": "userbot", "icon": "🎲", "title": "Fun & Misc",
        "about": "Small fun and utility tools.",
        "commands": [
            (".flip",             "Flip a coin"),
            (".dice",             "Roll a dice"),
            (".joke / .fact / .quote", "Random joke / fact / quote"),
            (".time",             "Current time (server time)"),
            (".calc <expr>",      "Calculator, for example `.calc 12*(3+4)`"),
            (".pick a,b,c",       "Pick one of the comma-separated options"),
            (".reverse <text>",   "Reverse text"),
            (".upper / .lower <text>", "UPPER / lower case"),
            (".count",            "Count the members of the group"),
        ],
        "steps": [
            "For example `.pick tea,coffee,juice` or `.calc 99/3`.",
        ],
        "notes": [
            "`.count` works in groups only.",
            "`.time` shows the server's time, which may differ from your local time.",
        ],
    },

    "translate": {
        "scope": "userbot", "icon": "🌐", "title": "Translate",
        "about": "Translate text — your own or someone else's message.",
        "commands": [
            (".tr",               "Translate the replied message to English"),
            (".tr <lang>",        "Translate the replied message to that language"),
            (".tr <text>",        "Translate the given text to English"),
            (".tr <lang> <text>", "Translate the given text to that language"),
        ],
        "steps": [
            "Reply mode: reply to a message with `.tr` or `.tr hi`.",
            "Direct mode: `.tr hi Good morning`",
            "Language codes: `en hi fr de es ru ar ja ko zh-cn it pt tr bn ur`",
        ],
        "notes": [
            "In reply mode your command message becomes the translation.",
            "In direct mode the command is deleted and the translation is sent as a message.",
            "The source language is detected automatically. Long text is translated in chunks.",
        ],
    },

    "clone": {
        "scope": "userbot", "icon": "🪞", "title": "Profile Clone",
        "about": "Copy someone else's profile (name, bio, photo) onto your account.",
        "commands": [
            (".clone",                       "Clone the replied user"),
            (".clone <@username | user_id>", "Clone by username or ID"),
            (".revert",                      "Restore your original profile"),
        ],
        "steps": [
            "Reply to a user's message with `.clone`.",
            "Or send `.clone @username`.",
            "To go back, send `.revert`.",
        ],
        "notes": [
            "Your original profile is backed up in memory before cloning.",
            "The backup is lost when the bot restarts, so `.revert` will not work then — note down your name/photo first.",
            "To clone by ID, the user must be visible in a group you share.",
        ],
    },

    "broadcast": {
        "scope": "userbot", "icon": "📣", "title": "Broadcast (Groups / PM / Sticker)",
        "about": "Send a message to many chats from your own account.",
        "commands": [
            (".broadcast <msg>",   "Send a message to all your groups"),
            (".broadcaststop",     "Stop a running broadcast"),
            (".broadpcs <msg>",    "Send a message to all your personal chats (users)"),
            (".premi [text]",      "Reply to a sticker to send it to all groups (+ optional text)"),
            (".premistop",         "Stop premi"),
        ],
        "steps": [
            "Text: `.broadcast Hello everyone!`",
            "Media: **reply** to a photo/video/file with `.broadcast caption` — the media is sent with the caption.",
            "Personal chats: `.broadpcs Hello!` (multi-line works).",
            "Sticker: reply to a sticker with `.premi` — or `.premi Join us` to add text.",
        ],
        "notes": [
            "Gaps: broadcast / broadpcs 2 sec, premi 10 sec.",
            "`.broadpcs` skips bots and your own chat.",
            "Too much or repeated broadcasting can trigger Telegram limits or spam restrictions — use it carefully.",
        ],
    },

    "loop": {
        "scope": "userbot", "icon": "🔁", "title": "Loop Message",
        "about": "Repeat a message every X minutes.",
        "commands": [
            (".loopmsg <minutes> <msg>", "Start the loop"),
            (".stopmsg",                 "Stop the loop in this chat"),
            (".loopstatus",              "Status of this chat's loop"),
        ],
        "steps": [
            "`.loopmsg 30 Group rules: respect everyone`",
            "The message is sent again every 30 minutes; the previous loop message is deleted.",
            "To stop: `.stopmsg`. Status and confirmations arrive in Saved Messages.",
        ],
        "notes": [
            "Interval: 1 to 1440 minutes.",
            "One loop per chat. If you lose permission to write, the loop stops by itself.",
            "The first message is sent **after** the first interval, not immediately.",
        ],
    },

    "approve": {
        "scope": "userbot", "icon": "✅", "title": "Approve Join Requests",
        "about": "Approve pending join requests in one go.",
        "commands": [
            (".approvependingall",    "Approve all pending join requests"),
            (".autocleanjoin on|off", "Auto-delete \"X joined\" service messages"),
        ],
        "steps": [
            "In a group with join requests enabled, send: `.approvependingall`",
            "After approving, silent join-cleaning is switched on as well.",
            "To control it separately: `.autocleanjoin on` / `.autocleanjoin off`",
        ],
        "notes": [
            "Groups only; the person sending the command must be an admin, and your account needs the invite/approve right.",
            "The auto-clean setting is kept in memory — it resets on restart.",
        ],
    },

    "gcallreply": {
        "scope": "userbot", "icon": "💬", "title": "GCallReply",
        "about": "Reply with a fixed text to the latest message of every member who spoke in the last few hours.",
        "commands": [
            (".gcallreply <hours> <text>", "Start the reply run (hours: 1–24)"),
            (".cancelallreply",             "Stop the running operation"),
        ],
        "steps": [
            "Send in the group: `.gcallreply 2 Good morning`",
            "Everyone who wrote in the last 2 hours gets your text as a reply to their latest message (newest first).",
            "The command is deleted at once; the result arrives in Saved Messages.",
            "To stop: `.cancelallreply`",
        ],
        "notes": [
            "Only the account that sent the command runs — several hosted accounts in one group work separately.",
            "There is a random 5–8 second gap. One operation per group at a time.",
            "Bots and your own messages are skipped.",
        ],
    },

    "higcallreply": {
        "scope": "userbot", "icon": "👋", "title": "HiGCallReply",
        "about": "Reply with a random greeting to every member who was active in the last few hours.",
        "commands": [
            (".higcallreply <hours>", "Start (hours: 1–168)"),
            (".cancelhigcallreply",   "Stop"),
        ],
        "steps": [
            "Send in the group: `.higcallreply 3`",
            "Each member's latest message gets a random greeting from the `hello.txt` list.",
            "Status and the final report arrive in Saved Messages.",
        ],
        "notes": [
            "To change the greetings edit `userbot/modules/hello.txt` (one line = one greeting, lines starting with `#` are comments).",
            "There is a random 8–15 second gap. If Telegram limits the account, the task stops by itself.",
            "Bots and deleted accounts are skipped.",
        ],
    },

    "allforward": {
        "scope": "userbot", "icon": "📦", "title": "All Media Forward",
        "about": "Forward the whole media history of one chat to another chat.",
        "commands": [
            (".allforward SOURCE_ID TARGET_ID", "Start"),
            (".cancelallmediaforward",           "Stop"),
        ],
        "steps": [
            "Get the IDs: send `.id` in each chat.",
            "Send: `.allforward -1001234567890 -1009876543210`",
            "The result arrives in Saved Messages — no progress is shown in the source or target chat.",
        ],
        "notes": [
            "Only media is forwarded; text-only messages are ignored.",
            "Media is sent without the sender's name (no forward tag), oldest first, in batches of 100.",
            "Your account needs read access to the source and send access to the target.",
        ],
    },

    "chatbot": {
        "scope": "userbot", "icon": "🤖", "title": "AI Chatbot",
        "about": "An AI (Groq) chats from your account as if a person were typing — girl or boy persona.",
        "commands": [
            (".chatbot on girl|boy [name]", "Turn on (optional custom name)"),
            (".chatbot off",                "Turn off"),
            (".chatbot persona girl|boy",   "Change the persona"),
            (".chatbot name <name>",        "Change the name"),
            (".chatbot mode mention|reply|social|ai", "When to reply"),
            (".chatbot pm on|off",          "Reply in personal chats"),
            (".chatbot delay <sec>",        "Typing delay"),
            (".chatbot cooldown <sec>",     "Spam-protection gap"),
            (".chatbot temp <0-1>",         "AI creativity"),
            (".chatbot group on|off",       "Allow / block this group"),
            (".chatbot groups all|clear",   "All groups / clear restrictions"),
            (".chatbot blacklist / unblacklist", "Block / unblock this group"),
            (".chatbot clear / reset / list", "History: this chat / all / active"),
            (".chatbot status / ping / help", "Info"),
        ],
        "steps": [
            "`.chatbot on girl Priya` — turn it on.",
            "`.chatbot mode social` — reply to mentions and replies.",
            "`.chatbot pm on` — also reply in personal chats.",
            "To stop: `.chatbot off`.",
        ],
        "notes": [
            "Modes: `mention` only @mentions, `reply` only replies, `social` both, `ai` both + trigger words (hi, hello, bro, what, ...).",
            "It needs a valid `GROQ_API_KEY` in the bot's configuration — without it the bot will not answer.",
            "Settings are kept in memory and reset when the bot restarts.",
        ],
    },

    "autoword": {
        "scope": "userbot", "icon": "🧩", "title": "AutoWord (WordSeek solver)",
        "about": "Automatically solves WordSeek (Wordle) 4/5/6-letter games.",
        "commands": [
            (".autoword [id]",    "5-letter auto-mode"),
            (".autoword4 [id]",   "4-letter auto-mode"),
            (".autoword5 [id]",   "5-letter auto-mode"),
            (".autoword6 [id]",   "6-letter auto-mode"),
            (".stopautoword [4|5|6] [id]", "Stop (in this chat or in the chat with that id)"),
            (".stopautoword all", "Stop in every chat"),
            (".wordhelp",         "Send the full AutoWord guide to Saved Messages"),
        ],
        "steps": [
            "In the game group send: `.autoword5`",
            "Or from Saved Messages for any group: `.autoword5 -1001234567890`",
            "Once turned on, every new game in that group (started by anyone) is solved automatically.",
            "To stop: `.stopautoword5 -1001234567890` or `.stopautoword all`",
        ],
        "notes": [
            "The command is deleted as soon as it is sent; status notices arrive in Saved Messages (nothing is posted in the group).",
            "`id` can be the full id (`-100…`), the short id or an `@username`; your account must be a member of that group.",
            "If a game cannot be followed, you get a short notice in Saved Messages and AutoWord tries again on the next game.",
        ],
    },
}

ORDER: dict[str, list[str]] = {
    "bot": ["host", "start", "bot_tagall", "ftagall", "font", "kang",
            "forcesub", "bot_broadcast"],
    "userbot": ["tagall", "emojitag", "specialtag", "admin", "utility", "notes",
                "filters", "welcome", "afk", "fun", "translate", "clone",
                "broadcast", "loop", "approve", "gcallreply", "higcallreply",
                "allforward", "chatbot", "autoword"],
}


# ───────────────────────── helpers ─────────────────────────

def module_keys(scope: str, include_owner_only: bool = True) -> list[str]:
    return [k for k in ORDER[scope]
            if include_owner_only or not MODULES[k].get("owner_only")]


def button_label(key: str) -> str:
    m = MODULES[key]
    return f"{m['icon']} {m['title']}"


def _blocks(key: str) -> list[str]:
    m = MODULES[key]
    head = f"{m['icon']} **{m['title']}**"
    if m.get("owner_only"):
        head += "  __(owner only)__"
    blocks = [head, m["about"]]

    cmds = "\n".join(f"• `{c}` — {d}" for c, d in m["commands"])
    blocks.append("**Commands**\n" + cmds)

    if m.get("steps"):
        steps = "\n".join(f"{i}. {s}" for i, s in enumerate(m["steps"], 1))
        blocks.append("**How to use**\n" + steps)

    if m.get("notes"):
        notes = "\n".join(f"⚠️ {n}" for n in m["notes"])
        blocks.append("**Good to know**\n" + notes)
    return blocks


def render_pages(key: str) -> list[str]:
    """Return the module's text split into pages that fit Telegram's limit."""
    pages: list[str] = []
    current = ""
    for block in _blocks(key):
        candidate = (current + "\n\n" + block) if current else block
        if len(candidate) <= PAGE_LIMIT:
            current = candidate
        else:
            if current:
                pages.append(current)
            current = block
    if current:
        pages.append(current)
    return pages


def render_module(key: str, page: int = 0) -> tuple[str, int]:
    """(text, total_pages) for one page of a module."""
    pages = render_pages(key)
    page = max(0, min(page, len(pages) - 1))
    return pages[page], len(pages)


def main_text() -> str:
    return (
        "❓ **Help Menu**\n\n"
        "Choose a section:\n"
        "🤖 **Bot Commands** — the `/` commands (host, tagall, font, kang…)\n"
        "👤 **Userbot Commands** — the `.` commands that run from your hosted account\n\n"
        "Tap a module to open its full guide."
    )


def list_text(scope: str) -> str:
    return (f"{SCOPE_TITLES[scope]}\n\n"
            "Pick a module — each one has its commands, steps and important notes.")


# ── userbot (.help) text helpers ──

def command_words(key: str) -> set[str]:
    """Bare command names inside a module, e.g. {'tagall','tagstop',...}."""
    words: set[str] = set()
    for cmd, _ in MODULES[key]["commands"]:
        for token in re.findall(r"[./]([A-Za-z0-9_]+)", cmd):
            words.add(token.lower())
    return words


def find_module(arg: str, scope: Optional[str] = None) -> Optional[str]:
    """Look up a module by key, title word or any of its command names."""
    a = arg.lower().lstrip("./")
    keys = [k for k in MODULES if scope is None or MODULES[k]["scope"] == scope]
    for k in keys:
        if a == k:
            return k
    for k in keys:
        if a in command_words(k):
            return k
    for k in keys:
        if a in MODULES[k]["title"].lower().split():
            return k
    return None


def userbot_index_text() -> str:
    lines = ["👤 **Userbot Help**", ""]
    for k in ORDER["userbot"]:
        m = MODULES[k]
        lines.append(f"{m['icon']} `.help {k}` — {m['title']}")
    lines += ["", "You can also use a command name, for example `.help tagemoji`.",
              "For the bot's commands (`/host`, `/tagall`, `/font`…) send `/help` to the bot."]
    return "\n".join(lines)
