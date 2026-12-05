"""
autoword.py
Automatic Telegram Wordle-style game solver plugin for an existing
authenticated Telethon userhost/userbot. Supports 4-letter, 5-letter, and
6-letter game modes.

Usage from the host application:

    from autoword import register
    register(client)

This module does NOT create a TelegramClient, does NOT call client.start(),
and does NOT perform any authentication. It attaches event handlers to the
client instance that is passed in.

Commands (sent as outgoing messages by the account owner / authorized users):

    .autoword           -> start auto-solving 5-letter games in this chat
    .autoword4          -> start auto-solving 4-letter games in this chat
    .autoword5          -> start auto-solving 5-letter games in this chat
    .autoword6          -> start auto-solving 6-letter games in this chat

    .autoword <gc_id>          -> start 5-letter auto-mode in another chat
    .autoword4/5/6 <gc_id>     -> start that word length in another chat
    (these work from anywhere — e.g. typed in Saved Messages — as long as
    the account is a member of the target chat)

    Once run for a chat, auto-mode for that word length stays ON: every new
    game of that length that starts in the chat (started by anyone) is
    solved automatically, with no need to run the command again.

    .stopautoword               -> stop ALL auto-modes running in this chat
    .stopautoword4/5/6          -> stop only that word length in this chat
    .stopautoword <gc_id>       -> stop ALL auto-modes in another chat by id
    .stopautoword4/5/6 <gc_id>  -> stop only that word length in another chat
    .stopautoword all           -> stop AutoWord in EVERY chat it's enabled in
    .stopautoword all4/5/6      -> stop only that word length, everywhere

    The .stopautoword variants above all work from ANY chat — including
    Telegram's own Saved Messages — so games running elsewhere can be
    stopped remotely without opening those groups. Every "started"/"enabled"
    notice sent to Saved Messages includes a ready-to-copy stop command in
    backticks (Telegram renders these as tap-to-copy code), so stopping a
    specific chat later never requires typing its id by hand.

    .wordhelp -> sends this feature guide to Saved Messages

Every command message above is deleted immediately after being read, and
AutoWord never posts its own status/warning text into the group — status
notices (start/stop/error) go to Saved Messages instead, tagged with the
group's name and id, so the chat stays clean and nothing reveals that
automation is in use.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

from telethon import events
from telethon.errors import FloodWaitError

logger = logging.getLogger("autoword")

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

_MODULE_DIR = Path(__file__).resolve().parent

WORDLIST_PATHS: dict[int, Path] = {
    4: _MODULE_DIR / "words4.txt",
    5: _MODULE_DIR / "words5.txt",
    6: _MODULE_DIR / "words6.txt",
}

SUPPORTED_LENGTHS = (4, 5, 6)

NEW_GAME_COMMAND: dict[int, str] = {4: "/new4", 5: "/new5", 6: "/new6"}

FIRST_GUESS_BY_LENGTH: dict[int, str] = {4: "read", 5: "arise", 6: "orient"}

# If you know the game bot's numeric id and/or username, set them here to
# restrict which sender's messages are treated as game feedback. If left as
# None, feedback is associated purely by chat_id + "next expected reply".
GAME_BOT_ID: Optional[int] = None
GAME_BOT_USERNAME: Optional[str] = "WordSeekBot"

# Randomized delay range between actions (instead of a fixed delay) to keep
# a more human, less bursty send pattern and stay comfortably under
# Telegram's own flood/anti-spam thresholds.
GUESS_DELAY_MIN = 2.5
GUESS_DELAY_MAX = 5.5
RESPONSE_TIMEOUT = 20      # seconds to wait for the game bot's reply
MAX_ATTEMPTS = 30

# Status notices (start/stop/warnings) are sent here instead of into the
# group, so the group chat never shows AutoWord activity. "me" is Telegram's
# Saved Messages chat for the logged-in account.
STATUS_LOG_CHAT = "me"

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


@lru_cache(maxsize=None)
def _line_regex(word_length: int) -> re.Pattern:
    """Build (and cache) a feedback-line regex for a specific word length.
    Matches either "colors then word" or "word then colors", tolerant of
    spacing between the emoji."""
    n = word_length
    return re.compile(
        r"(?P<colors>(?:[" + _ALL_COLOR_EMOJIS + r"]\s*){" + str(n) + r"})"
        r"[\s|:>-]*"
        r"(?P<word1>[A-Za-z]{" + str(n) + r"})?"
        r"|"
        r"(?P<word2>[A-Za-z]{" + str(n) + r"})"
        r"[\s|:>-]*"
        r"(?P<colors2>(?:[" + _ALL_COLOR_EMOJIS + r"]\s*){" + str(n) + r"})"
    )


_SUCCESS_RE = re.compile(r"guessed\s+it\s+correctly", re.IGNORECASE)
_CORRECT_WORD_RE = re.compile(r"Correct\s+Word\s*:\s*([A-Za-z]+)", re.IGNORECASE)
_GAMEOVER_RE = re.compile(
    r"\b(game\s*over|you\s+lost|no\s+more\s+attempts)\b", re.IGNORECASE
)
_ALREADY_ACTIVE_RE = re.compile(r"already\s+a\s+game\s+in\s+progress", re.IGNORECASE)
_WORD_TAKEN_RE = re.compile(
    r"already\s+guessed\s+your\s+word|please\s+try\s+another\s+one", re.IGNORECASE
)
_GAME_STARTED_LENGTH_RE = re.compile(
    r"guess\s+the\s+(\d+)-letter\s+word", re.IGNORECASE
)
_GAME_STARTED_GENERIC_RE = re.compile(r"game\s+started", re.IGNORECASE)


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

def load_word_list(path: Path, word_length: int) -> list[str]:
    if not path.exists():
        logger.error("AutoWord word list not found at %s", path)
        return []

    seen: set[str] = set()
    words: list[str] = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                w = line.strip().lower()
                if len(w) == word_length and w.isalpha() and w not in seen:
                    seen.add(w)
                    words.append(w)
    except OSError as exc:
        logger.error("Failed to read word list %s: %s", path, exc)
        return []

    logger.info("AutoWord loaded %d candidate %d-letter words", len(words), word_length)
    return words


WORD_LISTS: dict[int, list[str]] = {
    n: load_word_list(WORDLIST_PATHS[n], n) for n in SUPPORTED_LENGTHS
}

# Common letter frequency (English), used for guess scoring.
_LETTER_FREQ = {
    "e": 12.7, "t": 9.1, "a": 8.2, "o": 7.5, "i": 7.0, "n": 6.7, "s": 6.3,
    "h": 6.1, "r": 6.0, "d": 4.3, "l": 4.0, "c": 2.8, "u": 2.8, "m": 2.4,
    "w": 2.4, "f": 2.2, "g": 2.0, "y": 2.0, "p": 1.9, "b": 1.5, "v": 1.0,
    "k": 0.8, "j": 0.15, "x": 0.15, "q": 0.10, "z": 0.07,
}


def _best_scoring_word(pool: list[str]) -> Optional[str]:
    if not pool:
        return None
    return max(pool, key=lambda w: score_word(w, pool))


def _ensure_first_guess_valid(word_length: int) -> Optional[str]:
    pool = WORD_LISTS.get(word_length, [])
    configured = FIRST_GUESS_BY_LENGTH.get(word_length)
    if configured and configured in pool:
        return configured
    if pool:
        logger.warning(
            "Configured first guess for length %d not in word list, choosing fallback",
            word_length,
        )
        return _best_scoring_word(pool)
    return None


# --------------------------------------------------------------------------- #
# Data structures
# --------------------------------------------------------------------------- #

@dataclass
class GuessFeedback:
    word: str
    colors: list[str]  # list of strings: "green" | "yellow" | "red"


@dataclass
class GameState:
    chat_id: int
    word_length: int = 5
    max_attempts: int = MAX_ATTEMPTS
    attempts: int = 0
    guesses: list[str] = field(default_factory=list)

    # position (0-based) -> confirmed letter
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
# Constraint engine (length-agnostic — operates on whatever strings it's given)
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

    letter_counts_in_guess: dict[str, int] = {}
    green_or_yellow_counts: dict[str, int] = {}
    red_present = set()

    for letter in word:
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

        if confirmed > 0:
            prev_min = state.minimum_counts.get(letter, 0)
            state.minimum_counts[letter] = max(prev_min, confirmed)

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

    for pos, letter in state.known_positions.items():
        if pos >= len(word) or word[pos] != letter:
            return False

    for letter, positions in state.forbidden_positions.items():
        for pos in positions:
            if pos < len(word) and word[pos] == letter:
                return False

    word_counts: dict[str, int] = {}
    for letter in word:
        word_counts[letter] = word_counts.get(letter, 0) + 1

    for letter, min_count in state.minimum_counts.items():
        if word_counts.get(letter, 0) < min_count:
            return False

    for letter, max_count in state.maximum_counts.items():
        if word_counts.get(letter, 0) > max_count:
            return False

    return True


def filter_candidates(state: GameState) -> list[str]:
    pool = state.candidates if state.candidates else WORD_LISTS.get(state.word_length, [])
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

    positional_score = 0.0
    pool = candidates or [word]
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

    return max(remaining_pool, key=lambda w: score_word(w, candidates))


# --------------------------------------------------------------------------- #
# Message parsing
# --------------------------------------------------------------------------- #

def extract_feedback_rows(raw_text: str, word_length: int) -> list[GuessFeedback]:
    """Parse a game-state message into an ordered list of GuessFeedback for
    a specific word length, tolerant of bold/markdown/HTML formatting,
    spacing, and word/emoji ordering."""
    if not raw_text:
        return []

    text = _strip_html_markdown(raw_text)
    text = _strip_variation_selectors(text)
    text = _normalize_stylized_letters(text)

    pattern = _line_regex(word_length)

    rows: list[GuessFeedback] = []
    unmatched_lines: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        match = pattern.search(line)
        if not match:
            unmatched_lines.append(line)
            continue

        colors_str = match.group("colors") or match.group("colors2")
        word = match.group("word1") or match.group("word2")
        if not colors_str or not word:
            unmatched_lines.append(line)
            continue

        color_emojis = [c for c in colors_str if c in _EMOJI_TO_COLOR]
        if len(color_emojis) != word_length or len(word) != word_length:
            unmatched_lines.append(line)
            continue

        rows.append(parse_feedback_line(word, color_emojis))

    if not rows and unmatched_lines:
        logger.debug(
            "AutoWord found no parseable %d-letter rows. Raw text=%r | unmatched lines=%r",
            word_length,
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


def detect_game_started(raw_text: str) -> Optional[int]:
    """Returns the word length of a newly-started game if this message
    announces one, otherwise None. Returns None (rather than guessing) when
    a "game started" phrase is present but no length could be determined,
    since auto-joining with the wrong word length would be worse than not
    joining at all."""
    if not raw_text:
        return None
    match = _GAME_STARTED_LENGTH_RE.search(raw_text)
    if match:
        try:
            length = int(match.group(1))
        except ValueError:
            return None
        return length if length in SUPPORTED_LENGTHS else None
    if _GAME_STARTED_GENERIC_RE.search(raw_text):
        return None
    return None


# --------------------------------------------------------------------------- #
# Session management
# --------------------------------------------------------------------------- #

class _AutoWordStore:
    """All of AutoWord's mutable state for ONE hosted account/client.

    This module can be imported once but register(client) called separately
    for several different hosted Telethon clients (a multi-user userhost).
    If sessions/tasks/enabled_chats were plain module-level globals, every
    account would share the same dictionaries — one account enabling
    AutoWord in a group would make the module think it's "already running"
    for every OTHER account in that same group too, even though each
    account's automation is completely independent (separate login,
    separate messages, separate game moves).

    Each call to register(client) creates its own _AutoWordStore instance,
    so every hosted account gets fully isolated bookkeeping — no
    cross-account false "already running", and one account's .autoword
    never interferes with another account's session in the same chat.
    """

    def __init__(self) -> None:
        # WordSeek only allows ONE active game per chat at a time, regardless
        # of length. So there is only ever one active session/task per
        # chat_id *for this account* — its word_length varies with whichever
        # game this account is currently playing there.
        self.sessions: dict[int, GameState] = {}
        self.tasks: dict[int, asyncio.Task] = {}

        # chat_id -> set of word lengths auto-mode is turned on for, for
        # this account. Any of these lengths starting in the chat (by
        # anyone) gets auto-solved by this account; if a game of a
        # different enabled length is already running, a newly-enabled
        # length just waits its turn instead of racing the active game.
        self.enabled_chats: dict[int, set] = {}


def _cleanup_session(store: _AutoWordStore, chat_id: int) -> None:
    store.sessions.pop(chat_id, None)
    task = store.tasks.pop(chat_id, None)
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


async def _delete_command(event) -> None:
    """Delete the triggering command message immediately, so it never stays
    visible in the chat."""
    try:
        await event.delete()
    except Exception:
        logger.debug("AutoWord could not delete its own command message")


async def _chat_title(client, chat_id: int) -> str:
    try:
        entity = await client.get_entity(chat_id)
        title = getattr(entity, "title", None) or getattr(entity, "first_name", None)
        return title or str(chat_id)
    except Exception:
        return str(chat_id)


async def _log_status(
    client, chat_id: int, text: str,
    include_stop_hint: bool = False, word_length: Optional[int] = None,
) -> None:
    """Send an AutoWord status notice to Saved Messages, tagged with the
    group's name and id, instead of posting anything into the group. When
    include_stop_hint is True, a ready-to-copy stop command is appended in
    backticks — Telegram renders backticked text as tappable monospace code,
    so it can be copied straight out of Saved Messages and sent back to stop
    that chat remotely, without typing the id by hand."""
    try:
        title = await _chat_title(client, chat_id)
        body = f"{text}\n\nChat: {title}\nID: {chat_id}"
        if include_stop_hint:
            length_tag = str(word_length) if word_length is not None else ""
            body += f"\n\nStop this: `.stopautoword{length_tag} {chat_id}`"
            body += "\nStop everywhere: `.stopautoword all`"
        await client.send_message(STATUS_LOG_CHAT, body, parse_mode="md")
    except Exception:
        logger.exception("AutoWord failed to write status log | chat_id=%s", chat_id)


# --------------------------------------------------------------------------- #
# Core solve loop
# --------------------------------------------------------------------------- #

async def _human_delay() -> None:
    await asyncio.sleep(random.uniform(GUESS_DELAY_MIN, GUESS_DELAY_MAX))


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


async def solve_game(
    client, store: _AutoWordStore, chat_id: int, word_length: int, skip_start: bool = False
) -> None:
    """Solve a game of the given word_length in chat_id.

    If skip_start is False (explicit .autowordN trigger), this sends the
    matching /newN command itself and reacts to the reply (including
    joining an already-running shared board without ending it).

    If skip_start is True, a "Game started!" message for this length was
    already observed externally (started by someone else while auto-mode
    was on), so no /newN is sent — solving begins directly with the first
    guess."""
    state = store.sessions.get(chat_id)
    if state is None:
        return

    new_game_cmd = NEW_GAME_COMMAND.get(word_length, "/new5")

    try:
        logger.info(
            "AutoWord started | chat_id=%s | length=%d | skip_start=%s",
            chat_id, word_length, skip_start,
        )

        if not skip_start:
            await client.send_message(chat_id, new_game_cmd)

            response_text = await _wait_for_next_response(state, RESPONSE_TIMEOUT)
            if response_text is None:
                logger.warning(
                    "AutoWord timed out waiting for %s response | chat_id=%s",
                    new_game_cmd, chat_id,
                )
                await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            if detect_already_active(response_text):
                # Shared/global board: a game may already be running with
                # guesses from other players. Do NOT end it (ending affects
                # everyone, and not every user has admin rights to do so
                # anyway) — just join in by guessing directly.
                logger.info(
                    "Game already in progress, joining existing board | chat_id=%s", chat_id
                )

        guess = _ensure_first_guess_valid(word_length)

        while state.attempts < state.max_attempts:
            if guess is None:
                logger.warning("AutoWord found zero candidates | chat_id=%s", chat_id)
                await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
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
                await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            if detect_word_rejected(response_text):
                # The word was already claimed by someone else in this shared
                # game; no real feedback was given, so this does not consume
                # a genuine attempt. Just pick a different word and retry.
                logger.info(
                    "Guess %s already taken by another player, retrying | chat_id=%s",
                    guess.upper(), chat_id,
                )
                next_guess = choose_next_guess(state)
                if next_guess is None:
                    logger.warning(
                        "AutoWord ran out of valid candidates after rejection | chat_id=%s",
                        chat_id,
                    )
                    await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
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

            rows = extract_feedback_rows(response_text, word_length)
            if not rows:
                logger.warning(
                    "AutoWord could not parse feedback message | chat_id=%s | raw=%r",
                    chat_id, response_text,
                )
                await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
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
                await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
                return

            guess = next_guess

        logger.info("AutoWord reached max attempts | chat_id=%s", chat_id)

    except asyncio.CancelledError:
        logger.info("AutoWord task cancelled | chat_id=%s", chat_id)
        raise
    except Exception:
        logger.exception("AutoWord encountered an unexpected error | chat_id=%s", chat_id)
        try:
            await _log_status(client, chat_id, "⚠️ AutoWord could not determine the next word.")
        except Exception:
            pass
    finally:
        state.finished = True


# --------------------------------------------------------------------------- #
# Registration
# --------------------------------------------------------------------------- #

async def _start_autoword(client, store: _AutoWordStore, chat_id: int, word_length: int) -> None:
    store.enabled_chats.setdefault(chat_id, set()).add(word_length)

    existing_task = store.tasks.get(chat_id)
    if existing_task is not None and not existing_task.done():
        active_state = store.sessions.get(chat_id)
        active_length = active_state.word_length if active_state else "?"
        await _log_status(
            client, chat_id,
            f"ℹ️ AutoWord ({word_length}-letter) enabled. A {active_length}-letter game is "
            f"already running here — it'll auto-join the next {word_length}-letter game.",
            include_stop_hint=True, word_length=word_length,
        )
        return

    state = GameState(chat_id=chat_id, word_length=word_length, max_attempts=MAX_ATTEMPTS)
    store.sessions[chat_id] = state

    await _log_status(
        client, chat_id,
        f"🤖 AutoWord ({word_length}-letter) started. It'll keep auto-solving every "
        f"new {word_length}-letter game in this chat until stopped.",
        include_stop_hint=True, word_length=word_length,
    )

    task = asyncio.create_task(solve_game(client, store, chat_id, word_length))
    store.tasks[chat_id] = task


async def _stop_autoword_internal(
    store: _AutoWordStore, target_chat_id: int, word_length: Optional[int]
) -> bool:
    """Does the actual stopping for one chat, without sending any status
    message. Returns True if it actually stopped/disabled something."""
    was_enabled_lengths = store.enabled_chats.get(target_chat_id, set())
    active_state = store.sessions.get(target_chat_id)
    active_task = store.tasks.get(target_chat_id)
    active_task_running = active_task is not None and not active_task.done()

    if word_length is not None:
        had_effect = word_length in was_enabled_lengths
        was_enabled_lengths.discard(word_length)

        if active_task_running and active_state is not None and active_state.word_length == word_length:
            active_task.cancel()
            try:
                await active_task
            except asyncio.CancelledError:
                pass
            _cleanup_session(store, target_chat_id)
            had_effect = True

        return had_effect

    had_effect = bool(was_enabled_lengths) or active_task_running or active_state is not None
    store.enabled_chats.pop(target_chat_id, None)

    if active_task_running:
        active_task.cancel()
        try:
            await active_task
        except asyncio.CancelledError:
            pass
    _cleanup_session(store, target_chat_id)

    return had_effect


async def _stop_autoword(
    client, store: _AutoWordStore, target_chat_id: int, word_length: Optional[int]
) -> None:
    had_effect = await _stop_autoword_internal(store, target_chat_id, word_length)

    if had_effect:
        label = f"{word_length}-letter " if word_length is not None else ""
        await _log_status(client, target_chat_id, f"🛑 AutoWord {label}stopped.")
    else:
        label = f"{word_length}-letter " if word_length is not None else ""
        await _log_status(client, target_chat_id, f"ℹ️ AutoWord {label}was not running there.")


def _known_chat_ids(store: _AutoWordStore) -> set:
    """Every chat AutoWord currently has any record of — enabled, actively
    running, or both."""
    return set(store.enabled_chats.keys()) | set(store.sessions.keys()) | set(store.tasks.keys())


async def _stop_autoword_everywhere(client, store: _AutoWordStore, word_length: Optional[int]) -> None:
    """Stop AutoWord in every chat it's currently enabled/running in, and
    send ONE consolidated summary to Saved Messages instead of one message
    per chat."""
    chat_ids = _known_chat_ids(store)
    stopped_titles: list[str] = []

    for chat_id in chat_ids:
        had_effect = await _stop_autoword_internal(store, chat_id, word_length)
        if had_effect:
            title = await _chat_title(client, chat_id)
            stopped_titles.append(f"• {title} (`{chat_id}`)")

    label = f"{word_length}-letter " if word_length is not None else ""
    if stopped_titles:
        body = f"🛑 AutoWord {label}stopped in {len(stopped_titles)} chat(s):\n\n" + "\n".join(stopped_titles)
    else:
        body = f"ℹ️ AutoWord {label}wasn't running anywhere."

    try:
        await client.send_message(STATUS_LOG_CHAT, body, parse_mode="md")
    except Exception:
        logger.exception("AutoWord failed to write stop-all status log")


def _build_help_text() -> str:
    lines = [
        "🤖 **AutoWord — quick guide**",
        "",
        "Solves WordSeek's 4/5/6-letter games automatically. Every command "
        "below is deleted the moment it's read, and all status notices land "
        "here in Saved Messages — the group itself never shows anything but "
        "the actual guesses.",
        "",
        "**Start (in the target group):**",
        "`.autoword` — start 5-letter auto-mode here",
        "`.autoword4` / `.autoword5` / `.autoword6` — start that length here",
        "",
        "**Start remotely (from anywhere, e.g. right here in Saved Messages):**",
        "`.autoword <gc_id>` — start 5-letter auto-mode in that chat",
        "`.autoword4/5/6 <gc_id>` — start that length in that chat",
        "",
        "**Stop:**",
        "`.stopautoword` — stop everything running in this chat",
        "`.stopautoword4/5/6` — stop only that length, this chat",
        "`.stopautoword <gc_id>` — stop everything in another chat by id",
        "`.stopautoword4/5/6 <gc_id>` — stop only that length, another chat",
        "`.stopautoword all` — stop AutoWord in every chat it's enabled in",
        "`.stopautoword all4/5/6` — stop only that length, everywhere",
        "",
        "**Behavior:**",
        "• Once a chat is enabled for a length, every new game of that "
        "length that starts there — by anyone — is auto-solved. No need to "
        "run the command again.",
        "• Only one game runs per chat at a time (WordSeek's own limit). If "
        "a different length is already running, a newly-enabled length just "
        "waits its turn.",
        "• Shared boards are handled: guesses from other players in the "
        "same game are read too, so the solver stays accurate.",
        "• A \"started\"/\"enabled\" notice always includes a ready `.stopautoword` "
        "command in backticks — tap to copy, paste it here to stop that chat.",
        "",
        "`.wordhelp` — show this guide again",
    ]
    return "\n".join(lines)


def register(client) -> None:
    """Attach AutoWord command and message handlers to an existing,
    authenticated Telethon client. Does not create a new client or session.

    Safe to call once per hosted account in a multi-user userhost: each call
    gets its own isolated _AutoWordStore, so different accounts enabling
    AutoWord in the same group never see each other's sessions or produce
    false "already running" conflicts."""

    store = _AutoWordStore()

    @client.on(events.NewMessage(pattern=r"^\.autoword(?:\s+(-?\d+))?$"))
    async def _autoword5_default_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        gcid_str = event.pattern_match.group(1)
        target_chat_id = int(gcid_str) if gcid_str else event.chat_id
        await _start_autoword(client, store, target_chat_id, 5)

    @client.on(events.NewMessage(pattern=r"^\.autoword([456])(?:\s+(-?\d+))?$"))
    async def _autoword_length_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        length = int(event.pattern_match.group(1))
        gcid_str = event.pattern_match.group(2)
        target_chat_id = int(gcid_str) if gcid_str else event.chat_id
        await _start_autoword(client, store, target_chat_id, length)

    @client.on(events.NewMessage(pattern=r"^\.stopautoword\s+all([456])?$"))
    async def _stopautoword_all_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)

        length_str = event.pattern_match.group(1)
        word_length = int(length_str) if length_str else None

        await _stop_autoword_everywhere(client, store, word_length)

    @client.on(events.NewMessage(pattern=r"^\.stopautoword([456])?(?:\s+(-?\d+))?$"))
    async def _stopautoword_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)

        length_str = event.pattern_match.group(1)
        gcid_str = event.pattern_match.group(2)

        word_length = int(length_str) if length_str else None
        target_chat_id = int(gcid_str) if gcid_str else event.chat_id

        await _stop_autoword(client, store, target_chat_id, word_length)

    @client.on(events.NewMessage(pattern=r"^\.wordhelp$"))
    async def _wordhelp_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        try:
            await client.send_message(STATUS_LOG_CHAT, _build_help_text(), parse_mode="md")
        except Exception:
            logger.exception("AutoWord failed to send help text")

    @client.on(events.NewMessage())
    async def _feedback_listener(event):
        chat_id = event.chat_id
        if event.out:
            # Ignore our own outgoing guess/command messages.
            return
        if not _is_from_game_bot(event):
            return

        text = event.raw_text or ""

        state = store.sessions.get(chat_id)
        task = store.tasks.get(chat_id)
        task_running = task is not None and not task.done()

        # Route this message to the currently active task in this chat, if
        # it's waiting on a reply. Only one game (of one length) can be
        # active per chat at a time for this account, so there's no
        # ambiguity here.
        if state is not None and not state.finished and state.awaiting_response and task_running:
            state.last_message_text = text
            state.response_event.set()
            return

        # No active task is waiting on this message. If auto-mode is on for
        # this chat (for THIS account) and this looks like a fresh game just
        # starting (started by anyone, not necessarily via a command),
        # automatically join it.
        if task_running:
            return  # a game is already running here (of another length)

        enabled_lengths = store.enabled_chats.get(chat_id)
        if not enabled_lengths:
            return

        started_length = detect_game_started(text)
        if started_length is None or started_length not in enabled_lengths:
            return

        logger.info(
            "Auto-mode: detected new %d-letter game start, auto-joining | chat_id=%s",
            started_length, chat_id,
        )
        new_state = GameState(chat_id=chat_id, word_length=started_length, max_attempts=MAX_ATTEMPTS)
        store.sessions[chat_id] = new_state
        new_task = asyncio.create_task(
            solve_game(client, store, chat_id, started_length, skip_start=True)
        )
        store.tasks[chat_id] = new_task

    logger.info("AutoWord module registered")
