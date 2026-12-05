import asyncio
from telethon import events

running_broadcast = {}


async def load_announcement_features(client):

    # =========================
    # BROADCAST
    # =========================
    @client.on(events.NewMessage(outgoing=True))
    async def broadcast(event):

        text = event.raw_text

        if not text.startswith(".broadcast"):
            return

        msg = text.replace(".broadcast", "", 1).strip()

        key = (
            event.chat_id,
            event.sender_id
        )

        running_broadcast[key] = True

        reply = await event.get_reply_message()

        await event.reply(
            "📢 Broadcast started..."
        )

        sent = 0

        async for dialog in client.iter_dialogs():

            # STOP CHECK
            if not running_broadcast.get(key):
                return

            try:

                if dialog.is_group:

                    # MEDIA SEND
                    if reply and reply.media:

                        await client.send_file(
                            dialog.id,
                            reply.media,
                            caption=msg if msg else None
                        )

                    # TEXT SEND
                    else:

                        if not msg:
                            continue

                        await client.send_message(
                            dialog.id,
                            msg
                        )

                    sent += 1

                    await asyncio.sleep(2)

            except Exception:
                pass

        running_broadcast[key] = False

        await event.reply(
            f"✅ Broadcast completed.\nSent: {sent}"
        )


    # =========================
    # STOP BROADCAST
    # =========================
    @client.on(events.NewMessage(outgoing=True))
    async def stop_broadcast(event):

        if event.raw_text != ".broadcaststop":
            return

        key = (
            event.chat_id,
            event.sender_id
        )

        running_broadcast[key] = False

        await event.reply(
            "🛑 Broadcast stopped."
        )
