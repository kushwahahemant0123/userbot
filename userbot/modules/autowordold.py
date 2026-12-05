"""
autoword.py
Automatic 5-letter Telegram Wordle-style game solver plugin for an
existing authenticated Telethon userhost/userbot.

Usage from the host application:

    from autoword import register
    register(client)

This module does NOT create a TelegramClient, does NOT call client.start(),
and does NOT perform any authentication. It attaches event handlers to the
client instance that is passed in.

Commands (sent as outgoing messages by the account owner / authorized users):

    .autoword       -> start solving the 5-letter game in the current chat
    .stopautoword   -> stop solving the 5-letter game in the current chat
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from telethon import events
from telethon.errors import FloodWaitError

logger = logging.getLogger("autoword")

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

WORDLIST_PATH = Path(__file__).resolve().parent / "words.txt"

# If you know the game bot's numeric id and/or username, set them here to
# restrict which sender's messages are treated as game feedback. If left as
# None, feedback is associated purely by chat_id + "next expected reply".
GAME_BOT_ID: Optional[int] = None
GAME_BOT_USERNAME: Optional[str] = "WordSeekBot"

FIRST_GUESS = "arise"

# Randomized delay range between actions (instead of a fixed delay) to keep
# a more human, less bursty send pattern and stay comfortably under
# Telegram's own flood/anti-spam thresholds.
GUESS_DELAY_MIN = 2.5
GUESS_DELAY_MAX = 5.5
RESPONSE_TIMEOUT = 20      # seconds to wait for the game bot's reply
MAX_ATTEMPTS = 30

# How long AutoWord's own status/utility messages (start/stop/warning notices)
# stay visible before being auto-deleted, to keep the chat clean. This does
# NOT apply to actual gameplay messages (/new5, guesses), which stay.
STATUS_MESSAGE_LIFETIME = 4

# Simple configurable owner/admin mechanism. If your host application already
# has a permission utility, replace the body of is_authorized() to call it.
AUTHORIZED_USER_IDS: set[int] = set()   # e.g. {123456789}
ALLOW_CHAT_OWNER_ONLY = False           # if True, only the "me" account may run it

# --------------------------------------------------------------------------- #
# Emoji / color constants
# --------------------------------------------------------------------------- #

GREEN_EMOJIS = {"🟩", "🟢", "✅"}
YELLOW_EMOJIS = {"🟨", "🟡", "🟧", "🟠"}
RED_EMOJIS = {"🟥", "🔴", "⬛", "⬜", "🔲", "🔳", "❌", "🟦", "🔵", "🟪", "🟣"}

COLOR_GREEN = "green"
COLOR_YELLOW = "yellow"
COLOR_RED = "red"

_EMOJI_TO_COLOR = {}
for _e in GREEN_EMOJIS:
    _EMOJI_TO_COLOR[_e] = COLOR_GREEN
for _e in YELLOW_EMOJIS:
    _EMOJI_TO_COLOR[_e] = COLOR_YELLOW
for _e in RED_EMOJIS:
    _EMOJI_TO_COLOR[_e] = COLOR_RED

_ALL_COLOR_EMOJIS = "".join(GREEN_EMOJIS | YELLOW_EMOJIS | RED_EMOJIS)

# Matches a line containing 5 color emojis (with or without spaces between
# them, possibly interleaved with variation-selector characters) followed by
# (or preceded by) a 5-letter word, in either order, with optional markdown
# bold markers (** or __) or HTML tags around the word.
_LINE_RE = re.compile(
    r"(?P<colors>(?:[" + _ALL_COLOR_EMOJIS + r"]\s*){5})"
    r"[\s|:>-]*"
    r"(?P<word1>[A-Za-z]{5})?"
    r"|"
    r"(?P<word2>[A-Za-z]{5})"
    r"[\s|:>-]*"
    r"(?P<colors2>(?:[" + _ALL_COLOR_EMOJIS + r"]\s*){5})"
)

_SUCCESS_RE = re.compile(r"guessed\s+it\s+correctly", re.IGNORECASE)
_CORRECT_WORD_RE = re.compile(r"Correct\s+Word\s*:\s*([A-Za-z]{5})", re.IGNORECASE)
_GAMEOVER_RE = re.compile(
    r"\b(game\s*over|you\s+lost|no\s+more\s+attempts)\b", re.IGNORECASE
)
_ALREADY_ACTIVE_RE = re.compile(r"already\s+a\s+game\s+in\s+progress", re.IGNORECASE)
_WORD_TAKEN_RE = re.compile(
    r"already\s+guessed\s+your\s+word|please\s+try\s+another\s+one", re.IGNORECASE
)
_GAME_STARTED_RE = re.compile(
    r"game\s+started|guess\s+the\s+5-letter\s+word", re.IGNORECASE
)


def _strip_html_markdown(text: str) -> str:
    """Remove simple HTML tags and markdown bold/italic markers."""
    text = re.sub(r"<[^>]+>", "", text)
    text = text.replace("**", "").replace("__", "").replace("*", "").replace("_", "")
    return text


def _strip_variation_selectors(text: str) -> str:
    # Remove Unicode variation selectors and zero-width joiners that
    # sometimes appear attached to emoji.
    return re.sub(r"[\uFE0E\uFE0F\u200D]", "", text)


def _normalize_stylized_letters(text: str) -> str:
    """Many game bots render words using stylized Unicode letters (e.g. the
    Mathematical Alphanumeric Symbols block used for fake-bold/italic text:
    𝗔𝗥𝗜𝗦𝗘, 𝘈𝘙𝘐𝘚𝘌, 𝔸ℝ𝕀𝕊𝔼, etc.) instead of plain ASCII A-Z. NFKD
    compatibility decomposition maps these back to normal ASCII letters
    while leaving emoji and ordinary text unaffected."""
    return unicodedata.normalize("NFKD", text)


# --------------------------------------------------------------------------- #
# Word list loading
# --------------------------------------------------------------------------- #

def load_word_list(path: Path = WORDLIST_PATH) -> list[str]:
    if not path.exists():
        logger.error("AutoWord word list not found at %s", path)
        return []

    seen: set[str] = set()
    words: list[str] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                w = line.strip().lower()
                if len(w) == 5 and w.isalpha() and w not in seen:
                    seen.add(w)
                    words.append(w)
    except OSError as exc:
        logger.error("Failed to read word list %s: %s", path, exc)
        return []

    logger.info("AutoWord loaded %d candidate words", len(words))
    return words


WORD_LIST: list[str] = load_word_list()

# Common letter frequency (English), used for guess scoring.
_LETTER_FREQ = {
    "e": 12.7, "t": 9.1, "a": 8.2, "o": 7.5, "i": 7.0, "n": 6.7, "s": 6.3,
    "h": 6.1, "r": 6.0, "d": 4.3, "l": 4.0, "c": 2.8, "u": 2.8, "m": 2.4,
    "w": 2.4, "f": 2.2, "g": 2.0, "y": 2.0, "p": 1.9, "b": 1.5, "v": 1.0,
    "k": 0.8, "j": 0.15, "x": 0.15, "q": 0.10, "z": 0.07,
}


def _ensure_first_guess_valid() -> str:
    global FIRST_GUESS
    if FIRST_GUESS in WORD_LIST:
        return FIRST_GUESS
    if WORD_LIST:
        logger.warning(
            "Configured FIRST_GUESS=%r not in word list, choosing fallback",
            FIRST_GUESS,
        )
        return WORD_LIST[0]
    return FIRST_GUESS


# --------------------------------------------------------------------------- #
# Data structures
# --------------------------------------------------------------------------- #

@dataclass
class GuessFeedback:
    word: str
    colors: list[str]  # list of 5 strings: "green" | "yellow" | "red"


@dataclass
class GameState:
    chat_id: int
    attempts: int = 0
    max_attempts: int = MAX_ATTEMPTS
    guesses: list[str] = field(default_factory=list)

    # position (0-4) -> confirmed letter
    known_positions: dict[int, str] = field(default_factory=dict)
    # letter -> set of positions where it is confirmed NOT to be
    forbidden_positions: dict[str, set] = field(default_factory=dict)
    # letter -> minimum number of occurrences known to exist
    minimum_counts: dict[str, int] = field(default_factory=dict)
    # letter -> maximum number of occurrences allowed (None = unbounded)
    maximum_counts: dict[str, int] = field(default_factory=dict)

    candidates: list[str] = field(default_factory=list)
    used_guesses: set = field(default_factory=set)

    solved: bool = False
    solved_word: Optional[str] = None
    finished: bool = False

    # Coordination primitives for waiting on the game bot's next reply.
    awaiting_response: bool = False
    response_event: asyncio.Event = field(default_factory=asyncio.Event)
    last_message_text: Optional[str] = None


# --------------------------------------------------------------------------- #
# Constraint engine
# --------------------------------------------------------------------------- #

def parse_feedback_line(word: str, color_emojis: list[str]) -> GuessFeedback:
    colors = [_EMOJI_TO_COLOR.get(e, COLOR_RED) for e in color_emojis]
    return GuessFeedback(word=word.lower(), colors=colors)


def apply_feedback(state: GameState, feedback: GuessFeedback) -> None:
    """Update known_positions / forbidden_positions / minimum_counts /
    maximum_counts from a single guess's feedback, correctly handling
    duplicate letters."""

    word = feedback.word
    colors = feedback.colors

    # Count how many of each letter are green or yellow ("in the answer" from
    # this guess) vs red, per letter, to correctly bound min/max counts even
    # with duplicate letters in a single guess.
    letter_counts_in_guess: dict[str, int] = {}
    green_or_yellow_counts: dict[str, int] = {}
    red_present = set()

    for i, letter in enumerate(word):
        letter_counts_in_guess[letter] = letter_counts_in_guess.get(letter, 0) + 1

    for i, (letter, color) in enumerate(zip(word, colors)):
        if color == COLOR_GREEN:
            state.known_positions[i] = letter
            green_or_yellow_counts[letter] = green_or_yellow_counts.get(letter, 0) + 1
        elif color == COLOR_YELLOW:
            state.forbidden_positions.setdefault(letter, set()).add(i)
            green_or_yellow_counts[letter] = green_or_yellow_counts.get(letter, 0) + 1
        elif color == COLOR_RED:
            state.forbidden_positions.setdefault(letter, set()).add(i)
            red_present.add(letter)

    for letter, total_in_guess in letter_counts_in_guess.items():
        confirmed = green_or_yellow_counts.get(letter, 0)

        # Minimum occurrences: at least as many as green+yellow markers.
        if confirmed > 0:
            prev_min = state.minimum_counts.get(letter, 0)
            state.minimum_counts[letter] = max(prev_min, confirmed)

        # If any instance of this letter came back red in this guess, the
        # answer contains exactly `confirmed` occurrences of that letter
        # (no more): a red marker on a duplicate letter means "no additional
        # copies beyond the ones already confirmed green/yellow".
        if letter in red_present:
            prev_max = state.maximum_counts.get(letter)
            new_max = confirmed
            if prev_max is None:
                state.maximum_counts[letter] = new_max
            else:
                state.maximum_counts[letter] = min(prev_max, new_max)


def matches_constraints(word: str, state: GameState) -> bool:
    if word in state.used_guesses:
        return False

    # Known (green) positions.
    for pos, letter in state.known_positions.items():
        if word[pos] != letter:
            return False

    # Forbidden positions (yellow/red at a specific spot).
    for letter, positions in state.forbidden_positions.items():
        for pos in positions:
            if pos < len(word) and word[pos] == letter:
                return False

    # Count letters in candidate word.
    word_counts: dict[str, int] = {}
    for letter in word:
        word_counts[letter] = word_counts.get(letter, 0) + 1

    # Minimum counts.
    for letter, min_count in state.minimum_counts.items():
        if word_counts.get(letter, 0) < min_count:
            return False

    # Maximum counts.
    for letter, max_count in state.maximum_counts.items():
        if word_counts.get(letter, 0) > max_count:
            return False

    return True


def filter_candidates(state: GameState) -> list[str]:
    pool = state.candidates if state.candidates else WORD_LIST
    return [w for w in pool if matches_constraints(w, state)]


def rebuild_state_from_rows(state: GameState, rows: list[GuessFeedback]) -> None:
    """Reset and fully rebuild constraints from every row currently visible
    in the game's feedback message. This board is shared: other players'
    guesses appear in the same message, so re-deriving constraints from the
    complete visible history (not just the newest row) keeps the solver
    correct regardless of who made each guess."""
    state.known_positions = {}
    state.forbidden_positions = {}
    state.minimum_counts = {}
    state.maximum_counts = {}

    for row in rows:
        apply_feedback(state, row)
        state.used_guesses.add(row.word)

    state.attempts = len(rows)
    state.candidates = []  # force a fresh filter over the full word list


def score_word(word: str, candidates: list[str]) -> float:
    """Higher score = more useful guess. Rewards unique, high-frequency
    letters and, once few candidates remain, position-matching potential."""
    unique_letters = set(word)
    freq_score = sum(_LETTER_FREQ.get(letter, 0.0) for letter in unique_letters)
    uniqueness_bonus = len(unique_letters) * 1.5

    # Positional information gain: how often each letter appears at that
    # exact position across the remaining candidate pool.
    positional_score = 0.0
    pool = candidates or WORD_LIST
    pool_size = max(len(pool), 1)
    for i, letter in enumerate(word):
        count_at_pos = sum(1 for c in pool if len(c) > i and c[i] == letter)
        positional_score += count_at_pos / pool_size

    return freq_score + uniqueness_bonus + positional_score * 10.0


def choose_next_guess(state: GameState) -> Optional[str]:
    candidates = filter_candidates(state)
    state.candidates = candidates

    if not candidates:
        return None

    if len(candidates) == 1:
        return candidates[0]

    remaining_pool = [w for w in candidates if w not in state.used_guesses]
    if not remaining_pool:
        return None

    best_word = max(remaining_pool, key=lambda w: score_word(w, candidates))
    return best_word


# --------------------------------------------------------------------------- #
# Message parsing
# --------------------------------------------------------------------------- #

def extract_feedback_rows(raw_text: str) -> list[GuessFeedback]:
    """Parse a game-state message into an ordered list of GuessFeedback,
    tolerant of bold/markdown/HTML formatting, spacing, and word/emoji
    ordering."""
    if not raw_text:
        return []

    text = _strip_html_markdown(raw_text)
    text = _strip_variation_selectors(text)
    text = _normalize_stylized_letters(text)

    rows: list[GuessFeedback] = []
    unmatched_lines: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = _LINE_RE.search(line)
        if not match:
            unmatched_lines.append(line)
            continue

        colors_str = match.group("colors") or match.group("colors2")
        word = match.group("word1") or match.group("word2")
        if not colors_str or not word:
            unmatched_lines.append(line)
            continue

        color_emojis = [c for c in colors_str if c in _EMOJI_TO_COLOR]
        if len(color_emojis) != 5 or len(word) != 5:
            unmatched_lines.append(line)
            continue

        rows.append(parse_feedback_line(word, color_emojis))

    if not rows and unmatched_lines:
        logger.debug(
            "AutoWord found no parseable rows. Raw text=%r | unmatched lines=%r",
            raw_text,
            unmatched_lines,
        )

    return rows


def detect_success(raw_text: str) -> Optional[str]:
    if not raw_text:
        return None
    if not _SUCCESS_RE.search(raw_text):
        return None
    match = _CORRECT_WORD_RE.search(raw_text)
    if match:
        return match.group(1).lower()
    return None


def detect_game_over(raw_text: str) -> bool:
    if not raw_text:
        return False
    return bool(_GAMEOVER_RE.search(raw_text))


def detect_already_active(raw_text: str) -> bool:
    if not raw_text:
        return False
    return bool(_ALREADY_ACTIVE_RE.search(raw_text))


def detect_word_rejected(raw_text: str) -> bool:
    if not raw_text:
        return False
    return bool(_WORD_TAKEN_RE.search(raw_text))


def detect_game_started(raw_text: str) -> bool:
    if not raw_text:
        return False
    return bool(_GAME_STARTED_RE.search(raw_text))


# --------------------------------------------------------------------------- #
# Session management
# --------------------------------------------------------------------------- #

sessions: dict[int, GameState] = {}
tasks: dict[int, asyncio.Task] = {}

# Chats where auto-mode has been turned on via .autoword. Once a chat is
# enabled, AutoWord keeps solving every new game that starts in it — by
# anyone, not just the account owner — until .stopautoword is used. This
# persists in memory for the life of the process (cleared on restart).
enabled_chats: set[int] = set()


async def _human_delay() -> None:
    await asyncio.sleep(random.uniform(GUESS_DELAY_MIN, GUESS_DELAY_MAX))


async def _send_status(client, chat_id: int, text: str, respond_event=None) -> None:
    """Send an AutoWord status/utility message and auto-delete it shortly
    after, keeping the chat free of bot "meta" clutter. Gameplay messages
    (/new5, guesses) are never sent through this helper."""
    try:
        if respond_event is not None:
            msg = await respond_event.respond(text)
        else:
            msg = await client.send_message(chat_id, text)
    except Exception:
        logger.exception("AutoWord failed to send status message | chat_id=%s", chat_id)
        return

    async def _delete_later():
        await asyncio.sleep(STATUS_MESSAGE_LIFETIME)
        try:
            await client.delete_messages(chat_id, msg)
        except Exception:
            logger.debug("AutoWord could not delete status message | chat_id=%s", chat_id)

    asyncio.create_task(_delete_later())


def _cleanup_session(chat_id: int) -> None:
    sessions.pop(chat_id, None)
    task = tasks.pop(chat_id, None)
    if task is not None and not task.done():
        task.cancel()


async def is_authorized(event) -> bool:
    """Authorization hook. Replace this body to plug into an existing host
    permission system if one is available."""
    try:
        if event.out:
            # Message sent by the logged-in account itself (self-userbot use).
            return True
    except AttributeError:
        pass

    if ALLOW_CHAT_OWNER_ONLY:
        return False

    if AUTHORIZED_USER_IDS:
        sender_id = event.sender_id
        return sender_id in AUTHORIZED_USER_IDS

    # No restrictions configured: default to allowing only the account
    # owner's own outgoing commands (safe default for a userbot).
    return bool(getattr(event, "out", False))


def _is_from_game_bot(event) -> bool:
    if GAME_BOT_ID is None and GAME_BOT_USERNAME is None:
        return True
    sender_id = event.sender_id
    if GAME_BOT_ID is not None and sender_id == GAME_BOT_ID:
        return True
    if GAME_BOT_USERNAME is not None:
        sender = event.sender
        username = getattr(sender, "username", None)
        if username and username.lower() == GAME_BOT_USERNAME.lower():
            return True
    return False


# --------------------------------------------------------------------------- #
# Core solve loop
# --------------------------------------------------------------------------- #

async def _wait_for_next_response(state: GameState, timeout: float) -> Optional[str]:
    state.response_event.clear()
    state.awaiting_response = True
    try:
        await asyncio.wait_for(state.response_event.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        return None
    finally:
        state.awaiting_response = False
    return state.last_message_text


async def solve_game(client, chat_id: int, skip_start: bool = False) -> None:
    """Solve the 5-letter game in chat_id.

    If skip_start is False (normal .autoword trigger), this sends /new5
    itself and reacts to the reply (including joining an already-running
    shared board without ending it).

    If skip_start is True, a "Game started!" message was already observed
    externally (started by someone else while auto-mode was on for this
    chat), so no /new5 is sent here — solving begins directly with the
    first guess."""
    state = sessions.get(chat_id)
    if state is None:
        return

    try:
        logger.info("AutoWord started | chat_id=%s | skip_start=%s", chat_id, skip_start)

        if not skip_start:
            await client.send_message(chat_id, "/new5")

            response_text = await _wait_for_next_response(state, RESPONSE_TIMEOUT)
            if response_text is None:
                logger.warning("AutoWord timed out waiting for /new5 response | chat_id=%s", chat_id)
                await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            if detect_already_active(response_text):
                # This is a shared/global board: a game may already be running
                # with guesses from other players in the chat. Do NOT end it
                # (ending affects everyone, and not every user has admin rights
                # to do so anyway) — just join in by guessing directly. The next
                # feedback message will contain the full board history so far,
                # which gets fully re-parsed below.
                logger.info(
                    "Game already in progress, joining existing board | chat_id=%s", chat_id
                )

        guess = _ensure_first_guess_valid()

        while state.attempts < state.max_attempts:
            if guess is None:
                logger.warning("AutoWord found zero candidates | chat_id=%s", chat_id)
                await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            await _human_delay()

            try:
                await client.send_message(chat_id, guess)
            except FloodWaitError as exc:
                logger.warning(
                    "FloodWaitError, sleeping %s seconds | chat_id=%s", exc.seconds, chat_id
                )
                await asyncio.sleep(exc.seconds + 1)
                await client.send_message(chat_id, guess)

            state.used_guesses.add(guess)
            logger.info(
                "Sent guess=%s | attempt=%d | chat_id=%s", guess.upper(), state.attempts + 1, chat_id
            )

            response_text = await _wait_for_next_response(state, RESPONSE_TIMEOUT)
            if response_text is None:
                logger.warning(
                    "AutoWord timed out waiting for feedback | chat_id=%s", chat_id
                )
                await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            if detect_word_rejected(response_text):
                # The word was already claimed by someone else in this shared
                # game; no real feedback was given, so this does not consume
                # a genuine attempt. Just pick a different word and retry.
                logger.info(
                    "Guess %s already taken by another player, retrying | chat_id=%s",
                    guess.upper(),
                    chat_id,
                )
                next_guess = choose_next_guess(state)
                if next_guess is None:
                    logger.warning(
                        "AutoWord ran out of valid candidates after rejection | chat_id=%s",
                        chat_id,
                    )
                    await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                    return
                guess = next_guess
                continue

            solved_word = detect_success(response_text)
            if solved_word:
                state.solved = True
                state.solved_word = solved_word
                state.finished = True
                logger.info("Game solved | word=%s | chat_id=%s", solved_word.upper(), chat_id)
                return

            if detect_game_over(response_text):
                state.finished = True
                logger.info("Game over | chat_id=%s", chat_id)
                return

            rows = extract_feedback_rows(response_text)
            if not rows:
                logger.warning(
                    "AutoWord could not parse feedback message | chat_id=%s | raw=%r",
                    chat_id,
                    response_text,
                )
                await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            rebuild_state_from_rows(state, rows)
            state.guesses = [row.word for row in rows]
            logger.info(
                "Feedback parsed | board rows=%d | chat_id=%s", len(rows), chat_id
            )

            next_guess = choose_next_guess(state)
            logger.info(
                "Candidates remaining=%d | chat_id=%s", len(state.candidates), chat_id
            )

            if next_guess is None:
                logger.warning("AutoWord ran out of valid candidates | chat_id=%s", chat_id)
                await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            guess = next_guess

        logger.info("AutoWord reached max attempts | chat_id=%s", chat_id)

    except asyncio.CancelledError:
        logger.info("AutoWord task cancelled | chat_id=%s", chat_id)
        raise
    except Exception:
        logger.exception("AutoWord encountered an unexpected error | chat_id=%s", chat_id)
        try:
            await _send_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
        except Exception:
            pass
    finally:
        state.finished = True


# --------------------------------------------------------------------------- #
# Registration
# --------------------------------------------------------------------------- #

def register(client) -> None:
    """Attach AutoWord command and message handlers to an existing,
    authenticated Telethon client. Does not create a new client or session."""

    @client.on(events.NewMessage(pattern=r"^\.autoword$"))
    async def _autoword_handler(event):
        if not await is_authorized(event):
            return

        chat_id = event.chat_id
        enabled_chats.add(chat_id)

        existing = sessions.get(chat_id)
        if existing is not None and not existing.finished:
            await _send_status(client, chat_id, "ℹ️ AutoWord is already running in this chat.", respond_event=event)
            return

        if chat_id in tasks and not tasks[chat_id].done():
            await _send_status(client, chat_id, "ℹ️ AutoWord is already running in this chat.", respond_event=event)
            return

        state = GameState(chat_id=chat_id, max_attempts=MAX_ATTEMPTS)
        sessions[chat_id] = state

        await _send_status(
            client, chat_id,
            "🤖 AutoWord started. It'll keep auto-solving every new game in this chat until .stopautoword.",
            respond_event=event,
        )

        task = asyncio.create_task(solve_game(client, chat_id))
        tasks[chat_id] = task

    @client.on(events.NewMessage(pattern=r"^\.stopautoword$"))
    async def _stopautoword_handler(event):
        if not await is_authorized(event):
            return

        chat_id = event.chat_id
        enabled_chats.discard(chat_id)

        task = tasks.get(chat_id)
        state = sessions.get(chat_id)

        if task is None and state is None:
            await _send_status(client, chat_id, "ℹ️ AutoWord is not running.", respond_event=event)
            return

        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        _cleanup_session(chat_id)
        await _send_status(client, chat_id, "🛑 AutoWord stopped.", respond_event=event)
        logger.info("AutoWord stopped | chat_id=%s", chat_id)

    @client.on(events.NewMessage())
    async def _feedback_listener(event):
        chat_id = event.chat_id
        if event.out:
            # Ignore our own outgoing guess/command messages.
            return
        if not _is_from_game_bot(event):
            return

        state = sessions.get(chat_id)
        task = tasks.get(chat_id)
        task_running = task is not None and not task.done()

        # Route this message to an already-active solving task waiting on it.
        if state is not None and not state.finished and state.awaiting_response and task_running:
            state.last_message_text = event.raw_text or ""
            state.response_event.set()
            return

        # No active task is waiting on this message. If auto-mode is on for
        # this chat and this looks like a fresh game just starting (started
        # by anyone, not necessarily via .autoword), automatically join it.
        if chat_id in enabled_chats and not task_running:
            text = event.raw_text or ""
            if detect_game_started(text):
                logger.info(
                    "Auto-mode: detected new game start, auto-joining | chat_id=%s", chat_id
                )
                new_state = GameState(chat_id=chat_id, max_attempts=MAX_ATTEMPTS)
                sessions[chat_id] = new_state
                new_task = asyncio.create_task(solve_game(client, chat_id, skip_start=True))
                tasks[chat_id] = new_task

    logger.info("AutoWord module registered")
