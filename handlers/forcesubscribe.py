# ==========================================
# handlers/forcesubscribe.py
# Force Subscribe System
# Instant Delete Messages
# ==========================================

import asyncio

from telethon import events, Button

from telethon.tl.functions.channels import (
    GetParticipantRequest
)

from config.settings import OWNER_ID


# ==========================================
# SETTINGS
# ==========================================

FORCE_SUB = {}

WARNING_MESSAGES = {}


# ==========================================
# Register
# ==========================================

def register(bot):

    # ======================================
    # /forcesub on @channel
    # /forcesub off
    # ======================================
    @bot.on(events.NewMessage(
        pattern=r"^/forcesub (on|off)(?:\s+(.+))?$"
    ))
    async def forcesub(event):

        # ==================================
        # Owner Only
        # ==================================
        if event.sender_id != OWNER_ID:

            return await event.reply(
                "❌ Only owner can use this."
            )

        # ==================================
        # Group Only
        # ==================================
        if not event.is_group:
            return

        mode = (
            event.pattern_match.group(1)
            .lower()
        )

        channel = event.pattern_match.group(2)

        # ==================================
        # Enable
        # ==================================
        if mode == "on":

            if not channel:

                return await event.reply(
                    "❌ Usage:\n"
                    "/forcesub on @channel"
                )

            FORCE_SUB[event.chat_id] = channel

            await event.reply(
                f"✅ Force subscribe enabled.\n\n"
                f"Channel: {channel}"
            )

        # ==================================
        # Disable
        # ==================================
        else:

            FORCE_SUB.pop(
                event.chat_id,
                None
            )

            await event.reply(
                "❌ Force subscribe disabled."
            )

    # ======================================
    # Force Subscribe Checker
    # ======================================
    @bot.on(events.NewMessage)
    async def force_sub_checker(event):

        # ==================================
        # Group Only
        # ==================================
        if not event.is_group:
            return

        # ==================================
        # Ignore Service Messages
        # ==================================
        if (
            not event.message
            or not getattr(
                event.message,
                "message",
                None
            )
        ):
            return

        # ==================================
        # Feature Enabled?
        # ==================================
        channel = FORCE_SUB.get(
            event.chat_id
        )

        if not channel:
            return

        # ==================================
        # Get Sender
        # ==================================
        sender = await event.get_sender()

        if not sender:
            return

        # ==================================
        # Ignore Bots
        # ==================================
        if getattr(sender, "bot", False):
            return

        # ==================================
        # Ignore Owner
        # ==================================
        if sender.id == OWNER_ID:
            return

        # ==================================
        # Ignore Admins
        # ==================================
        try:

            perms = await bot.get_permissions(
                event.chat_id,
                sender.id
            )

            if perms.is_admin:
                return

        except:
            pass

        # ==================================
        # Check Channel Membership
        # ==================================
        try:

            await bot(
                GetParticipantRequest(
                    channel=channel,
                    participant=sender.id
                )
            )

            # User joined
            return

        except:

            # User not joined
            pass

        # ==================================
        # Delete User Message Instantly
        # ==================================
        try:

            if event.message.id:

                await bot.delete_messages(
                    event.chat_id,
                    event.message.id
                )

        except Exception as e:

            print(
                f"Delete Error: {e}"
            )

            return

        # ==================================
        # Delete Old Warning
        # ==================================
        old = WARNING_MESSAGES.get(
            (event.chat_id, sender.id)
        )

        try:

            if old:
                await old.delete()

        except:
            pass

        # ==================================
        # Mention
        # ==================================
        mention = (
            f"@{sender.username}"
            if sender.username
            else (
                f"[{sender.first_name}]"
                f"(tg://user?id="
                f"{sender.id})"
            )
        )

        # ==================================
        # Send Warning
        # ==================================
        msg = await bot.send_message(
            event.chat_id,
            (
                f"🚫 Access Denied!\n\n"
                f"{mention}\n\n"
                f"You must join our official "
                f"channel to chat in this group."
            ),
            buttons=[
                [
                    Button.url(
                        "🔔 Join Channel",
                        (
                            "https://t.me/"
                            f"{channel.replace('@', '')}"
                        )
                    )
                ]
            ],
            parse_mode="md"
        )

        WARNING_MESSAGES[
            (
                event.chat_id,
                sender.id
            )
        ] = msg

        # ==================================
        # Auto Delete Warning
        # ==================================
        await asyncio.sleep(15)

        try:

            await msg.delete()

        except:
            pass
