from telethon import events
from database.mongo import _db

welcome_col = _db["welcome"]


def escape_markdown(text):

    escape_chars = r"\_*[]()~`>#+-=|{}.!"

    for char in escape_chars:
        text = text.replace(
            char,
            f"\\{char}"
        )

    return text


async def _get_welcome(chat_id):

    doc = await welcome_col.find_one(
        {"chat_id": chat_id}
    )

    return doc["text"] if doc else None


def register(client):

    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"\.setwelcome (.+)"
        )
    )
    async def set_welcome(event):

        text = event.pattern_match.group(1)

        await welcome_col.update_one(
            {"chat_id": event.chat_id},
            {"$set": {"text": text}},
            upsert=True
        )

        await event.reply(
            f"✅ Welcome message set!\n\n"
            f"Preview:\n"
            f"{text.replace('{name}', 'New User')}"
        )


    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"\.delwelcome$"
        )
    )
    async def del_welcome(event):

        await welcome_col.delete_one(
            {"chat_id": event.chat_id}
        )

        await event.reply(
            "🗑 Welcome message deleted."
        )


    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"\.welcome$"
        )
    )
    async def view_welcome(event):

        text = await _get_welcome(
            event.chat_id
        )

        if text:

            await event.reply(
                f"📋 Current welcome:\n\n{text}"
            )

        else:

            await event.reply(
                "ℹ️ No welcome message set.\n"
                "Use `{name}` as placeholder."
            )


    @client.on(events.ChatAction)
    async def auto_welcome(event):

        if not (
            event.user_joined
            or event.user_added
        ):
            return

        text = await _get_welcome(
            event.chat_id
        )

        if not text:
            return

        try:

            user = await event.get_user()

            name = (
                user.first_name
                or "Member"
            )

            safe_name = escape_markdown(name)

            mention = (
                f"[{safe_name}]"
                f"(tg://user?id={user.id})"
            )

            await client.send_message(
                event.chat_id,
                text.replace(
                    "{name}",
                    mention
                ),
                parse_mode="markdown"
            )

        except Exception as e:

            print(
                f"[WELCOME ERROR] {e}"
            )