# =========================
# main.py
# Entry point — nothing else
# =========================

import asyncio
import logging
import sys

import nest_asyncio

from config import settings

nest_asyncio.apply()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logging.getLogger("telethon").setLevel(logging.WARNING)
log = logging.getLogger("avi.main")


async def main() -> int:
    # Check the configuration BEFORE importing anything that connects to a
    # database or to Telegram. Details go to the server log only.
    missing = settings.missing_required_settings()
    if missing:
        log.critical(
            "Missing or placeholder settings: %s. Set them as environment "
            "variables (see .env.example / DEPLOY.md).", ", ".join(missing),
        )
        return 1

    from utils.client_builder import build_bot_client
    from utils.state import active_clients
    from utils import errors
    from handlers import register_all

    print("🤖 Starting bot... (Pure DB mode — no session files)")

    health_runner = None
    if settings.PORT or settings.HEALTH_SERVER:
        from utils.health import start_health_server
        health_runner = await start_health_server(settings.PORT or 10000)

    bot = await build_bot_client()
    errors.set_bot(bot)
    register_all(bot)

    restore_task = None
    if settings.RESTORE_ON_START:
        from utils.restore import restore_all_sessions
        restore_task = asyncio.create_task(restore_all_sessions())

    print("✅ Bot running.")
    try:
        await bot.run_until_disconnected()
    finally:
        if restore_task is not None and not restore_task.done():
            restore_task.cancel()
        for client in list(active_clients.values()):
            try:
                await client.disconnect()
            except Exception:
                pass
        if health_runner is not None:
            await health_runner.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
