# userbot/modules/gcallreply.py
# ============================================================
# GCallReply
#
# Command:
#   .gcallreply "Message"
#
# Behaviour:
#   - Works only in the current group/supergroup
#   - Command message is deleted immediately
#   - Considers ONLY messages from today (IST)
#   - Finds each member's latest message from today
#   - Skips:
#       * command sender
#       * Telegram bots
#       * deleted accounts
#   - Replies individually to each member's latest message
#   - Uses a delay between replies
#   - Sends NO status message in the group
#   - Final result is sent to Saved Messages
#   - Each Telethon client/session operates independently
# ============================================================

import asyncio
import random
from datetime import datetime, time, timezone, timedelta

from telethon import events
from telethon.errors import FloodWaitError, RPCError
from telethon.tl.types import User


# India Standard Time
IST = timezone(timedelta(hours=5, minutes=30))

# Delay between replies.
# Keep this moderate to avoid sending a burst of messages.
MIN_DELAY = 3.0
MAX_DELAY = 5.5


def _today_ist():
    """Return today's date according to IST."""
    return datetime.now(IST).date()


def _message_date_ist(message):
    """Convert Telegram message datetime to IST date."""
    if not message.date:
        return None

    dt = message.date

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(IST).date()


def _extract_reply_text(raw):
    """
    Extract message from:
        .gcallreply "Hello"
        .gcallreply Hello

    Surrounding quotes are removed.
    """

    if not raw:
        return None

    text = raw.strip()

    if len(text) >= 2:
        if (
            (text.startswith('"') and text.endswith('"'))
            or
            (text.startswith("'") and text.endswith("'"))
        ):
            text = text[1:-1].strip()

    return text or None


async def _send_saved_message(client, text):
    """
    Send final report to Telegram Saved Messages.
    'me' is the current Telethon session's own account.
    """
    try:
        await client.send_message("me", text)
    except Exception:
        # Reporting failure must never affect the main operation.
        pass


