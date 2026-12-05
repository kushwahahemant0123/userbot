# =========================
# handlers/__init__.py
# Register all bot handlers
# =========================

from handlers import start, help_menu, host, tagall, restart, logout, broadcast, disconnect, tagall5, forcesubscribe, font1, kang



def register_all(bot):
    start.register(bot)
    help_menu.register(bot)
    host.register(bot)
    restart.register(bot)
    logout.register(bot)
    broadcast.register(bot)
    disconnect.register(bot)
    tagall.register(bot)
    tagall5.register(bot)
    forcesubscribe.register(bot)
    font1.register(bot)
    kang.register(bot)
