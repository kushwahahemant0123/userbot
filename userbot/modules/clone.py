# =========================
# userbot/modules/clone.py
# .clone <reply/username/id>
# .revert
# Fix: sirf apna client respond kare
# =========================

from utils import errors
import os
from telethon import events
from telethon.tl.functions.account import UpdateProfileRequest
from telethon.tl.functions.photos import (
    UploadProfilePhotoRequest,
    DeletePhotosRequest,
)
from telethon.tl.functions.users import GetFullUserRequest

original_profiles = {}


async def _resolve_target(client, event):
    if event.reply_to_msg_id:
        reply = await event.get_reply_message()
        if not reply:
            return None, "❌ Replied message not found."

        target = await reply.get_sender()

        if not target and reply.sender_id:
            try:
                target = await client.get_entity(reply.sender_id)
            except Exception:
                async for dialog in client.iter_dialogs():
                    try:
                        if dialog.is_group or dialog.is_channel:
                            async for user in client.iter_participants(dialog.id):
                                if user.id == reply.sender_id:
                                    target = user
                                    break
                        if target:
                            break
                    except Exception:
                        pass

        if not target:
            return None, "❌ Unable to fetch replied user."
        return target, None

    arg = (event.pattern_match.group(1) or "").strip()
    if not arg:
        return None, "❌ Reply to a user or give `.clone username/userid`"

    try:
        if arg.lstrip("@").isdigit():
            uid    = int(arg.lstrip("@"))
            target = None
            async for dialog in client.iter_dialogs():
                try:
                    if dialog.is_group or dialog.is_channel:
                        async for user in client.iter_participants(dialog.id):
                            if user.id == uid:
                                target = user
                                break
                    if target:
                        break
                except Exception:
                    pass
            if not target:
                return None, "❌ User not found in accessible groups."
        else:
            target = await client.get_entity(arg)
    except Exception as e:
        return None, "❌ User not found."

    return target, None


def register(client):

    # ── KEY FIX ───────────────────────────────
    # client ka me.id fetch karo REGISTER ke waqt
    # Phir har event mein sirf yahi ID allow karo
    # Isse doosre clients ke events ignore ho jaate
    _me_id = None

    async def _init_me():
        nonlocal _me_id
        me    = await client.get_me()
        _me_id = me.id

    # Register hote hi me.id store karo
    client.loop.create_task(_init_me())

    # ── .clone ────────────────────────────────
    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^\.clone(?:\s+(.*))?$"
    ))
    async def clone_user(event):
        # Sirf is client ka owner — baaki sab ignore
        if _me_id and event.sender_id != _me_id:
            return

        me = await client.get_me()

        target, err = await _resolve_target(client, event)
        if err:
            return await event.reply(err)

        if target.id == me.id:
            return await event.reply("❌ Cannot clone yourself.")

        try:
            status = await event.reply("⏳ Cloning profile...")

            # Backup original agar pehli baar hai
            if me.id not in original_profiles:
                me_full = await client(GetFullUserRequest("me"))
                original_profiles[me.id] = {
                    "first_name": me.first_name or "",
                    "last_name":  me.last_name  or "",
                    "bio":        me_full.full_user.about or "",
                }

            target_full = await client(GetFullUserRequest(target.id))
            first_name  = target.first_name or ""
            last_name   = target.last_name  or ""
            bio         = target_full.full_user.about or ""

            # Name + Bio update
            await client(UpdateProfileRequest(
                first_name=first_name,
                last_name=last_name,
                about=bio,
            ))

            # Photo download + upload
            photo_path = await client.download_profile_photo(
                target,
                file=f"clone_{me.id}_{target.id}.jpg"
            )

            photo_msg = ""
            if photo_path:
                uploaded = await client.upload_file(photo_path)
                await client(UploadProfilePhotoRequest(file=uploaded))
                if os.path.exists(photo_path):
                    os.remove(photo_path)
            else:
                photo_msg = "\n⚠️ No profile photo — only name & bio cloned."

            await status.edit(
                f"✅ Cloned **{first_name}** successfully!{photo_msg}\n\n"
                f"Use `.revert` to restore your profile."
            )

        except Exception as e:
            await errors.report("clone", e)
            await event.reply("❌ We couldn't clone that profile. Please try again later.")

    # ── .revert ───────────────────────────────
    @client.on(events.NewMessage(
        outgoing=True,
        pattern=r"^\.revert$"
    ))
    async def revert_clone(event):
        # Sirf is client ka owner
        if _me_id and event.sender_id != _me_id:
            return

        me = await client.get_me()

        if me.id not in original_profiles:
            return await event.reply(
                "❌ No backup found.\n"
                "Either never cloned or already reverted."
            )

        data = original_profiles[me.id]

        try:
            status = await event.reply("⏳ Reverting profile...")

            await client(UpdateProfileRequest(
                first_name=data["first_name"],
                last_name=data["last_name"],
                about=data["bio"],
            ))

            photos = await client.get_profile_photos("me", limit=1)
            if photos:
                await client(DeletePhotosRequest(id=photos))

            del original_profiles[me.id]

            await status.edit("✅ Original profile restored!")

        except Exception as e:
            await errors.report("revert", e)
            await event.reply("❌ We couldn't restore your profile. Please try again later.")

