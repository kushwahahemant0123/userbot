# =========================
# userbot/modules/loopmsg.py
# =========================

import asyncio
import logging

from telethon import events
from telethon.errors import (
    FloodWaitError,
    ChatWriteForbiddenError,
    ChannelPrivateError,
)

logger = logging.getLogger(__name__)

# ── Active loop tasks: { chat_id: asyncio.Task } ───────────────────────────────
_loop_tasks: dict[int, asyncio.Task] = {}
_last_loop_message: dict[int, int] = {}

# ── Loop metadata: { chat_id: {"interval": minutes, "message": str, "owner_id": int} }
_loop_meta: dict[int, dict] = {}

MIN_INTERVAL = 1     # minutes
MAX_INTERVAL = 1440  # 24 hours


def register(client):

    async def owner_id() -> int:
        me = await client.get_me()
        return me.id

    # ─────────────────────────────────────────────────────────────────────────
    # Core loop runner
    # ─────────────────────────────────────────────────────────────────────────
    async def run_loop(chat_id: int, interval_minutes: int, message: str):
        interval_seconds = interval_minutes * 60
        try:
            while True:
                await asyncio.sleep(interval_seconds)

                # If task was replaced/stopped, exit cleanly
                if _loop_tasks.get(chat_id) is not asyncio.current_task():
                    logger.info(f"[LoopMsg] Task for {chat_id} superseded. Exiting.")
                    return

                try:
                    old_msg = _last_loop_message.get(chat_id)

                    if old_msg:
                       try:
                            await client.delete_messages(chat_id, old_msg)
                       except Exception:
                             pass

                    sent = await client.send_message(
                     chat_id,
                     message,
                     link_preview=False
                     )

                    _last_loop_message[chat_id] = sent.id
                    logger.info(f"[LoopMsg] Sent to {chat_id}")
                except FloodWaitError as e:
                    logger.warning(f"[LoopMsg] FloodWait on {chat_id}: {e.seconds}s")
                    await asyncio.sleep(e.seconds)
                except ChatWriteForbiddenError:
                    logger.error(f"[LoopMsg] No write permission in {chat_id}. Stopping loop.")
                    _cleanup(chat_id)
                    return
                except ChannelPrivateError:
                    logger.error(f"[LoopMsg] Chat {chat_id} no longer accessible. Stopping loop.")
                    _cleanup(chat_id)
                    return
                except Exception as e:
                    logger.error(f"[LoopMsg] Failed to send in {chat_id}: {e}")
                    # Continue loop despite failure

        except asyncio.CancelledError:
            logger.info(f"[LoopMsg] Loop cancelled for {chat_id}")
            raise

    def _cleanup(chat_id: int):
        _loop_tasks.pop(chat_id, None)
        _loop_meta.pop(chat_id, None)
        _last_loop_message.pop(chat_id, None)
    # ─────────────────────────────────────────────────────────────────────────
    # .loopmsg <minutes> <message>   (supports multiline)
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.loopmsg (\d+)[ \t]+([\s\S]+)$", outgoing=True))
    async def loopmsg_cmd(event):
        chat_id = event.chat_id

        if chat_id in _loop_tasks and not _loop_tasks[chat_id].done():
            await event.edit(
                "⚠️ A loop is already running in this chat.\n"
                "Stop it first with `.stopmsg`."
            )
            return

        interval_str = event.pattern_match.group(1)
        message      = event.pattern_match.group(2).strip()

        try:
            interval = int(interval_str)
        except ValueError:
            await event.edit("❌ Invalid interval.")
            return

        if interval < MIN_INTERVAL or interval > MAX_INTERVAL:
            await event.edit(f"❌ The interval must be between {MIN_INTERVAL} and {MAX_INTERVAL} minutes.")
            return

        if not message:
            await event.edit("❌ The message cannot be empty.")
            return

        oid = await owner_id()

        task = asyncio.create_task(run_loop(chat_id, interval, message))
        _loop_tasks[chat_id] = task
        _loop_meta[chat_id] = {
            "interval": interval,
            "message":  message,
            "owner_id": oid,
        }
        
        await event.delete()
        me = await client.get_me()
        
        

        await client.send_message(
        me.id,
            f"🔁 **Loop Message Started**\n\n"
            f"Interval: **{interval} min**\n"
            f"Status: 🟢 Running\n\n"
            f"To stop it: `.stopmsg`"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # .stopmsg  → stop loop in current chat
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.stopmsg$", outgoing=True))
    async def stopmsg_cmd(event):
        chat_id = event.chat_id
        task = _loop_tasks.get(chat_id)

        if task and not task.done():
            task.cancel()
            _cleanup(chat_id)
            await event.delete()

            me = await client.get_me()

            await client.send_message(
              me.id,
             f"🛑 Loop stopped\nChat: {chat_id}"
             )
        else:
            msg1= await event.edit("⚠️ There is no active loop in this chat.")
            await msg1.delete()
    # ─────────────────────────────────────────────────────────────────────────
    # .loopstatus  → status of current chat's loop
    # ─────────────────────────────────────────────────────────────────────────
    @client.on(events.NewMessage(pattern=r"^\.loopstatus$", outgoing=True))
    async def loopstatus_cmd(event):
        chat_id = event.chat_id
        meta = _loop_meta.get(chat_id)
        task = _loop_tasks.get(chat_id)

        running = bool(task and not task.done())
        me = await client.get_me()
        if not meta:
            await event.delete()
            await client.send_message(me.id,
                f"📊 **Loop Status**\n\n"
                f"Current Chat: `{chat_id}`\n"
                f"Status: 🔴 Not configured"
            )
            return

        status = "🟢 Running" if running else "🔴 Stopped"
        await event.delete()
        await client.send_message(me.id,
            f"📊 **Loop Status**\n\n"
            f"Current Chat: `{chat_id}`\n"
            f"Status: {status}\n"
            f"Interval: **{meta['interval']} minutes**"
        )

    logger.info("[LoopMsg] Module registered.")

