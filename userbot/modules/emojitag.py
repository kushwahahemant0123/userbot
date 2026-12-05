# =========================
# userbot/modules/tagemoji.py
# =========================

import asyncio
import random

from telethon import events


# Running tasks
RUNNING_TAGS = {}


MENTION_EMOJIS = [
    "🧑‍💻",
    "💖",
    "🌸",
    "🔥",
    "✨",
    "🥀",
    "⚡",
    "🦋",
]

END_EMOJIS = [
    "💖",
    "✨",
    "🌸",
    "🔥",
    "🥀",
    "🦋",
]


def register(client):


    # =====================
    # Start Emoji Tagging
    # =====================
    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"\.tagemoji(?: |$)(.*)"
        )
    )
    async def tagemoji_handler(event):

        # Prevent duplicate run
        if event.chat_id in RUNNING_TAGS:

            return await event.reply(
                "⚠️ Emoji tagging already running."
            )

        text = event.pattern_match.group(1).strip()

        if not text:
            text = "Hello"

        # Fetch members
        users = []

        async for user in client.iter_participants(
            event.chat_id
        ):

            # Skip bots
            if user.bot:
                continue

            users.append(user)

        if not users:

            return await event.reply(
                "❌ No users found."
            )

        # Randomize users
        random.shuffle(users)


        # =====================
        # Tag Loop
        # =====================
        async def emoji_loop():

            try:

                for user in users:

                    mention_emoji = random.choice(
                        MENTION_EMOJIS
                    )

                    end_emoji = random.choice(
                        END_EMOJIS
                    )

                    # Clickable emoji mention
                    mention = (
                        f'<a href="tg://user?id={user.id}">'
                        f'{mention_emoji}</a>'
                    )

                    message = (
                        f"{mention} "
                        f"{text} "
                        f"{end_emoji}"
                    )

                    await client.send_message(
                        event.chat_id,
                        message,
                        parse_mode="html"
                    )

                    # Delay
                    await asyncio.sleep(3)

            except asyncio.CancelledError:

                pass

            finally:

                # Auto cleanup
                RUNNING_TAGS.pop(
                    event.chat_id,
                    None
                )


        # Start task
        task = asyncio.create_task(
            emoji_loop()
        )

        RUNNING_TAGS[event.chat_id] = task

        await event.reply(
            f"✅ Started tagging "
            f"{len(users)} users."
        )


    # =====================
    # Stop Emoji Tagging
    # =====================
    @client.on(
        events.NewMessage(
            outgoing=True,
            pattern=r"\.stopemoji$"
        )
    )
    async def stopemoji_handler(event):

        task = RUNNING_TAGS.get(
            event.chat_id
        )

        if not task:

            return await event.reply(
                "❌ No emoji tagging running."
            )

        task.cancel()

        RUNNING_TAGS.pop(
            event.chat_id,
            None
        )

        await event.reply(
            "🛑 Emoji tagging stopped."
        )