# userbot/modules/gcallreply.py
# ============================================================
# GCallReply
#
# Commands:
#   .gcallreply 1 Good morning
#   .gcallreply 2 Hello everyone
#
# Cancel:
#   .cancelallreply
#
# IMPORTANT:
#   Only the hosted account that SENT the command executes it.
#
#   If multiple hosted accounts are present in the same group:
#
#       Account A sends command
#       Account A -> executes
#       Account B -> ignores
#       Account C -> ignores
#
# ============================================================

from utils import errors
import asyncio
import random
from datetime import datetime, timedelta, timezone

from telethon import events
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import User


# ============================================================
# Configuration
# ============================================================

IST = timezone(timedelta(hours=5, minutes=30))

MAX_HOURS = 24

MIN_DELAY = 5.0
MAX_DELAY = 8.0


# ============================================================
# Helpers
# ============================================================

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

        .gcallreply 2 Good morning

    Returns:

        (2, "Good morning")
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
    Send result to the current hosted account's
    Telegram Saved Messages.
    """

    try:
        await client.send_message("me", text)
    except Exception:
        pass


# ============================================================
# REGISTER
# ============================================================

def register(client):

    # --------------------------------------------------------
    # Running tasks for THIS hosted account only.
    #
    # chat_id -> asyncio.Task
    # --------------------------------------------------------

    running_tasks = {}

    # --------------------------------------------------------
    # Cache current hosted account ID.
    #
    # This is used to determine which hosted account actually
    # sent the command.
    # --------------------------------------------------------

    self_id = None

    async def get_self_id():

        nonlocal self_id

        if self_id is None:

            me = await client.get_me()

            if me:
                self_id = me.id

        return self_id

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

        # ----------------------------------------------------
        # CRITICAL MULTI-ACCOUNT CHECK
        #
        # Telegram delivers the same group message to every
        # connected client.
        #
        # Only the account that SENT the command is allowed
        # to execute it.
        # ----------------------------------------------------

        try:
            current_account_id = await get_self_id()
        except Exception:
            return

        if current_account_id is None:
            return

        command_sender_id = event.sender_id

        if command_sender_id != current_account_id:

            # ------------------------------------------------
            # This command belongs to another hosted account.
            #
            # DO NOTHING.
            #
            # IMPORTANT:
            # Do NOT delete the message here because another
            # hosted account may be the actual owner of it.
            # ------------------------------------------------

            return

        # ----------------------------------------------------
        # Now we know:
        #
        # event.sender_id == THIS hosted account
        #
        # Therefore this client is the actual command owner.
        # ----------------------------------------------------

        chat_id = event.chat_id

        # ----------------------------------------------------
        # Parse command.
        # ----------------------------------------------------

        hours, reply_text = _parse_command(
            event.pattern_match.group(1)
        )

        # ----------------------------------------------------
        # Delete command immediately.
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Invalid command.
        # ----------------------------------------------------

        if hours is None:

            await _saved_message(
                client,
                (
                    "❌ GCallReply Failed\n\n"
                    "Invalid command.\n\n"
                    "Correct format:\n"
                    ".gcallreply 2 Good morning\n\n"
                    f"Allowed hours: 1-{MAX_HOURS}"
                )
            )

            return

        # ----------------------------------------------------
        # Check if this hosted account already has a running
        # operation in this group.
        # ----------------------------------------------------

        existing_task = running_tasks.get(chat_id)

        if existing_task and not existing_task.done():

            await _saved_message(
                client,
                (
                    "⚠️ GCallReply Already Running\n\n"
                    f"Chat ID: {chat_id}\n\n"
                    "An operation is already running in "
                    "this group.\n\n"
                    "Use:\n"
                    ".cancelallreply"
                )
            )

            return

        # ----------------------------------------------------
        # Start operation.
        # ----------------------------------------------------

        task = asyncio.create_task(
            _run_reply_operation(
                client=client,
                chat_id=chat_id,
                sender_id=current_account_id,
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

        # ----------------------------------------------------
        # CRITICAL MULTI-ACCOUNT CHECK
        #
        # Only the hosted account that SENT the cancel command
        # is allowed to cancel its own operation.
        # ----------------------------------------------------

        try:
            current_account_id = await get_self_id()
        except Exception:
            return

        if current_account_id is None:
            return

        if event.sender_id != current_account_id:

            # Another hosted account sent this command.
            # Completely ignore it.
            return

        chat_id = event.chat_id

        # ----------------------------------------------------
        # Delete command.
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Find ONLY this account's task for this group.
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
        # Cancel.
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
    Scan the requested time window.

    Select one latest message per eligible member.

    Reply NEWEST -> OLDEST.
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
    # Latest message per member.
    #
    # Telethon returns newest -> oldest.
    # Therefore first message found for each member is their
    # latest message.
    # --------------------------------------------------------

    latest_messages = {}

    try:

        # ====================================================
        # Scan requested time window only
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
            # Stop when older than requested window.
            # ------------------------------------------------

            if message_dt < since:
                break

            if message_dt > started_at:
                continue

            # ------------------------------------------------
            # Ignore messages without sender.
            # ------------------------------------------------

            if not message.sender_id:
                continue

            # ------------------------------------------------
            # Skip the hosted account that triggered command.
            # ------------------------------------------------

            if message.sender_id == sender_id:
                continue

            scanned_messages += 1

            # ------------------------------------------------
            # Already have latest message from this member.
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
            # Skip bots and deleted accounts.
            # ------------------------------------------------

            if isinstance(message_sender, User):

                if getattr(message_sender, "bot", False):
                    bots_skipped += 1
                    continue

                if getattr(message_sender, "deleted", False):
                    deleted_skipped += 1
                    continue

            # ------------------------------------------------
            # Save latest message.
            # ------------------------------------------------

            latest_messages[
                message.sender_id
            ] = message

        # ====================================================
        # No eligible targets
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
                    f"🔎 Messages scanned: "
                    f"{scanned_messages}\n"
                    f"🤖 Bots skipped: "
                    f"{bots_skipped}\n"
                    f"🗑️ Deleted accounts skipped: "
                    f"{deleted_skipped}"
                )
            )

            return

        # ====================================================
        # NEWEST -> OLDEST
        #
        # Do NOT reverse.
        # ====================================================

        targets = list(
            latest_messages.values()
        )

        # ====================================================
        # Send replies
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
            # Delay between replies.
            # ------------------------------------------------

            if index < len(targets) - 1:

                await asyncio.sleep(
                    random.uniform(
                        MIN_DELAY,
                        MAX_DELAY,
                    )
                )

        # ====================================================
        # Completion report
        # ====================================================

        status = (
            "⚠️ Completed with some failures."
            if failed
            else
            "✅ Completed successfully."
        )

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
            f"👥 Members found: "
            f"{len(targets)}\n"
            f"✅ Replies sent: "
            f"{sent}\n"
            f"❌ Failed: "
            f"{failed}\n"
            f"🤖 Bots skipped: "
            f"{bots_skipped}\n"
            f"🗑️ Deleted accounts skipped: "
            f"{deleted_skipped}\n"
            f"🔎 Messages scanned: "
            f"{scanned_messages}"
        )


        await _saved_message(
            client,
            report
        )

    # ========================================================
    # CANCELLED
    # ========================================================

    except asyncio.CancelledError:

        await _saved_message(
            client,
            (
                "🛑 GCallReply Cancelled\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"💬 Message:\n"
                f"{reply_text}\n\n"
                f"👥 Targets found: "
                f"{len(latest_messages)}\n"
                f"✅ Replies sent: "
                f"{sent}\n"
                f"❌ Failed: "
                f"{failed}\n"
                f"🤖 Bots skipped: "
                f"{bots_skipped}\n"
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
                "Telegram is temporarily limiting this account, so the task was paused safely.\n"
                "Please try again later.\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: "
                f"{len(latest_messages)}\n"
                f"✅ Replies sent: "
                f"{sent}\n"
                f"❌ Failed: "
                f"{failed}"
            )
        )

    # ========================================================
    # TELEGRAM RPC ERROR
    # ========================================================

    except RPCError as error:

        await errors.report("gcallreply", error)

        await _saved_message(
            client,
            (
                "❌ GCallReply Failed\n\n"
                "Telegram could not complete the request. Please try again later.\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: "
                f"{len(latest_messages)}\n"
                f"✅ Replies sent: "
                f"{sent}\n"
                f"❌ Failed: "
                f"{failed}"
            )
        )

    # ========================================================
    # UNKNOWN ERROR
    # ========================================================

    except Exception as error:

        await errors.report("gcallreply", error)

        await _saved_message(
            client,
            (
                "❌ GCallReply Failed\n\n"
                "Something went wrong. Please try again later.\n\n"
                f"⏱️ Window: Last {hours} hour(s)\n"
                f"👥 Targets found: "
                f"{len(latest_messages)}\n"
                f"✅ Replies sent: "
                f"{sent}\n"
                f"❌ Failed: "
                f"{failed}"
            )
        )

    # ========================================================
    # CLEANUP
    # ========================================================

    finally:

        current_task = asyncio.current_task()

        if running_tasks.get(chat_id) is current_task:

            running_tasks.pop(
                chat_id,
                None
            )
