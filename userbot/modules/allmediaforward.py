# userbot/modules/allmediaforward.py
# ============================================================
# ALL MEDIA FORWARD
#
# Command:
#   .allforward SOURCE_ID TARGET_ID
#
# Cancel:
#   .cancelallmediaforward
#
# Behaviour:
#   - Only the hosted account that sends the command executes
#   - Scans COMPLETE source history
#   - Media only
#   - Text-only messages ignored
#   - Sender attribution removed
#   - Media forwarded in batches of 100
#   - Oldest -> newest order
#   - Progress is NOT posted in source/target
#   - Final result goes to Saved Messages
#   - Multiple hosted accounts remain isolated
# ============================================================

from utils import errors
import asyncio
import random

from telethon import events
from telethon.errors import FloodWaitError, RPCError


# ============================================================
# CONFIG
# ============================================================

BATCH_SIZE = 100

MIN_BATCH_DELAY = 5.0
MAX_BATCH_DELAY = 8.0


# ============================================================
# HELPERS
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
    except (TypeError, ValueError):
        return None, None

    return source_id, target_id


def _is_media_message(message):
    """
    Return True for messages containing Telegram media.

    Includes:
        photo
        document
        video
        audio
        voice
        sticker
        GIF
        other Telegram media

    Excludes:
        text-only messages
        service messages
    """

    if message is None:
        return False

    if message.photo:
        return True

    if message.document:
        return True

    if message.video:
        return True

    if message.audio:
        return True

    if message.voice:
        return True

    if message.gif:
        return True

    if message.sticker:
        return True

    return False


