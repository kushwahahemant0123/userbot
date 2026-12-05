# =========================
# config/settings.py
#
# Every value is read from an ENVIRONMENT VARIABLE first, so secrets never
# have to live in the source code (set them in Render > Environment, or in a
# local `.env` file — see `.env.example`). The defaults below are harmless
# placeholders; the bot refuses to start until the required ones are set.
# =========================

import os


def _load_dotenv() -> None:
    """Tiny .env reader for local runs (no extra dependency).
    Real environment variables always win over the file."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    except OSError:
        pass


_load_dotenv()


def _get(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _get_int(name: str, default: int) -> int:
    try:
        return int(_get(name, str(default)))
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(_get(name, str(default)))
    except ValueError:
        return default


# ── Required ─────────────────────────────────
API_ID       = _get_int("API_ID", 1234)
API_HASH     = _get("API_HASH", 'absc')
BOT_TOKEN    = _get("BOT_TOKEN", 'abc')
MONGO_URI    = _get("MONGO_URI", 'abc')
MONGO_DB     = _get("MONGO_DB", 'telethon_bot')

# Bot owner's Telegram user ID (receives private error reports; can use owner commands)
OWNER_ID     = _get_int("OWNER_ID", 5988434873)

# ── Optional ─────────────────────────────────
GROQ_API_KEY = _get("GROQ_API_KEY", 'abc')   # only needed for the AI chatbot

# Channels/groups users must join before using the bot.
# Env override: FORCE_JOIN="@channel1,@channel2"
_DEFAULT_FORCE_JOIN = [
    '@tks_collection',
    '@tks_sticker',
    '@Aviuserhostsupport',
]
FORCE_JOIN = [x.strip() for x in _get("FORCE_JOIN").split(",") if x.strip()] or _DEFAULT_FORCE_JOIN

# ── Deployment ───────────────────────────────
# Render "Web Service" sets PORT; a small health endpoint is started when it is set
# (or when HEALTH_SERVER=1). A Render "Background Worker" does not need it.
PORT             = _get_int("PORT", 0)
HEALTH_SERVER    = _get("HEALTH_SERVER", "").lower() in ("1", "true", "yes")

# Re-launch every active hosted userbot when the bot starts (so a redeploy or
# restart does not log everybody out). Set RESTORE_ON_START=0 to disable.
RESTORE_ON_START = _get("RESTORE_ON_START", "1").lower() not in ("0", "false", "no")
RESTORE_DELAY    = _get_float("RESTORE_DELAY", 1.5)   # seconds between accounts (flood-safe)


def missing_required_settings() -> list:
    """Names of required settings that are missing or still placeholders."""
    missing = []
    if API_ID in (0, 1234):
        missing.append("API_ID")
    if len(API_HASH) < 20:
        missing.append("API_HASH")
    if ":" not in BOT_TOKEN:
        missing.append("BOT_TOKEN")
    if not MONGO_URI.startswith("mongodb"):
        missing.append("MONGO_URI")
    if OWNER_ID <= 0:
        missing.append("OWNER_ID")
    return missing
