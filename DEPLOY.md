# Deploying on Render

## 1. Prepare
1. Push this project to a **private** GitHub repository (the folder that contains `main.py` is the repo root).
2. `.gitignore` already excludes `.env` and `*.session`. Never commit real secrets.
3. Create a MongoDB database (MongoDB Atlas free tier works). In Atlas → *Network Access*, allow
   `0.0.0.0/0` (Render's outgoing IPs change) and use a strong database password.

## 2. Environment variables
Set these in Render → your service → **Environment** (same names as `.env.example`):

| Name | Required | Notes |
|---|---|---|
| `API_ID`, `API_HASH` | yes | from https://my.telegram.org |
| `BOT_TOKEN` | yes | from @BotFather |
| `MONGO_URI` | yes | `mongodb+srv://...` |
| `MONGO_DB` | no | default `telethon_bot` |
| `OWNER_ID` | yes | your Telegram user ID — you receive private error reports |
| `GROQ_API_KEY` | no | only for the AI chatbot |
| `FORCE_JOIN` | no | `@chan1,@chan2` (overrides the default list) |
| `RESTORE_ON_START` | no | `1` (default) restores all active hosted userbots on every start |
| `PYTHON_VERSION` | recommended | e.g. `3.12.8` |

If a required value is missing the bot logs `Missing or placeholder settings: ...` and stops.

## 3a. Background Worker (recommended)
Render → **New → Background Worker** → connect the repo.
* Build command: `pip install -r requirements.txt`
* Start command: `python main.py`
* Plan: Starter (a worker never sleeps)

(You can also use *New → Blueprint*; `render.yaml` is included.)

## 3b. Free Web Service (works, but needs a pinger)
Render → **New → Web Service**, plan **Free**, same build/start commands.
* The bot detects Render's `PORT` and serves `GET /health` → `ok` automatically.
* A free web service sleeps after ~15 minutes without incoming traffic, so add a pinger
  (UptimeRobot / cron-job.org) that calls `https://<your-service>.onrender.com/health` every 5–10 minutes.
* The free filesystem is temporary, but this bot stores everything in MongoDB, so nothing is lost.

## 4. After the first deploy
1. Open the logs and look for `✅ Bot running.`
2. Send `/start` and `/help` to the bot.
3. Active hosted userbots are restored automatically on every start (staggered, one at a time).
   Users who used `/disconnect` or `/logout` stay off on purpose.

## Important
* Run the bot in **one place only**. The bot and every hosted account use session strings stored in
  MongoDB. Running the old server (Termux/VPS) and Render at the same time makes Telegram invalidate
  the sessions (`AUTH_KEY_DUPLICATED`), and users would have to host again. Stop the old one first.
* Settings kept in memory (AFK, chatbot settings, force-subscribe, auto-clean) reset on every restart.
* Users never see technical errors. Details are written to the log and sent privately to `OWNER_ID`.