def register(client):

    @client.on(
        events.NewMessage(
            pattern=r"^\.gcallreply(?:\s+([\s\S]+))?$"
        )
    )
    async def gcallreply_handler(event):

        # ----------------------------------------------------
        # Only groups / supergroups.
        # ----------------------------------------------------
        if not event.is_group:
            return

        # ----------------------------------------------------
        # Get command argument before deleting the command.
        # ----------------------------------------------------
        raw_message = event.pattern_match.group(1)
        reply_text = _extract_reply_text(raw_message)

        # ----------------------------------------------------
        # Get command sender.
        # ----------------------------------------------------
        command_sender = await event.get_sender()
        command_sender_id = (
            command_sender.id
            if command_sender
            else None
        )

        # ----------------------------------------------------
        # Delete command IMMEDIATELY.
        # Nothing will be sent to the group.
        # ----------------------------------------------------
        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Invalid command.
        # Since command has already been deleted, report only
        # to Saved Messages.
        # ----------------------------------------------------
        if not reply_text:
            await _send_saved_message(
                client,
                (
                    "❌ GCallReply Failed\n\n"
                    "Reason: Empty message.\n\n"
                    'Usage: .gcallreply "Message"'
                )
            )
            return

        chat_id = event.chat_id

        today = _today_ist()

        # ----------------------------------------------------
        # member_id -> latest message from TODAY
        #
        # iter_messages() returns newest -> oldest.
        # Therefore the first message we encounter from a
        # member is automatically that member's latest message.
        # ----------------------------------------------------
        latest_messages = {}

        scanned = 0
        bots_skipped = 0
        deleted_skipped = 0

        try:

            async for message in client.iter_messages(
                chat_id,
                limit=None
            ):

                # No date available.
                if not message.date:
                    continue

                message_date = _message_date_ist(message)

                # ------------------------------------------------
                # Since messages are returned newest -> oldest,
                # once we reach before today, we can stop scanning.
                # ------------------------------------------------
                if message_date < today:
                    break

                if message_date != today:
                    continue

                # Ignore service/system messages without sender.
                if not message.sender_id:
                    continue

                # Ignore the command sender.
                if (
                    command_sender_id is not None
                    and message.sender_id == command_sender_id
                ):
                    continue

                # ------------------------------------------------
                # Get sender.
                # ------------------------------------------------
                try:
                    sender = await message.get_sender()
                except Exception:
                    continue

                if sender is None:
                    continue

                # ------------------------------------------------
                # Only User objects can be bot/deleted accounts.
                # ------------------------------------------------
                if isinstance(sender, User):

                    # Telegram bot
                    if getattr(sender, "bot", False):
                        bots_skipped += 1
                        continue

                    # Deleted Telegram account
                    if getattr(sender, "deleted", False):
                        deleted_skipped += 1
                        continue

                # ------------------------------------------------
                # First message encountered = latest message
                # because iter_messages goes newest -> oldest.
                # ------------------------------------------------
                if message.sender_id not in latest_messages:
                    latest_messages[message.sender_id] = message

                scanned += 1

        except FloodWaitError as error:

            await _send_saved_message(
                client,
                (
                    "⚠️ GCallReply Stopped\n\n"
                    f"Reason: Telegram FloodWait ({error.seconds}s)\n"
                    f"Members collected: {len(latest_messages)}"
                )
            )
            return

        except RPCError as error:

            await _send_saved_message(
                client,
                (
                    "❌ GCallReply Failed\n\n"
                    f"Telegram error: {type(error).__name__}\n"
                    f"Members collected: {len(latest_messages)}"
                )
            )
            return

        except Exception as error:

            await _send_saved_message(
                client,
                (
                    "❌ GCallReply Failed\n\n"
                    f"Error: {type(error).__name__}\n"
                    f"Members collected: {len(latest_messages)}"
                )
            )
            return

        # ----------------------------------------------------
        # No eligible members.
        # ----------------------------------------------------
        if not latest_messages:

            await _send_saved_message(
                client,
                (
                    "ℹ️ GCallReply Completed\n\n"
                    "No eligible members found.\n\n"
                    f"Scanned messages: {scanned}\n"
                    f"Bots skipped: {bots_skipped}\n"
                    f"Deleted accounts skipped: {deleted_skipped}"
                )
            )
            return

        # ----------------------------------------------------
        # Convert to list.
        #
        # We reverse it so replies are spread out instead of
        # immediately firing from the newest target to oldest.
        # ----------------------------------------------------
        targets = list(latest_messages.values())
        targets.reverse()

        sent = 0
        failed = 0
        flood_wait = False

        failed_details = []

        # ----------------------------------------------------
        # Reply individually.
        # ----------------------------------------------------
        for target in targets:

            try:

                await client.send_message(
                    entity=chat_id,
                    message=reply_text,
                    reply_to=target.id
                )

                sent += 1

            except FloodWaitError as error:

                flood_wait = True
                failed += 1

                failed_details.append(
                    f"FloodWait: {error.seconds}s"
                )

                # Stop instead of continuing to hammer Telegram.
                break

            except RPCError as error:

                failed += 1

                failed_details.append(
                    type(error).__name__
                )

            except Exception as error:

                failed += 1

                failed_details.append(
                    type(error).__name__
                )

            # ------------------------------------------------
            # Delay only after an attempted reply.
            # No delay after the final target.
            # ------------------------------------------------
            if sent + failed < len(targets):
                await asyncio.sleep(
                    random.uniform(
                        MIN_DELAY,
                        MAX_DELAY
                    )
                )

        # ----------------------------------------------------
        # Final status ONLY in Saved Messages.
        # ----------------------------------------------------
        if flood_wait:
            status = "⚠️ Stopped because Telegram requested a FloodWait."
        elif failed:
            status = "⚠️ Completed with some failures."
        else:
            status = "✅ Completed successfully."

        report = (
            f"{status}\n\n"
            f"📌 GCallReply\n"
            f"Chat ID: `{chat_id}`\n\n"
            f"💬 Message:\n"
            f"{reply_text}\n\n"
            f"📅 Date: {today.strftime('%d-%m-%Y')} IST\n\n"
            f"👥 Members found: {len(targets)}\n"
            f"✅ Replies sent: {sent}\n"
            f"❌ Failed: {failed}\n"
            f"🤖 Bots skipped: {bots_skipped}\n"
            f"🗑️ Deleted accounts skipped: {deleted_skipped}\n"
            f"🔎 Messages scanned: {scanned}\n"
        )

        if failed_details:
            # Keep the report reasonably sized.
            unique_errors = list(dict.fromkeys(failed_details))

            report += (
                "\n⚠️ Errors:\n"
                + "\n".join(
                    f"• {error}"
                    for error in unique_errors[:10]
                )
            )

        await _send_saved_message(
            client,
            report
        )