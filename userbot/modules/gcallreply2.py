# userbot/modules/gcallreply.py
# ============================================================
# GCallReply
#
# Commands:
#   .gcallreply 1 Good morning
#   .gcallreply 3 Hello everyone
#
#   1 = last 1 hour
#   3 = last 3 hours
#
# Stop:
#   .cancelallreply
#
# Behaviour:
#   - Group / supergroup only
#   - Command deleted immediately
#   - Scans only the requested time window
#   - One latest message per member
#   - Newest -> oldest reply order
#   - Skips bots
#   - Skips deleted accounts
#   - Skips command sender
#   - No status messages in the group
#   - Final status goes to Saved Messages
#   - Operation is isolated per client + group
#   - No extra dependencies
# ============================================================

import random
import asyncio
from datetime import datetime, timedelta, timezone

from telethon import events
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import User


# ------------------------------------------------------------
# Configuration
# ------------------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30))

# Maximum allowed scanning window.
MAX_HOURS = 24

# Delay between replies.
# This is deliberately conservative to reduce accidental
# request bursts and respect Telegram rate limits.
MIN_DELAY = 3.0
MAX_DELAY = 5.0


# ------------------------------------------------------------
# Helpers
# ------------------------------------------------------------

def _now_ist():
    return datetime.now(IST)


def _to_ist(dt):
    if dt is None:
        return None

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(IST)


def _parse_command(raw_args):
    """
    Parse:

        .gcallreply 1 Good morning

    Returns:
        (hours, message)

    Invalid input:
        (None, None)
    """

    if not raw_args:
        return None, None

    raw_args = raw_args.strip()

    parts = raw_args.split(maxsplit=1)

    if len(parts) != 2:
        return None, None

    hours_text = parts[0]
    message_text = parts[1].strip()

    try:
        hours = int(hours_text)
    except (TypeError, ValueError):
        return None, None

    if hours < 1:
        return None, None

    if hours > MAX_HOURS:
        return None, None

    if not message_text:
        return None, None

    return hours, message_text


async def _saved_message(client, text):
    """
    Send report to the current account's Saved Messages.
    """

    try:
        await client.send_message("me", text)
    except Exception:
        # Never allow a Saved Messages failure to crash
        # the userbot module.
        pass


# ============================================================
# REGISTER
# ============================================================

def register(client):
    """
    Called by:

        gcallreply.register(client)

    from userbot/features.py
    """

    # --------------------------------------------------------
    # Running operations for THIS Telethon client.
    #
    # chat_id -> asyncio.Task
    #
    # Because this dictionary is created inside register(),
    # every connected client/session gets its own task registry.
    # --------------------------------------------------------

    running_tasks = {}

    # ========================================================
    # .gcallreply
    # ========================================================

    @client.on(
        events.NewMessage(
            pattern=r"^\.gcallreply(?:\s+([\s\S]+))?$"
        )
    )
    async def gcallreply_handler(event):

        # ----------------------------------------------------
        # Only groups/supergroups.
        # ----------------------------------------------------

        if not event.is_group:
            return

        chat_id = event.chat_id

        # ----------------------------------------------------
        # Parse command BEFORE deleting it.
        # ----------------------------------------------------

        hours, reply_text = _parse_command(
            event.pattern_match.group(1)
        )

        # ----------------------------------------------------
        # Get command sender.
        # ----------------------------------------------------

        try:
            sender = await event.get_sender()
        except Exception:
            sender = None

        sender_id = getattr(sender, "id", None)

        # ----------------------------------------------------
        # Delete command immediately.
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Invalid command.
        #
        # Nothing is sent to the group.
        # ----------------------------------------------------

        if hours is None:

            await _saved_message(
                client,
                (
                    "❌ GCallReply Failed\n\n"
                    "Invalid command.\n\n"
                    "Correct format:\n"
                    ".gcallreply 1 Good morning\n\n"
                    f"Allowed hours: 1-{MAX_HOURS}"
                )
            )

            return

        # ----------------------------------------------------
        # Prevent duplicate operation in the SAME group for
        # the SAME connected client.
        # ----------------------------------------------------

        old_task = running_tasks.get(chat_id)

        if old_task and not old_task.done():

            await _saved_message(
                client,
                (
                    "⚠️ GCallReply Already Running\n\n"
                    f"Chat ID: {chat_id}\n\n"
                    "An operation is already running in this "
                    "group.\n\n"
                    "Use:\n"
                    ".cancelallreply"
                )
            )

            return

        # ----------------------------------------------------
        # Start background worker.
        #
        # The command handler itself finishes immediately.
        # ----------------------------------------------------

        task = asyncio.create_task(
            _run_reply_operation(
                client=client,
                chat_id=chat_id,
                sender_id=sender_id,
                hours=hours,
                reply_text=reply_text,
                running_tasks=running_tasks,
            )
        )

        running_tasks[chat_id] = task

    # ========================================================
    # .cancelallreply
    # ========================================================

    @client.on(
        events.NewMessage(
            pattern=r"^\.cancelallreply$"
        )
    )
    async def cancelallreply_handler(event):

        # ----------------------------------------------------
        # Only groups/supergroups.
        # ----------------------------------------------------

        if not event.is_group:
            return

        chat_id = event.chat_id

        # ----------------------------------------------------
        # Delete command immediately.
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Find operation belonging to THIS client + THIS group.
        # ----------------------------------------------------

        task = running_tasks.get(chat_id)

        if task is None or task.done():

            await _saved_message(
                client,
                (
                    "ℹ️ GCallReply\n\n"
                    "No active GCallReply operation "
                    "was found for this group."
                )
            )

            return

        # ----------------------------------------------------
        # Cancel only this group's task.
        # ----------------------------------------------------

        task.cancel()


