# =========================
# utils/health.py
# Tiny HTTP endpoint for hosts that need an open port (e.g. a Render
# "Web Service"). It also gives an uptime pinger something to call.
#   GET /  and  GET /health   ->  200 "ok"
# A Render "Background Worker" does not need it (it is simply not started).
# =========================

import logging

from aiohttp import web

log = logging.getLogger("avi.health")


async def start_health_server(port: int):
    async def ok(_request):
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/", ok)
    app.router.add_get("/health", ok)

    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    log.info("Health endpoint listening on port %d", port)
    return runner
