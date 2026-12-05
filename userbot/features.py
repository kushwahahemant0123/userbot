# =========================
# userbot/features.py
# Master loader — registers
# all userbot modules on
# each connected client
# =========================

from userbot.modules import (
    tagall, emojitag, specialtag,
     admin, utility, avitagall, premi, 
    afk, notes, filter_words, clone,
    welcome, misc, help, broadpcs, chatbot, loopmsg, translate, autoword, gcallreply, allmediaforward, higcallreply,
)
import userbot.modules.approveall as approveall
from config.settings import GROQ_API_KEY
_MODULE_LOADERS = [
    tagall, emojitag, specialtag, clone,
    admin, utility, avitagall, premi,
    afk, notes, filter_words,
    welcome, misc, help, broadpcs, approveall, loopmsg, translate, autoword,gcallreply, allmediaforward, higcallreply,
]


async def load_userbot_features(client):
    """Register all userbot module handlers on the given client."""
    for module in _MODULE_LOADERS:
        module.register(client)
    chatbot.register(client, GROQ_API_KEY)