# ============================================================
# WORKER
# ============================================================

async def _run_reply_operation(
    client,
    chat_id,
    sender_id,
    hours,
    reply_text,
    running_tasks,
):
    """
    Scan the requested recent time window and reply to the
    latest message from each eligible member.

    Messages are processed NEWEST -> OLDEST.
    """

    started_at = _now_ist()
    since = started_at - timedelta(hours=hours)

    # --------------------------------------------------------
    # Statistics
    # --------------------------------------------------------

    scanned_messages = 0
    bots_skipped = 0
    deleted_skipped = 0

    sent = 0
    failed = 0

    failed_errors = []

    # --------------------------------------------------------
    # member_id -> latest message
    #
    # Telethon iter_messages() returns newest -> oldest.
    # Therefore the first message belonging to a member is
    # automatically that member's latest message.
    # --------------------------------------------------------

    latest_messages = {}

    try:

        # ====================================================
        # STEP 1: Scan only requested time window
        # ====================================================

        async for message in client.iter_messages(
            chat_id,
            limit=None,
        ):

            if not message.date:
                continue

            message_dt = _to_ist(message.date)

            if message_dt is None:
                continue

            # ------------------------------------------------
            # Older than requested window.
            #
            # Since Telegram returns newest -> oldest, we can
            # stop scanning entirely.
            # ------------------------------------------------

            if message_dt < since:
                break

            # ------------------------------------------------
            # Ignore a message somehow newer than start time.
            # ------------------------------------------------

            if message_dt > started_at:
                continue

            # ------------------------------------------------
            # Ignore service messages without sender.
            # ------------------------------------------------

            if not message.sender_id:
                continue

            # ------------------------------------------------
            # Skip command sender.
            # ------------------------------------------------

            if (
                sender_id is not None
                and message.sender_id == sender_id
            ):
                continue

            scanned_messages += 1

            # ------------------------------------------------
            # We already have this member's newest message.
            # ------------------------------------------------

            if message.sender_id in latest_messages:
                continue

            # ------------------------------------------------
            # Resolve sender.
            # ------------------------------------------------

            try:
                message_sender = await message.get_sender()
            except Exception:
                continue

            if message_sender is None:
                continue

            # ------------------------------------------------
            # Skip bots and deleted users.
            # ------------------------------------------------

            if isinstance(message_sender, User):

                if getattr(message_sender, "bot", False):
                    bots_skipped += 1
                    continue

                if getattr(message_sender, "deleted", False):
                    deleted_skipped += 1
                    continue

            # ------------------------------------------------
            # Save newest message for this member.
            # ------------------------------------------------

            latest_messages[message.sender_id] = message

        # ====================================================
        # STEP 2: No targets
        # ====================================================

        if not latest_messages:

            await _saved_message(
                client,
                (
                    "ℹ️ GCallReply Completed\n\n"
                    f"⏱️ Window: Last {hours} hour(s)\n"
                    f"📅 Since: "
                    f"{since.strftime('%d-%m-%Y %H:%M:%S')} IST\n\n"
                    "No eligible member messages found.\n\n"
                    f"🔎 Messages scanned: {scanned_messages}\n"
                    f"🤖 Bots skipped: {bots_skipped}\n"
                    f"🗑️ Deleted accounts skipped: "
                    f"{deleted_skipped}"
                )
            )

            return

        # ====================================================
        # IMPORTANT:
        #
        # Do NOT reverse this list.
        #
        # dict insertion order follows the order in which
        # messages were discovered, which is newest -> oldest.
        # ====================================================

        targets = list(latest_messages.values())

        # ====================================================
        # STEP 3: Reply newest -> oldest
        # ====================================================

        for index, target in enumerate(targets):

            try:

                await client.send_message(
                    entity=chat_id,
                    message=reply_text,
                    reply_to=target.id,
                )

                sent += 1

            except FloodWaitError as error:

                failed += 1

                failed_errors.append(
                    f"FloodWait: {error.seconds}s"
                )

                # Stop immediately when Telegram asks us
                # to wait.
                raise

            except RPCError as error:

                failed += 1

                failed_errors.append(
                    type(error).__name__
                )

            except Exception as error:

                failed += 1

                failed_errors.append(
                    type(error).__name__
                )

            # ------------------------------------------------
            # Delay between individual replies.
            # ------------------------------------------------

            if index < len(targets) - 1:

                await asyncio.sleep(
                    random.uniform(
                        MIN_DELAY,
                        MAX_DELAY,
                    )
                )

        # ====================================================
        # STEP 4: Completion report
        # ====================================================

        if failed:
            status = "⚠️ Completed with some failures."
        else:
            status = "✅ Completed successfully."

        report = (
            f"{status}\n\n"
            f"📌 GCallReply\n"
            f"⏱️ Window: Last {hours} hour(s)\n"
            f"📅 Since: "
            f"{since.strftime('%d-%m-%Y %H:%M:%S')} IST\n"
            f"📅 Started: "
            f"{started_at.strftime('%d-%m-%Y %H:%M:%S')} IST\n\n"
            f"💬 Message:\n"
            f"{reply_text}\n\n"
            f"👥 Members found: {len(targets)}\n"
            f"✅ Replies sent: {sent}\n"
            f"❌ Failed: {failed}\n"
            f"🤖 Bots skipped: {bots_skipped}\n"
            f"🗑️ Deleted accounts skipped: "
            f"{deleted_skipped}\n"
            f"🔎 Messages scanned: {scanned_messages}"
        )

        if failed_errors:

            unique_errors = list(
                dict.fromkeys(failed_errors)
            )

            report += (
                "\n\n⚠️ Errors:\n"
                + "\n".join(
                    f"• {error}"
                    for error in unique_errors[:10]
                )
            )

        await _saved_message(
            client,
            report
        )

    # ========================================================
    # USER REQUESTED CANCELLATION
    # ========================================================

    except asyncio.CancelledError:

        await _saved_message(
            client,
            (
                "🛑 GCallReply Cancelled\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"💬 Message:\n"
                f"{reply_text}\n\n"
                f"👥 Targets found: {len(latest_messages)}\n"
                f"✅ Replies sent: {sent}\n"
                f"❌ Failed: {failed}\n"
                f"🤖 Bots skipped: {bots_skipped}\n"
                f"🗑️ Deleted accounts skipped: "
                f"{deleted_skipped}\n\n"
                "Operation stopped."
            )
        )

        return

    # ========================================================
    # FLOOD WAIT
    # ========================================================

    except FloodWaitError as error:

        await _saved_message(
            client,
            (
                "⚠️ GCallReply Stopped\n\n"
                f"Telegram requested FloodWait: "
                f"{error.seconds}s\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: {len(latest_messages)}\n"
                f"✅ Replies sent: {sent}\n"
                f"❌ Failed: {failed}"
            )
        )

    # ========================================================
    # TELEGRAM RPC ERROR
    # ========================================================

    except RPCError as error:

        await _saved_message(
            client,
            (
                "❌ GCallReply Failed\n\n"
                f"Telegram error: {type(error).__name__}\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: {len(latest_messages)}\n"
                f"✅ Replies sent: {sent}\n"
                f"❌ Failed: {failed}"
            )
        )

    # ========================================================
    # UNKNOWN ERROR
    # ========================================================

    except Exception as error:

        await _saved_message(
            client,
            (
                "❌ GCallReply Failed\n\n"
                f"Error: {type(error).__name__}\n"
                f"Details: {error}\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: {len(latest_messages)}\n"
                f"✅ Replies sent: {sent}\n"
                f"❌ Failed: {failed}"
            )
        )

    # ========================================================
    # ALWAYS CLEAN UP TASK REGISTRY
    # ========================================================

    finally:

        current_task = asyncio.current_task()

        if running_tasks.get(chat_id) is current_task:
            running_tasks.pop(chat_id, None)
