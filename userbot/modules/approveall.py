# ==========================================
# userbot/modules/approveall.py
# .approvependingall
# Silent auto approve join requests
# Silent delete join messages
# ==========================================

from utils import errors
from telethon import events

from telethon.tl.functions.messages import (
    GetChatInviteImportersRequest,
    HideAllChatJoinRequestsRequest
)

from telethon.tl.types import (
    InputUserEmpty
)

# ==========================================
# Auto Clean Chats
# ==========================================

AUTO_CLEAN_CHATS = set()


# ==========================================
# Register
# ==========================================

def register(client):

    # ======================================
    # .approvependingall
    # ======================================
    @client.on(events.NewMessage(
        pattern=r"^\.approvependingall$"
    ))
    async def approve_pending(event):

        # ==================================
        # Group Only
        # ==================================
        if not event.is_group:

            return await event.reply(
                "❌ Group only command."
            )

        # ==================================
        # Admin Check
        # ==================================
        try:

            perms = await client.get_permissions(
                event.chat_id,
                event.sender_id
            )

            if not perms.is_admin:

                return await event.reply(
                    "❌ You are not admin."
                )

        except:
            return

        # ==================================
        # Status
        # ==================================
        status = await event.reply(
            "⏳ Approving pending requests..."
        )

        try:

            # ==================================
            # Peer
            # ==================================
            peer = await client.get_input_entity(
                event.chat_id
            )

            # ==================================
            # Fetch Requests
            # ==================================
            result = await client(
                GetChatInviteImportersRequest(
                    peer=peer,
                    requested=True,
                    subscription_expired=False,
                    offset_date=None,
                    offset_user=InputUserEmpty(),
                    limit=1000
                )
            )

            requests = result.importers

            # ==================================
            # No Requests
            # ==================================
            if not requests:

                return await status.edit(
                    "ℹ️ No pending requests found."
                )

            approved = len(requests)

            # ==================================
            # Approve ALL Requests
            # ==================================
            await client(
                HideAllChatJoinRequestsRequest(
                    peer=peer,
                    approved=True,
                    link=None
                )
            )

            # ==================================
            # Enable Silent Cleaning
            # ==================================
            AUTO_CLEAN_CHATS.add(
                event.chat_id
            )

            # ==================================
            # Final Result
            # ==================================
            await status.edit(
                "✅ Pending requests approved!\n\n"
                f"👥 Approved: `{approved}`\n"
                f"❌ Failed: `0`\n\n"
                "🧹 Silent join cleaning enabled."
            )

        except Exception as e:

            await errors.report("approveall", e)
            await status.edit("❌ We couldn't approve the requests. Please try again later.")

    # ======================================
    # .autocleanjoin on/off
    # ======================================
    @client.on(events.NewMessage(
        pattern=r"^\.autocleanjoin (on|off)$"
    ))
    async def autoclean_toggle(event):

        if not event.is_group:
            return

        mode = (
            event.pattern_match.group(1)
            .lower()
        )

        if mode == "on":

            AUTO_CLEAN_CHATS.add(
                event.chat_id
            )

            await event.reply(
                "🧹 Auto clean join enabled."
            )

        else:

            AUTO_CLEAN_CHATS.discard(
                event.chat_id
            )

            await event.reply(
                "❌ Auto clean join disabled."
            )

    # ======================================
    # Delete Joined Messages
    # ======================================
    @client.on(events.ChatAction)
    async def delete_join_message(event):

        if event.chat_id not in AUTO_CLEAN_CHATS:
            return

        if (
            event.user_joined
            or event.user_added
        ):

            try:

                await event.delete()

            except Exception as e:

                print(
                    f"Delete Error: {e}"
                )
