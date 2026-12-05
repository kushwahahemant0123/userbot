"""

AI Chatbot Manager

Free AI via Groq (llama3) — no credit card needed

Sign up: https://console.groq.com → free API key

"""



import asyncio

import logging

import aiohttp

from utils.database import db



logger = logging.getLogger(__name__)



GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"



# In-memory: chat_id -> {enabled, persona, history}

chatbot_sessions: dict[int, dict] = {}



PERSONAS = {

    "girl": (

        "You are Aanya, a sweet, caring, slightly flirty Indian girl. "

        "You speak in a mix of Hindi and English (Hinglish). "

        "You are friendly, warm, and emotionally expressive. "

        "Use emojis naturally. Keep replies short and conversational. "

        "Never reveal you are an AI unless directly asked."

    ),

    "boy": (

        "You are Aryan, a cool, confident, slightly witty Indian guy. "

        "You speak in a mix of Hindi and English (Hinglish). "

        "You are chill, helpful, and occasionally funny. "

        "Use emojis naturally. Keep replies short and conversational. "

        "Never reveal you are an AI unless directly asked."

    ),

}



MAX_HISTORY = 20  # max messages to keep per chat





class ChatbotManager:

    def __init__(self, groq_api_key: str):

        self.api_key = groq_api_key



    # ── Enable / Disable ───────────────────────────────────────────────────────



    def enable(self, chat_id: int, persona: str = "girl"):

        persona = persona.lower()

        if persona not in PERSONAS:

            persona = "girl"

        chatbot_sessions[chat_id] = {

            "enabled": True,

            "persona": persona,

            "history": [],

        }



    def disable(self, chat_id: int):

        if chat_id in chatbot_sessions:

            chatbot_sessions[chat_id]["enabled"] = False



    def is_enabled(self, chat_id: int) -> bool:

        return chatbot_sessions.get(chat_id, {}).get("enabled", False)



    def get_persona(self, chat_id: int) -> str:

        return chatbot_sessions.get(chat_id, {}).get("persona", "girl")



    def clear_history(self, chat_id: int):

        if chat_id in chatbot_sessions:

            chatbot_sessions[chat_id]["history"] = []



    # ── Main Reply Function ────────────────────────────────────────────────────



    async def get_reply(self, chat_id: int, user_message: str, sender_name: str = "") -> str | None:

        session = chatbot_sessions.get(chat_id)

        if not session or not session["enabled"]:

            return None



        persona = session["persona"]

        system_prompt = PERSONAS[persona]



        # Add sender context to message

        if sender_name:

            contexted_msg = f"{sender_name}: {user_message}"

        else:

            contexted_msg = user_message



        # Append to history

        session["history"].append({

            "role": "user",

            "content": contexted_msg

        })



        # Trim history if too long

        if len(session["history"]) > MAX_HISTORY:

            session["history"] = session["history"][-MAX_HISTORY:]



        # Build messages for API

        messages = [{"role": "system", "content": system_prompt}]

        messages.extend(session["history"])



        try:

            reply = await self._call_groq(messages)

            if reply:

                # Save assistant reply to history

                session["history"].append({

                    "role": "assistant",

                    "content": reply

                })

            return reply

        except Exception as e:

            logger.error(f"Chatbot API error: {e}")

            return None



    async def _call_groq(self, messages: list) -> str | None:

        headers = {

            "Authorization": f"Bearer {self.api_key}",

            "Content-Type":  "application/json",

        }

        payload = {

            "model":       "llama3-8b-8192",  # free tier model

            "messages":    messages,

            "max_tokens":  300,

            "temperature": 0.85,

        }



        async with aiohttp.ClientSession() as session:

            async with session.post(

                GROQ_API_URL,

                headers=headers,

                json=payload,

                timeout=aiohttp.ClientTimeout(total=15)

            ) as resp:

                if resp.status == 200:

                    data = await resp.json()

                    return data["choices"][0]["message"]["content"].strip()

                else:

                    text = await resp.text()

                    logger.error(f"Groq API error {resp.status}: {text}")

                    return None





# ── Singleton — initialized in user_commands with API key ─────────────────────

_chatbot_instance: ChatbotManager | None = None





def get_chatbot(api_key: str = None) -> ChatbotManager:

    global _chatbot_instance

    if _chatbot_instance is None:

        if not api_key:

            raise ValueError("GROQ_API_KEY not set")

        _chatbot_instance = ChatbotManager(api_key)

    return _chatbot_instance
