# =========================
# utils/client_builder.py
# Builds TelegramClient objects
# from DB session strings
# =========================

from telethon import TelegramClient
from telethon.sessions import StringSession
from config.settings import API_ID, API_HASH, BOT_TOKEN
from database.mongo import get_bot_session, save_bot_session


async def build_bot_client() -> TelegramClient:
    """
    Load bot session from MongoDB and return a started client.
    No .session files — pure StringSession from DB.
    """
    saved = await get_bot_session()
    
    
    client = TelegramClient(
        StringSession(saved or ""),
        API_ID,
        API_HASH,
    )

    await client.start(bot_token=BOT_TOKEN)

    # Persist refreshed session back to DB
    await save_bot_session(client.session.save())

    return client


def build_user_client(session_string: str = "") -> TelegramClient:
    """
    Return a fresh (not yet connected) user TelegramClient.
    Pass a saved session_string to restore an existing session.
    """
    return TelegramClient(
        StringSession(session_string),
        API_ID,
        API_HASH,
       
    
    )
