# =========================
# handlers/tagall_bot.py
# /tagall <message>
# /stoptagall
# Bot + User dono admin hone chahiye
# =========================

from utils import errors
import re
import asyncio
from telethon import events
from utils.force_join import check_force_join, build_join_message

_running: dict = {}


def register(bot):

    @bot.on(events.NewMessage(
        pattern=re.compile(r"^/tagall([\s\S]*)", re.IGNORECASE)
    ))
    async def tagall(event):
        if not event.is_group:
            return await event.reply("❌ Group only command.")

        user_id = event.sender_id

        # ── Force join check ──────────────────
        not_joined = await check_force_join(bot, user_id)
        if not_joined:
            return await event.reply(
                build_join_message(not_joined),
                link_preview=False
            )

        # ── Bot admin check ───────────────────
        try:
            bot_perms = await bot.get_permissions(event.chat_id, "me")
            if not bot_perms.is_admin:
                return await event.reply(
                    "❌ Bot is not admin in this group.\n"
                    "Please make bot admin first."
                )
        except Exception as e:
            await errors.report("tagall.bot_permissions", e, user_id)
            return await event.reply("❌ We couldn't verify permissions in this group. Please try again later.")

        # ── User admin check ──────────────────
        try:
            user_perms = await bot.get_permissions(event.chat_id, user_id)
            if not user_perms.is_admin:
                return await event.reply(
                    "❌ You are not admin in this group.\n"
                    "Only admins can use /tagall."
                )
        except Exception as e:
            await errors.report("tagall.user_permissions", e, user_id)
            return await event.reply("❌ We couldn't verify your permissions. Please try again later.")

        msg = event.pattern_match.group(1).strip()
        if not msg:
            return await event.reply(
                "❌ Usage:\n`/tagall Your message here`\n\n"
                "Multi-line:\n`/tagall Hello!\nLine 2\nLine 3`"
            )

        key = (user_id, event.chat_id)
        if _running.get(key):
            return await event.reply(
                "⚠️ TagAll already running.\n"
                "Use /stoptagall to stop first."
            )

        _running[key] = True
        count  = 0
        failed = 0

        status = await event.reply("📢 TagAll started...")

        try:
            async for user in bot.iter_participants(event.chat_id):
                if not _running.get(key):
                    break

                if user.bot or user.deleted:
                    continue

                try:
                    mention = (
                        f"@{user.username}"
                        if user.username
                        else f"[{user.first_name}](tg://user?id={user.id})"
                    )
                    await bot.send_message(
                        event.chat_id,
                        f"{mention}\n{msg}",
                        parse_mode="md"
                    )
                    count += 1
                    await asyncio.sleep(3)

                except Exception:
                    failed += 1

        except Exception as e:
            await errors.report("tagall.run", e, user_id)
            await event.reply("❌ Tagging stopped unexpectedly. Please try again later.")
            return

        finally:
            _running[key] = False

        await status.edit(
            f"✅ TagAll complete!\n\n"
            f"👥 Tagged: `{count}`\n"
            f"❌ Failed: `{failed}`"
        )

    # ── /stoptagall ───────────────────────────
    @bot.on(events.NewMessage(pattern="/stoptagall"))
    async def stoptagall(event):
        user_id = event.sender_id
        key     = (user_id, event.chat_id)

        if _running.get(key):
            _running[key] = False
            await event.reply("🛑 TagAll stopped.")
        else:
            await event.reply("ℹ️ No TagAll is currently running.")

