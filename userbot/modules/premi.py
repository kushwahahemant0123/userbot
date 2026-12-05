# =========================
# userbot/modules/premi.py
# .premi / .premistop
# Sticker broadcast + multiline message
# =========================

import asyncio
from telethon import events

running_premi = {}


def _key(event):
    return (
        event.chat_id,
        event.sender_id
    )


def register(client):

    # =========================
    # STOP PREMI
    # =========================
    @client.on(events.NewMessage(outgoing=True))
    async def premistop(event):

        if event.raw_text != ".premistop":
            return

        key = _key(event)

        running_premi[key] = False

        await event.delete()

        msg3 = await client.send_message(
            event.chat_id,
            "🛑 Premi broadcast stopped."
        )

        await asyncio.sleep(1)

        await msg3.delete()

    # =========================
    # PREMI
    # =========================
    @client.on(events.NewMessage(outgoing=True))
    async def premi(event):

        text = event.raw_text

        if not text.startswith(".premi"):
            return

        msg = text.replace(
            ".premi",
            "",
            1
        ).strip()

        key = _key(event)

        running_premi[key] = True

        reply = await event.get_reply_message()

        # ONLY STICKER ALLOWED
        if not (reply and reply.sticker):

            running_premi[key] = False

            return await client.send_message(
                event.chat_id,
                "❌ Reply to a sticker."
            )

        await event.delete()

        msg1 = await client.send_message(
            event.chat_id,
            "📢 Premi sticker broadcast started..."
        )

        await asyncio.sleep(1)

        await msg1.delete()

        sent = 0

        async for dialog in client.iter_dialogs():

            # STOP CHECK
            if not running_premi.get(key):
                break

            try:

                # ONLY GROUPS
                if not dialog.is_group:
                    continue

                # SEND STICKER
                await client.send_file(
                    dialog.id,
                    reply.media
                )

                # SEND MULTILINE MESSAGE
                if msg:

                    await client.send_message(
                        dialog.id,
                        msg
                    )

                sent += 1

                await asyncio.sleep(10)

            except Exception:
                pass

        running_premi[key] = False

        msg2 = await client.send_message(
            event.chat_id,
            f"✅ Premi broadcast completed.\nSent: {sent}"
        )

        await asyncio.sleep(1)

        await msg2.delete()
