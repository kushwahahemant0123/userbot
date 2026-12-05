#handlers/tagall5_bot.py

# ==========================================
# handlers/tagall5_bot.py
# /tagall5
# Tags 5 users in one message
# Multi-line message support
# Bot only
# ==========================================

from utils import errors
import re
import asyncio

from telethon import events

_running = {}


# ==========================================
# Register
# ==========================================

def register(bot):

    # ======================================
    # /tagall5
    # ======================================
    @bot.on(events.NewMessage(
    pattern=re.compile(
        r"^/ftagall(?:\s+([\s\S]+))?$",
        re.IGNORECASE
    )
))
    async def tagall5(event):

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

            perms = await bot.get_permissions(
                event.chat_id,
                event.sender_id
            )

            if not perms.is_admin:

                return await event.reply(
                    "❌ Only admins can "
                    "use this command."
                )

        except:
            return

        # ==================================
        # Message
        # ==================================
        msg = (
            event.pattern_match.group(1)
            or ""
        ).strip()

        if not msg:

            return await event.reply(
                "❌ Usage:\n\n"
                "/ftagall Hello\n\n"
                "Multi-line supported."
            )

        key = (
            event.sender_id,
            event.chat_id
        )

        # ==================================
        # Running Check
        # ==================================
        if _running.get(key):

            return await event.reply(
                "⚠️ TagAll already running."
            )

        _running[key] = True

        status = await event.reply(
            "📢 TagAll started..."
        )

        count = 0
        failed = 0

        mentions = []

        try:

            async for user in bot.iter_participants(
                event.chat_id
            ):

                if not _running.get(key):
                    break

                if user.bot or user.deleted:
                    continue

                mention = (
                    f"@{user.username}"
                    if user.username
                    else (
                        f"[{user.first_name}]"
                        f"(tg://user?id={user.id})"
                    )
                )

                mentions.append(mention)

                # ==========================
                # Send Every 5 Users
                # ==========================
                if len(mentions) == 5:

                    try:

                        text = (
                            " ".join(mentions)
                            + "\n\n"
                            + msg
                        )

                        await bot.send_message(
                            event.chat_id,
                            text,
                            parse_mode="md"
                        )

                        count += 5

                        mentions.clear()

                        await asyncio.sleep(2)

                    except:

                        failed += 5

            # ==================================
            # Remaining Users
            # ==================================
            if mentions:

                try:

                    text = (
                        " ".join(mentions)
                        + "\n\n"
                        + msg
                    )

                    await bot.send_message(
                        event.chat_id,
                        text,
                        parse_mode="md"
                    )

                    count += len(mentions)

                except:

                    failed += len(mentions)

        except Exception as e:

            await errors.report("ftagall", e, event.sender_id)
            return await status.edit("❌ Tagging stopped unexpectedly. Please try again later.")

        finally:

            _running[key] = False

        # ==================================
        # Final Status
        # ==================================
        await status.edit(
            "✅ TagAll complete!\n\n"
            f"👥 Tagged: `{count}`\n"
            f"❌ Failed: `{failed}`"
        )

    # ======================================
    # /stopftagall
    # ======================================
    @bot.on(events.NewMessage(
    pattern=re.compile(
        r"^/(?:stopftagall|stopftagall@AviUserhostbot)$",
        re.IGNORECASE
    )
))
    async def stoptagall5(event):

        key = (
            event.sender_id,
            event.chat_id
        )

        if _running.get(key):

            _running[key] = False

            await event.reply(
                "🛑 TagAll stopped."
            )

        else:

            await event.reply(
                "ℹ️ No active TagAll."
            )
