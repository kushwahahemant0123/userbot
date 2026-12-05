# userbot/modules/allmediaforward.py
# ============================================================
# All Media Forward
#
# Command:
#   .allforward SOURCE_ID TARGET_ID
#
# Example:
#   .allforward -1001234567890 -1009876543210
#
# Cancel:
#   .cancelallmediaforward
#
# Features:
#   - Media only
#   - Sender attribution removed
#   - 100 media messages per batch
#   - Batch delay
#   - Full source history
#   - Oldest -> newest order
#   - Multi-user safe
#   - Multi-group safe
#   - Only command-sending hosted account executes
#   - Result in Saved Messages
# ============================================================

import asyncio
import random

from telethon import events
from telethon.errors import FloodWaitError, RPCError


# ============================================================
# Configuration
# ============================================================

BATCH_SIZE = 100

# Delay between batches.
# This is a normal pacing delay, not a mechanism to bypass
# Telegram's limits.
MIN_BATCH_DELAY = 5.0
MAX_BATCH_DELAY = 8.0


# ============================================================
# Helpers
# ============================================================

def _parse_ids(raw_args):
    """
    Parse:

        .allforward SOURCE_ID TARGET_ID
    """

    if not raw_args:
        return None, None

    parts = raw_args.strip().split()

    if len(parts) != 2:
        return None, None

    try:
        source_id = int(parts[0])
        target_id = int(parts[1])
    except ValueError:
        return None, None

    return source_id, target_id


def _is_media_message(message):
    """
    Return True only for actual media.

    Text-only messages, service messages and webpage previews
    are ignored.
    """

    if not message:
        return False

    # Photo
    if message.photo:
        return True

    # Video / document / audio / voice / sticker / GIF
    if message.document:
        return True

    # Generic media fallback, while excluding text-only messages.
    if message.media and (
        message.photo
        or message.video
        or message.audio
        or message.voice
        or message.gif
        or message.sticker
    ):
        return True

    return False


