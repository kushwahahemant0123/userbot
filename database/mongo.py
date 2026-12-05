# =========================
# database/mongo.py
# MongoDB connection + helpers
#
# Document structure:
# {
#   user_id:        int,     ← never deleted
#   phone:          str,     ← never deleted
#   session_string: str|None ← wiped on logout
#   active:         bool     ← False on logout
# }
# =========================

from motor.motor_asyncio import AsyncIOMotorClient
from config.settings import MONGO_URI, MONGO_DB

# ── CONNECTION ─────────────────────────────────
_mongo_client  = AsyncIOMotorClient(MONGO_URI)
_db            = _mongo_client[MONGO_DB]

sessions_col   = _db["sessions"]     # user sessions
bot_col        = _db["bot_session"]  # bot's own session


# ── USER SESSION HELPERS ───────────────────────

async def save_user_session(user_id: int, phone: str, session_string: str) -> None:
    """
    Upsert user document.
    user_id + phone are always preserved.
    session_string is stored and active = True.
    """
    await sessions_col.update_one(
        {"user_id": user_id},
        {"$set": {
            "user_id":        user_id,
            "phone":          phone,
            "session_string": session_string,
            "active":         True,
        }},
        upsert=True,
    )


async def get_user_session(user_id: int) -> dict | None:
    """Return the full session document for a user, or None."""
    return await sessions_col.find_one({"user_id": user_id})


async def delete_user_session(user_id: int) -> None:
    """
    Logout — wipe session_string and mark inactive.
    user_id + phone are KEPT so broadcast still works.
    """
    await sessions_col.update_one(
        {"user_id": user_id},
        {"$set": {
            "session_string": None,
            "active":         False,
        }}
    )


async def set_session_active(user_id: int, active: bool) -> None:
    """Mark a saved session as active/inactive without touching the session itself.
    /disconnect sets False (so it is NOT auto-restored on startup);
    /restart sets True again."""
    await sessions_col.update_one(
        {"user_id": user_id},
        {"$set": {"active": bool(active)}},
    )


async def get_all_user_ids() -> list[int]:
    """
    Return all user_ids ever registered.
    Used by /broadcast — includes logged-out users too.
    """
    return [
        doc["user_id"]
        async for doc in sessions_col.find({}, {"user_id": 1})
    ]


async def get_active_sessions() -> list[dict]:
    """
    Return only documents with a valid session_string.
    Used by /restart to reload active userbots.
    """
    return [
        doc
        async for doc in sessions_col.find(
            {"session_string": {"$ne": None}, "active": True}
        )
    ]


# ── BOT SESSION HELPERS ────────────────────────

async def save_bot_session(session_string: str) -> None:
    """Upsert the bot's own session string."""
    await bot_col.update_one(
        {"_id": "bot"},
        {"$set": {"session_string": session_string}},
        upsert=True,
    )


async def get_bot_session() -> str | None:
    """Return the bot session string, or None if not saved yet."""
    doc = await bot_col.find_one({"_id": "bot"})
    return doc["session_string"] if doc else None