async def _saved(client, text):
    """
    Send result to current account's Saved Messages.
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
    # IMPORTANT:
    #
    # This dictionary belongs ONLY to this Telethon client.
    #
    # Account A:
    #     running_tasks_A
    #
    # Account B:
    #     running_tasks_B
    #
    # They can never cancel each other's tasks.
    # --------------------------------------------------------

    running_tasks = {}

    # --------------------------------------------------------
    # Current hosted account ID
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
    # .allforward SOURCE TARGET
    # ========================================================

    @client.on(
        events.NewMessage(
            pattern=r"^\.allforward(?:\s+([\s\S]+))?$"
        )
    )
    async def allforward_handler(event):

        # ----------------------------------------------------
        # MULTI-ACCOUNT ISOLATION
        #
        # Telegram can deliver the same group message to
        # multiple hosted accounts.
        #
        # Only the account which actually sent the command
        # is allowed to process it.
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
        # Parse command
        # ----------------------------------------------------

        source_id, target_id = _parse_ids(
            event.pattern_match.group(1)
        )

        # ----------------------------------------------------
        # Delete command immediately
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Invalid command
        # ----------------------------------------------------

        if source_id is None or target_id is None:

            await _saved(
                client,
                (
                    "❌ AllMediaForward Failed\n\n"
                    "Invalid command.\n\n"
                    "Usage:\n"
                    ".allforward SOURCE_ID TARGET_ID\n\n"
                    "Example:\n"
                    ".allforward -1001234567890 "
                    "-1009876543210"
                )
            )

            return

        # ----------------------------------------------------
        # Source and target cannot be identical.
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
        # Unique operation key
        # ----------------------------------------------------

        operation_key = (
            source_id,
            target_id,
        )

        # ----------------------------------------------------
        # Check existing operation
        # ----------------------------------------------------

        old_task = running_tasks.get(operation_key)

        if old_task and not old_task.done():

            await _saved(
                client,
                (
                    "⚠️ AllMediaForward Already Running\n\n"
                    f"📤 Source: {source_id}\n"
                    f"📥 Target: {target_id}\n\n"
                    "Use:\n"
                    ".cancelallmediaforward"
                )
            )

            return

        # ----------------------------------------------------
        # Start background task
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
        # Only the account that sent the command can cancel.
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
        # Delete command
        # ----------------------------------------------------

        try:
            await event.delete()
        except Exception:
            pass

        # ----------------------------------------------------
        # Get active operations for THIS client.
        # ----------------------------------------------------

        active_tasks = [
            task
            for task in running_tasks.values()
            if task and not task.done()
        ]

        if not active_tasks:

            await _saved(
                client,
                (
                    "ℹ️ AllMediaForward\n\n"
                    "No active media-forward operation."
                )
            )

            return

        # ----------------------------------------------------
        # Cancel only this hosted account's operations.
        # ----------------------------------------------------

        for task in active_tasks:
            task.cancel()


# ============================================================
# MAIN WORKER
# ============================================================

async def _run_forward(
    client,
    source_id,
    target_id,
    operation_key,
    running_tasks,
):

    scanned = 0
    media_found = 0

    forwarded = 0
    failed = 0

    batches_completed = 0
    total_batches = 0

    start_time = asyncio.get_running_loop().time()

    # --------------------------------------------------------
    # Resolve source and target
    # --------------------------------------------------------

    try:

        source = await client.get_entity(
            source_id
        )

        target = await client.get_entity(
            target_id
        )

    except Exception as error:

        await errors.report("allmediaforward", error)

        await _saved(
            client,
            (
                "❌ AllMediaForward Failed\n\n"
                "Could not resolve the source or target chat.\n"
                "Please check the IDs and your access, then try again."
            )
        )

        return

    # --------------------------------------------------------
    # Store ONLY message IDs.
    #
    # We do not keep entire Message objects in memory.
    # --------------------------------------------------------

    media_ids = []

    try:

        # ====================================================
        # COMPLETE SOURCE SCAN
        # ====================================================
        #
        # IMPORTANT:
        #
        # limit=None is explicitly supplied.
        #
        # Telethon internally handles pagination and continues
        # requesting older messages until the entire accessible
        # history has been scanned.
        #
        # reverse=True means:
        #
        # oldest -> newest
        #
        # This preserves source order in the destination.
        # ====================================================

        async for message in client.iter_messages(
            entity=source,
            limit=None,
            reverse=True,
        ):

            scanned += 1

            # ------------------------------------------------
            # Check media
            # ------------------------------------------------

            if not _is_media_message(message):
                continue

            media_ids.append(
                message.id
            )

            media_found += 1

        # ====================================================
        # SCAN COMPLETE
        # ====================================================

        if not media_ids:

            elapsed = (
                asyncio.get_running_loop().time()
                - start_time
            )

            await _saved(
                client,
                (
                    "ℹ️ AllMediaForward Completed\n\n"
                    f"📤 Source: {source_id}\n"
                    f"📥 Target: {target_id}\n\n"
                    f"🔎 Messages scanned: {scanned}\n"
                    f"🖼️ Media found: 0\n"
                    f"📦 Batches: 0\n"
                    f"⏱️ Time: {elapsed:.1f}s"
                )
            )

            return

        # ====================================================
        # Calculate total batches
        # ====================================================

        total_batches = (
            (len(media_ids) + BATCH_SIZE - 1)
            // BATCH_SIZE
        )

        # ====================================================
        # FORWARD 100 AT A TIME
        # ====================================================

        for start in range(
            0,
            len(media_ids),
            BATCH_SIZE,
        ):

            batch = media_ids[
                start:start + BATCH_SIZE
            ]

            batch_number = (
                start // BATCH_SIZE
            ) + 1

            # ------------------------------------------------
            # Forward this batch.
            #
            # drop_author=True:
            # Original sender attribution is removed.
            # ------------------------------------------------

            try:

                result = await client.forward_messages(
                    entity=target,
                    messages=batch,
                    from_peer=source,
                    drop_author=True,
                )

                # ------------------------------------------------
                # Count returned messages.
                # ------------------------------------------------

                if isinstance(result, list):

                    successful = sum(
                        1
                        for item in result
                        if item is not None
                    )

                elif result is not None:

                    successful = 1

                else:

                    successful = 0

                forwarded += successful

                failed += (
                    len(batch) - successful
                )

                batches_completed += 1

            except FloodWaitError as error:

                elapsed = (
                    asyncio.get_running_loop().time()
                    - start_time
                )

                await _saved(
                    client,
                    (
                        "⚠️ AllMediaForward Stopped\n\n"
                        "Telegram is temporarily limiting this account, so the task was paused safely.\n"
                        "Please try again later.\n\n"
                        f"📤 Source: {source_id}\n"
                        f"📥 Target: {target_id}\n\n"
                        f"🔎 Messages scanned: {scanned}\n"
                        f"🖼️ Media found: {media_found}\n"
                        f"📦 Batches completed: "
                        f"{batches_completed}/"
                        f"{total_batches}\n"
                        f"✅ Forwarded: {forwarded}\n"
                        f"❌ Failed: {failed}\n"
                        f"⏱️ Time: {elapsed:.1f}s"
                    )
                )

                return

            except RPCError as error:

                errors.log_error("allmediaforward.rpc", error)

                failed += len(batch)

                await _saved(
                    client,
                    (
                        "❌ AllMediaForward Failed\n\n"
                        "Telegram could not complete the request. Please try again later.\n\n"
                        f"📤 Source: {source_id}\n"
                        f"📥 Target: {target_id}\n\n"
                        f"🔎 Messages scanned: {scanned}\n"
                        f"🖼️ Media found: {media_found}\n"
                        f"📦 Batches completed: "
                        f"{batches_completed}/"
                        f"{total_batches}\n"
                        f"✅ Forwarded: {forwarded}\n"
                        f"❌ Failed: {failed}"
                    )
                )

                return

            except Exception as error:

                await errors.report("allmediaforward", error)

                failed += len(batch)

                await _saved(
                    client,
                    (
                        "❌ AllMediaForward Failed\n\n"
                        "Something went wrong. Please try again later.\n\n"
                        f"📤 Source: {source_id}\n"
                        f"📥 Target: {target_id}\n\n"
                        f"🔎 Messages scanned: {scanned}\n"
                        f"🖼️ Media found: {media_found}\n"
                        f"📦 Batches completed: "
                        f"{batches_completed}/"
                        f"{total_batches}\n"
                        f"✅ Forwarded: {forwarded}\n"
                        f"❌ Failed: {failed}"
                    )
                )

                return

            # ------------------------------------------------
            # Delay BETWEEN batches.
            #
            # Never delay after final batch.
            # ------------------------------------------------

            if (
                start + BATCH_SIZE
                < len(media_ids)
            ):

                await asyncio.sleep(
                    random.uniform(
                        MIN_BATCH_DELAY,
                        MAX_BATCH_DELAY,
                    )
                )

        # ====================================================
        # FINAL REPORT
        # ====================================================

        elapsed = (
            asyncio.get_running_loop().time()
            - start_time
        )

        await _saved(
            client,
            (
                "✅ AllMediaForward Completed\n\n"
                f"📤 Source: {source_id}\n"
                f"📥 Target: {target_id}\n\n"
                f"🔎 Messages scanned: {scanned}\n"
                f"🖼️ Media found: {media_found}\n"
                f"📦 Batches: {total_batches}\n"
                f"📦 Batch size: {BATCH_SIZE}\n\n"
                f"✅ Forwarded: {forwarded}\n"
                f"❌ Failed: {failed}\n"
                f"⏱️ Time: {elapsed:.1f}s"
            )
        )

    # ========================================================
    # CANCELLED
    # ========================================================

    except asyncio.CancelledError:

        elapsed = (
            asyncio.get_running_loop().time()
            - start_time
        )

        await _saved(
            client,
            (
                "🛑 AllMediaForward Cancelled\n\n"
                f"📤 Source: {source_id}\n"
                f"📥 Target: {target_id}\n\n"
                f"🔎 Messages scanned: {scanned}\n"
                f"🖼️ Media found: {media_found}\n"
                f"📦 Batches completed: "
                f"{batches_completed}/"
                f"{total_batches}\n"
                f"✅ Forwarded: {forwarded}\n"
                f"❌ Failed: {failed}\n"
                f"⏱️ Time: {elapsed:.1f}s"
            )
        )

        return

    # ========================================================
    # UNEXPECTED ERROR
    # ========================================================

    except Exception as error:

        await errors.report("allmediaforward", error)

        await _saved(
            client,
            (
                "❌ AllMediaForward Failed\n\n"
                "Something went wrong. Please try again later.\n\n"
                f"📤 Source: {source_id}\n"
                f"📥 Target: {target_id}\n\n"
                f"🔎 Messages scanned: {scanned}\n"
                f"🖼️ Media found: {media_found}\n"
                f"📦 Batches completed: "
                f"{batches_completed}/"
                f"{total_batches}\n"
                f"✅ Forwarded: {forwarded}\n"
                f"❌ Failed: {failed}"
            )
        )

    finally:

        # ----------------------------------------------------
        # Remove only THIS operation from THIS client.
        # ----------------------------------------------------

        current_task = asyncio.current_task()

        if running_tasks.get(
            operation_key
        ) is current_task:

            running_tasks.pop(
                operation_key,
                None
            )