async def _saved(client, text):
    """
    Send status to current account's Saved Messages.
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
    # Every connected Telethon client gets its own dictionary.
    #
    # This prevents Account A from cancelling Account B's
    # operation.
    #
    # key:
    #     operation identifier
    #
    # value:
    #     asyncio.Task
    # --------------------------------------------------------

    running_tasks = {}

    # --------------------------------------------------------
    # Current hosted account ID.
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
    # .allforward
    # ========================================================

    @client.on(
        events.NewMessage(
            pattern=r"^\.allforward(?:\s+([\s\S]+))?$"
        )
    )
    async def allforward_handler(event):

        # ----------------------------------------------------
        # IMPORTANT:
        #
        # Only the hosted account which SENT the command
        # should execute it.
        #
        # This prevents multiple hosted accounts in the same
        # group from executing the same command.
        # ----------------------------------------------------

        try:
            current_account_id = await get_self_id()
        except Exception:
            return

        if current_account_id is None:
            return

        if event.sender_id != current_account_id:
            return

        # ----------------------------------------------------
        # Parse IDs.
        # ----------------------------------------------------

        source_id, target_id = _parse_ids(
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

        if source_id is None or target_id is None:

            await _saved(
                client,
                (
                    "❌ AllMediaForward Failed\n\n"
                    "Invalid command.\n\n"
                    "Correct format:\n"
                    ".allforward SOURCE_ID TARGET_ID\n\n"
                    "Example:\n"
                    ".allforward -1001234567890 "
                    "-1009876543210"
                )
            )

            return

        # ----------------------------------------------------
        # Prevent source == target.
        # ----------------------------------------------------

        if source_id == target_id:

            await _saved(
                client,
                (
                    "❌ AllMediaForward Failed\n\n"
                    "Source and target cannot be the same."
                )
            )

            return

        # ----------------------------------------------------
        # Operation key.
        #
        # This is client-local because running_tasks itself is
        # client-local.
        # ----------------------------------------------------

        operation_key = (
            source_id,
            target_id,
        )

        # ----------------------------------------------------
        # Check existing operation.
        # ----------------------------------------------------

        old_task = running_tasks.get(operation_key)

        if old_task and not old_task.done():

            await _saved(
                client,
                (
                    "⚠️ AllMediaForward Already Running\n\n"
                    f"Source: {source_id}\n"
                    f"Target: {target_id}\n\n"
                    "Use:\n"
                    ".cancelallmediaforward"
                )
            )

            return

        # ----------------------------------------------------
        # Start worker.
        # ----------------------------------------------------

        task = asyncio.create_task(
            _run_forward(
                client=client,
                source_id=source_id,
                target_id=target_id,
                operation_key=operation_key,
                running_tasks=running_tasks,
            )
        )

        running_tasks[operation_key] = task

    # ========================================================
    # CANCEL
    # ========================================================

    @client.on(
        events.NewMessage(
            pattern=r"^\.cancelallmediaforward$"
        )
    )
    async def cancel_handler(event):

        # ----------------------------------------------------
        # Only the hosted account that sent the command can
        # cancel its own operation.
        # ----------------------------------------------------

        try:
            current_account_id = await get_self_id()
        except Exception:
            return

        if current_account_id is None:
            return

        if event.sender_id != current_account_id:
            return

        # ----------------------------------------------------
        # Delete command.
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Find all active operations belonging to THIS client.
        # ----------------------------------------------------

        active = [
            task
            for task in running_tasks.values()
            if task and not task.done()
        ]

        if not active:

            await _saved(
                client,
                (
                    "ℹ️ AllMediaForward\n\n"
                    "No active media-forward operation."
                )
            )

            return

        # ----------------------------------------------------
        # Cancel all operations belonging to this hosted
        # account.
        # ----------------------------------------------------

        for task in active:
            task.cancel()


# ============================================================
# WORKER
# ============================================================

async def _run_forward(
    client,
    source_id,
    target_id,
    operation_key,
    running_tasks,
):
    """
    Forward all media from source to target.

    Messages are collected oldest -> newest and sent in
    batches of 100.
    """

    scanned = 0
    media_found = 0

    forwarded = 0
    failed = 0

    started = asyncio.get_running_loop().time()

    # --------------------------------------------------------
    # Resolve entities first.
    # --------------------------------------------------------

    try:

        source = await client.get_entity(source_id)

        target = await client.get_entity(target_id)

    except Exception as error:

        await _saved(
            client,
            (
                "❌ AllMediaForward Failed\n\n"
                "Could not resolve source or target.\n\n"
                f"Error: {type(error).__name__}\n"
                f"Details: {error}"
            )
        )

        running_tasks.pop(operation_key, None)

        return

    # --------------------------------------------------------
    # We collect IDs instead of Message objects.
    #
    # This keeps memory usage lower for large histories.
    # --------------------------------------------------------

    media_ids = []

    try:

        # ====================================================
        # STEP 1
        # Scan source history.
        #
        # reverse=True:
        # oldest -> newest
        # ====================================================

        async for message in client.iter_messages(
            source,
            reverse=True,
        ):

            scanned += 1

            if not _is_media_message(message):
                continue

            media_ids.append(message.id)

            media_found += 1

        # ====================================================
        # No media.
        # ====================================================

        if not media_ids:

            await _saved(
                client,
                (
                    "ℹ️ AllMediaForward Completed\n\n"
                    "No media messages were found.\n\n"
                    f"Messages scanned: {scanned}"
                )
            )

            return

        # ====================================================
        # STEP 2
        # Send in groups of 100.
        # ====================================================

        total = len(media_ids)

        for start in range(
            0,
            total,
            BATCH_SIZE,
        ):

            batch = media_ids[
                start:start + BATCH_SIZE
            ]

            try:

                # ------------------------------------------------
                # drop_author=True removes the original sender
                # attribution.
                #
                # Telegram/Telethon supports this parameter on
                # forward_messages().
                # ------------------------------------------------

                result = await client.forward_messages(
                    entity=target,
                    messages=batch,
                    from_peer=source,
                    drop_author=True,
                )

                # ------------------------------------------------
                # Telethon can return None for invalid messages.
                # ------------------------------------------------

                if isinstance(result, list):

                    successful = sum(
                        1
                        for item in result
                        if item is not None
                    )

                else:

                    successful = (
                        1
                        if result is not None
                        else 0
                    )

                forwarded += successful

                failed += (
                    len(batch) - successful
                )

            except FloodWaitError as error:

                # ------------------------------------------------
                # Do not attempt to bypass Telegram's limit.
                # Stop safely and report the wait.
                # ------------------------------------------------

                await _saved(
                    client,
                    (
                        "⚠️ AllMediaForward Stopped\n\n"
                        "Telegram requested a FloodWait.\n\n"
                        f"Wait time: {error.seconds}s\n\n"
                        f"Source: {source_id}\n"
                        f"Target: {target_id}\n\n"
                        f"Media found: {media_found}\n"
                        f"Forwarded: {forwarded}\n"
                        f"Failed: {failed}"
                    )
                )

                return

            except RPCError as error:

                failed += len(batch)

                await _saved(
                    client,
                    (
                        "❌ AllMediaForward Failed\n\n"
                        f"Telegram error: "
                        f"{type(error).__name__}\n\n"
                        f"Source: {source_id}\n"
                        f"Target: {target_id}\n\n"
                        f"Media found: {media_found}\n"
                        f"Forwarded: {forwarded}\n"
                        f"Failed: {failed}"
                    )
                )

                return

            except Exception as error:

                failed += len(batch)

                await _saved(
                    client,
                    (
                        "❌ AllMediaForward Failed\n\n"
                        f"Error: {type(error).__name__}\n"
                        f"Details: {error}\n\n"
                        f"Source: {source_id}\n"
                        f"Target: {target_id}\n\n"
                        f"Media found: {media_found}\n"
                        f"Forwarded: {forwarded}\n"
                        f"Failed: {failed}"
                    )
                )

                return

            # ------------------------------------------------
            # Delay between batches.
            #
            # No delay after final batch.
            # ------------------------------------------------

            if start + BATCH_SIZE < total:

                await asyncio.sleep(
                    random.uniform(
                        MIN_BATCH_DELAY,
                        MAX_BATCH_DELAY,
                    )
                )

        # ====================================================
        # STEP 3
        # Completed.
        # ====================================================

        elapsed = (
            asyncio.get_running_loop().time()
            - started
        )

        await _saved(
            client,
            (
                "✅ AllMediaForward Completed\n\n"
                f"📤 Source: {source_id}\n"
                f"📥 Target: {target_id}\n\n"
                f"🔎 Messages scanned: {scanned}\n"
                f"🖼️ Media found: {media_found}\n"
                f"✅ Forwarded: {forwarded}\n"
                f"❌ Failed: {failed}\n"
                f"📦 Batch size: {BATCH_SIZE}\n"
                f"⏱️ Time: {elapsed:.1f}s"
            )
        )

    # ========================================================
    # USER CANCELLATION
    # ========================================================

    except asyncio.CancelledError:

        await _saved(
            client,
            (
                "🛑 AllMediaForward Cancelled\n\n"
                f"📤 Source: {source_id}\n"
                f"📥 Target: {target_id}\n\n"
                f"🔎 Messages scanned: {scanned}\n"
                f"🖼️ Media found: {media_found}\n"
                f"✅ Forwarded: {forwarded}\n"
                f"❌ Failed: {failed}\n\n"
                "Operation stopped."
            )
        )

        return

    finally:

        # ----------------------------------------------------
        # Remove ONLY this operation.
        # ----------------------------------------------------

        current_task = asyncio.current_task()

        if running_tasks.get(operation_key) is current_task:

            running_tasks.pop(
                operation_key,
                None,
            )