# =========================
# utils/state.py
# All shared in-memory state
# =========================

user_state:      dict = {}   # user_id -> step string
pending_login:   dict = {}   # user_id -> {client, phone, phone_code_hash}
active_clients:  dict = {}   # user_id -> TelegramClient

# ── Tag command flags ──────────────────────────
running_tagall:  dict = {}   # (chat_id, uid) -> bool
running_onetag:  dict = {}   # (chat_id, uid) -> bool
running_emojitag:dict = {}   # (chat_id, uid) -> bool
running_randomtag:dict= {}   # (chat_id, uid) -> bool
running_vctag:   dict = {}   # (chat_id, uid) -> bool
running_gntag:   dict = {}   # (chat_id, uid) -> bool
running_gmtag:   dict = {}   # (chat_id, uid) -> bool
running_shtag:   dict = {}   # (chat_id, uid) -> bool
running_avitagall:dict ={}   # (chat_id, uid) -> bool
