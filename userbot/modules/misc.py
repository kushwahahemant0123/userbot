# =========================
# userbot/modules/misc.py
# .tts  .tr  .weather
# .calc .time .flip
# .quote .joke .fact
# =========================

import random
import datetime
from telethon import events


JOKES = [
    "A programmer fell asleep... and fixed the bugs in his dreams! 😄",
    "What is a bug? A feature that isn't ready yet! 😅",
    "In a code review the boss asked: 'What did you write here?' Developer: 'The password.' 😂",
    "Why is Python named after a snake? Because it wraps around you too! 🐍",
    "Git push done... God help us all! 😇",
]

FACTS = [
    "💡 Honey never expires — 3000 year old honey found in Egypt is still good!",
    "🧠 Your brain generates about 70,000 thoughts per day.",
    "🌍 The Earth is 4.54 billion years old.",
    "🐙 Octopuses have 3 hearts and blue blood.",
    "🌙 A day on Venus is longer than a year on Venus.",
    "🦋 Butterflies taste with their feet.",
    "⚡ Lightning strikes Earth about 100 times every second.",
]

QUOTES = [
    "\"Life is not what happens to you, it is what we make of it.\" 🌟",
    "\"After every night, a morning always comes.\" ☀️",
    "\"Dream is not what you see while sleeping; it is what does not let you sleep.\" — APJ Abdul Kalam 💫",
    "\"Make yourself so great that the world becomes a part of you.\" 🔥",
    "\"Where there is faith in the heart, defeat never comes.\" 💪",
]


def register(client):

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.flip$"))
    async def flip(event):
        result = random.choice(["🪙 Heads!", "🪙 Tails!"])
        await event.reply(result)

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.joke$"))
    async def joke(event):
        await event.reply(random.choice(JOKES))

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.fact$"))
    async def fact(event):
        await event.reply(random.choice(FACTS))

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.quote$"))
    async def quote(event):
        await event.reply(random.choice(QUOTES))

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.time$"))
    async def current_time(event):
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        await event.reply(f"🕐 Current Time:\n`{now}`")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.calc (.+)"))
    async def calc(event):
        expr = event.pattern_match.group(1)
        try:
            result = eval(expr, {"__builtins__": {}}, {})
            await event.reply(f"🧮 `{expr}` = `{result}`")
        except Exception as e:
            await event.reply("❌ Invalid expression.")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.dice$"))
    async def dice(event):
        result = random.randint(1, 6)
        faces  = ["⚀","⚁","⚂","⚃","⚄","⚅"]
        await event.reply(f"🎲 Rolled: {faces[result-1]} ({result})")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.pick (.+)"))
    async def pick(event):
        options = [o.strip() for o in event.pattern_match.group(1).split(",")]
        chosen  = random.choice(options)
        await event.reply(f"🎯 I pick: **{chosen}**")

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.reverse (.+)"))
    async def reverse(event):
        text = event.pattern_match.group(1)
        await event.reply(text[::-1])

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.upper (.+)"))
    async def upper(event):
        await event.reply(event.pattern_match.group(1).upper())

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.lower (.+)"))
    async def lower(event):
        await event.reply(event.pattern_match.group(1).lower())

    @client.on(events.NewMessage(outgoing=True, pattern=r"\.count$"))
    async def count_members(event):
        if not event.is_group:
            return await event.reply("❌ Group only")
        count = 0
        async for _ in client.iter_participants(event.chat_id):
            count += 1
        await event.reply(f"👥 Total members: **{count}**")
