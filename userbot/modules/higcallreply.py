from utils import errors
import asyncio
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from telethon import events
from telethon.errors import FloodWaitError


# ==================================================
# Configuration
# ==================================================

HELLO_FILE = Path(__file__).with_name("hello.txt")

MIN_DELAY = 8
MAX_DELAY = 15

# Independent task for each client and group.
# Key: (client identity, chat ID)
_running_tasks = {}


# ==================================================
# Greeting Loader
# ==================================================

def load_greetings():
    """Load greeting messages from hello.txt."""

    if not HELLO_FILE.exists():
        return []

    with HELLO_FILE.open("r", encoding="utf-8") as file:
        return [
            line.strip()
            for line in file
            if line.strip() and not line.lstrip().startswith("#")
        ]


# ==================================================
# Saved Messages Reporting
# ==================================================

async def report(client, message):
    """Send status and error reports to Saved Messages."""

    try:
        await client.send_message("me", message)
    except Exception as exc:
        print(f"[higcallreply] Report error: {exc}")


# ==================================================
# Greeting Task
# ==================================================

async def run_greetings(client, chat_id, hours, own_id, key):
    """Reply to each eligible user's latest message in the time window."""

    sent = 0
    skipped = 0
    failed = 0

    try:
        greetings = load_greetings()

        if not greetings:
            await report(
                client,
                "❌ hello.txt is missing or contains no greetings."
            )
            return

        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)

        await report(
            client,
            f"👋 higcallreply started\n"
            f"Group ID: {chat_id}\n"
            f"Time window: {hours} hour(s)\n"
            f"Available greetings: {len(greetings)}"
        )

        # Store the latest message from each sender.
        latest_by_sender = {}

        async for message in client.iter_messages(chat_id):
            message_date = message.date

            if message_date.tzinfo is None:
                message_date = message_date.replace(
                    tzinfo=timezone.utc
                )
            else:
                message_date = message_date.astimezone(
                    timezone.utc
                )

            if message_date < cutoff:
                break

            sender_id = message.sender_id

            if not sender_id or sender_id == own_id:
                continue

            if sender_id in latest_by_sender:
                continue

            if not message.message and not message.media:
                continue

            latest_by_sender[sender_id] = message

        # Process users newest to oldest.
        targets = sorted(
            latest_by_sender.values(),
            key=lambda msg: msg.date,
            reverse=True,
        )

        await report(
            client,
            f"📋 Eligible users found: {len(targets)}"
        )

        for message in targets:
            # Stop if this task has been cancelled or replaced.
            if _running_tasks.get(key) is not asyncio.current_task():
                break

            try:
                sender = await message.get_sender()

                if sender is None:
                    skipped += 1
                    continue

                if getattr(sender, "bot", False):
                    skipped += 1
                    continue

                if getattr(sender, "deleted", False):
                    skipped += 1
                    continue

                greeting = random.choice(greetings)

                # Greeting goes to the group as a reply.
                await client.send_message(
                    entity=chat_id,
                    message=greeting,
                    reply_to=message.id,
                )

                sent += 1

                await asyncio.sleep(
                    random.uniform(MIN_DELAY, MAX_DELAY)
                )

            except FloodWaitError as exc:
                failed += 1

                await report(
                    client,
                    "⏳ Telegram is temporarily limiting this account.\n"
                    "Task stopped. Please try again later."
                )
                break

            except asyncio.CancelledError:
                raise

            except Exception as exc:
                failed += 1

                print(
                    f"[higcallreply] "
                    f"Client={id(client)}, "
                    f"Group={chat_id}, "
                    f"Message={message.id}: {exc}"
                )

        await report(
            client,
            f"✅ higcallreply finished\n"
            f"Group ID: {chat_id}\n"
            f"Greetings sent: {sent}\n"
            f"Skipped: {skipped}\n"
            f"Failed: {failed}"
        )

    except asyncio.CancelledError:
        await report(
            client,
            f"🛑 higcallreply cancelled\n"
            f"Group ID: {chat_id}\n"
            f"Greetings sent before cancellation: {sent}"
        )
        raise

    except Exception as exc:
        await errors.report("higcallreply", exc)
        await report(
            client,
            "❌ Something went wrong. Task stopped. Please try again later."
        )

    finally:
        # Remove only this task's entry.
        if _running_tasks.get(key) is asyncio.current_task():
            _running_tasks.pop(key, None)


# ==================================================
# Module Registration
# ==================================================

def register(client):

    @client.on(
        events.NewMessage(
            pattern=r"^\.higcallreply(?:\s+(\d+))?$"
        )
    )
    async def higcallreply_handler(event):

        try:
            me = await client.get_me()
        except Exception:
            return

        # Only the account that sent the command executes it.
        if not me or event.sender_id != me.id:
            return

        if not event.is_group:
            await report(
                client,
                "❌ Use .higcallreply inside a group."
            )
            return

        try:
            await event.delete()
        except Exception:
            pass

        hours_text = event.pattern_match.group(1)

        if not hours_text:
            await report(
                client,
                "Usage: .higcallreply <hours>\n"
                "Example: .higcallreply 3"
            )
            return

        hours = int(hours_text)

        if not 1 <= hours <= 168:
            await report(
                client,
                "❌ Hours must be between 1 and 168."
            )
            return

        chat_id = event.chat_id
        key = (id(client), chat_id)

        existing = _running_tasks.get(key)

        if existing and not existing.done():
            await report(
                client,
                f"⚠️ A task is already running for group {chat_id}.\n"
                f"Use .cancelhigcallreply first."
            )
            return

        task = asyncio.create_task(
            run_greetings(
                client=client,
                chat_id=chat_id,
                hours=hours,
                own_id=me.id,
                key=key,
            )
        )

        _running_tasks[key] = task

    # ----------------------------------------------
    # Cancellation Command
    # ----------------------------------------------

    @client.on(
        events.NewMessage(
            pattern=r"^\.cancelhigcallreply$"
        )
    )
    async def cancel_higcallreply_handler(event):

        try:
            me = await client.get_me()
        except Exception:
            return

        if not me or event.sender_id != me.id:
            return

        if not event.is_group:
            await report(
                client,
                "❌ Use .cancelhigcallreply inside the target group."
            )
            return

        try:
            await event.delete()
        except Exception:
            pass

        key = (id(client), event.chat_id)
        task = _running_tasks.get(key)

        if not task or task.done():
            await report(
                client,
                f"ℹ️ No active task for group {event.chat_id}."
            )
            return

        task.cancel()

        await report(
            client,
            f"🛑 Cancellation requested for group {event.chat_id}."
        )
