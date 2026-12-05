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

from utils import errors
import asyncio
import logging
import random
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Optional

from telethon import events, utils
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

# Several strong, roughly-equally-good opening words per length. Picking
# randomly among these (instead of always the same single word) matters
# once more than one hosted account can be auto-solving the SAME shared
# board at once — if every account's first guess were deterministic, they'd
# all send the identical word and collide on turn one, every single game.
FIRST_GUESS_POOL_BY_LENGTH: dict[int, list[str]] = {
    4: ["read", "lion", "salt", "bike", "frog", "moth", "clan", "dust"],
    5: ["arise", "slate", "crane", "irate", "stone", "plumb", "trace"],
    6: ["orient", "auntie", "stoner", "turned", "salute", "pastel", "flight", "stripe"],
}

# When several candidates score within this fraction of the top score,
# treat them as "practically tied" and pick among them at random rather
# than always the same one. Keeps guess quality high while still varying
# which exact word different concurrently-running accounts tend to pick,
# reducing (though not guaranteeing away — WordSeek's own "already
# guessed" rejection covers the rest) repeated identical guesses when
# multiple accounts solve the same shared board at once.
TIE_BREAK_MARGIN = 0.05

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

# What users see when something goes wrong (technical details go to the log
# and to the bot owner only — never to users).
_GENERIC_STOP = "⚠️ AutoWord couldn't continue this game. It will try again on the next one."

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
_INVALID_WORD_RE = re.compile(
    r"([A-Za-z]+)\s+is\s+not\s+a\s+valid\s+\d+\s*-\s*letter\s+word", re.IGNORECASE
)
_GAME_STARTED_LENGTH_RE = re.compile(
    r"guess\s+the\s+(\d+)-letter\s+word", re.IGNORECASE
)
_GAME_STARTED_GENERIC_RE = re.compile(r"game\s+started", re.IGNORECASE)
# New WordSeek board header: "5-letter mode" + "0/30 guesses" (fresh board).
_NEW_BOARD_MODE_RE = re.compile(r"(\d+)\s*-\s*letter\s+mode", re.IGNORECASE)
_NEW_BOARD_EMPTY_RE = re.compile(r"\b0\s*/\s*\d+\s*guesses", re.IGNORECASE)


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

    candidate_pool = [w for w in FIRST_GUESS_POOL_BY_LENGTH.get(word_length, []) if w in pool]
    if candidate_pool:
        return random.choice(candidate_pool)

    configured = FIRST_GUESS_BY_LENGTH.get(word_length)
    if configured and configured in pool:
        return configured

    if pool:
        logger.warning(
            "No valid configured first guess for length %d, choosing fallback",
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
    # Every game-bot message that arrives while we're waiting is queued here
    # as (text, reply_markup). A queue (instead of a single Event + "last
    # message" slot) means a reply that lands a few ms after send_message()
    # can never be dropped or overwritten.
    inbox: asyncio.Queue = field(default_factory=asyncio.Queue)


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

    scored = [(w, score_word(w, candidates)) for w in remaining_pool]
    scored.sort(key=lambda pair: pair[1], reverse=True)
    top_score = scored[0][1]

    # Words scoring within TIE_BREAK_MARGIN of the best are near-equally
    # good guesses. Picking randomly among them (instead of always the
    # single highest-scoring one) keeps solving quality essentially the
    # same, while meaning two accounts independently solving the same
    # shared board won't reliably send the identical word turn after turn.
    if top_score > 0:
        near_top = [w for w, s in scored if s >= top_score * (1 - TIE_BREAK_MARGIN)]
    else:
        near_top = [scored[0][0]]

    return random.choice(near_top)


# --------------------------------------------------------------------------- #
# Message parsing
# --------------------------------------------------------------------------- #


_STYLE_WARNED = False


def _button_color(raw_button, message_button=None) -> str:
    """Map a WordSeek tile button to green / red / yellow.

    Telethon (recent layers) exposes `button.style` as a KeyboardButtonStyle
    object with boolean flags bg_success / bg_danger / bg_primary. Do NOT use
    str(style): its text always contains every flag name, so
    "success" in str(style) is True for every tile.

        bg_success -> green  (right letter, right place)
        bg_danger  -> red    (letter not in the word)
        anything else (blue/primary or no style) -> yellow (wrong place)
    """
    global _STYLE_WARNED

    has_attr = hasattr(raw_button, "style") or (
        message_button is not None and hasattr(message_button, "style")
    )
    if not has_attr and not _STYLE_WARNED:
        _STYLE_WARNED = True
        logger.error(
            "AutoWord: this Telethon version does not expose button.style, so "
            "tile colors cannot be read. Run: pip install -U telethon"
        )

    style = getattr(raw_button, "style", None)
    if style is None and message_button is not None:
        style = getattr(message_button, "style", None)
    if style is None:
        return COLOR_YELLOW

    if isinstance(style, str):  # string-style fallback for other libraries
        low = style.lower()
        if "success" in low or "green" in low:
            return COLOR_GREEN
        if "danger" in low or "red" in low:
            return COLOR_RED
        return COLOR_YELLOW

    if getattr(style, "bg_success", None):
        return COLOR_GREEN
    if getattr(style, "bg_danger", None):
        return COLOR_RED
    return COLOR_YELLOW


def _rich_to_str(t) -> str:
    """Flatten Telethon RichText (TextPlain / TextConcat / TextBold / ...) or
    a plain str to a str."""
    if t is None:
        return ""
    if isinstance(t, str):
        return t
    if isinstance(t, (list, tuple)):
        return "".join(_rich_to_str(x) for x in t)
    for attr in ("text", "texts"):
        v = getattr(t, attr, None)
        if v is not None:
            return _rich_to_str(v)
    return ""


def _walk(obj, depth: int = 0):
    """Yield obj and every TL object / list item nested inside it."""
    if obj is None or depth > 12 or isinstance(obj, (str, bytes, int, float, bool)):
        return
    yield obj
    if isinstance(obj, (list, tuple)):
        for item in obj:
            yield from _walk(item, depth + 1)
        return
    attrs = getattr(obj, "__dict__", None)
    if attrs:
        for key, value in attrs.items():
            if not key.startswith("_"):
                yield from _walk(value, depth + 1)


def _is_button_like(node) -> bool:
    """True for TextButton / PageButton / KeyboardButton style objects."""
    return hasattr(node, "style") and hasattr(node, "text") and hasattr(node, "type")


def _iter_button_rows(source):
    """Yield one list of buttons per button row found in `source`.

    `source` can be a Telethon Message, a ReplyInlineMarkup or a RichMessage.
    WordSeek's current board is a RICH MESSAGE: the tiles live in
    message.rich_message.blocks as PageBlockButtonRow(PageButton...), NOT in
    message.reply_markup. Old-style inline keyboards are read too."""
    if source is None:
        return
    if hasattr(source, "rich_message") or hasattr(source, "reply_markup"):
        roots = [getattr(source, "rich_message", None), getattr(source, "reply_markup", None)]
    else:
        roots = [source]
    for root in roots:
        for node in _walk(root):
            buttons = getattr(node, "buttons", None)
            if isinstance(buttons, (list, tuple)) and buttons:
                yield list(buttons)
                continue
            # WordSeek's board: each guess is a PARAGRAPH whose rich text holds
            # one inline button (TextButton) per letter, separated by invisible
            # characters. One text-bearing block == one row.
            text_part = getattr(node, "text", None)
            if text_part is not None and type(node).__name__.startswith("PageBlock"):
                inline = [n for n in _walk(text_part) if _is_button_like(n)]
                if inline:
                    yield inline


_INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u2060-\u2064\ufeff]")


def _message_text(msg) -> str:
    """Message text; for rich messages (empty .message) rebuild it from the
    text-bearing blocks so detectors still work."""
    text = getattr(msg, "raw_text", None) or ""
    if text:
        return text
    rich = getattr(msg, "rich_message", None)
    if rich is None:
        return ""
    parts: list[str] = []
    for node in _walk(getattr(rich, "blocks", None)):
        if type(node).__name__.startswith("PageBlock"):
            t = getattr(node, "text", None)
            if t is not None and not isinstance(t, (list, tuple)):
                piece = _rich_to_str(t)
                if piece:
                    parts.append(piece)
    return _INVISIBLE_RE.sub("", "\n".join(parts))


def _extract_button_feedback_rows(source, word_length: int) -> list[GuessFeedback]:
    """Read WordSeek's board from colored letter buttons.

      - style bg_success -> green  -> correct letter and position
      - style bg_danger  -> red    -> letter is absent from the answer
      - no style         -> neutral -> letter exists, wrong position (yellow)

    `source` is the whole Message (preferred), a RichMessage or a
    ReplyInlineMarkup."""
    rows: list[GuessFeedback] = []
    for buttons in _iter_button_rows(source):
        if len(buttons) != word_length:
            continue

        letters: list[str] = []
        colors: list[str] = []
        valid_row = True

        for message_button in buttons:
            raw_button = getattr(message_button, "button", message_button)
            label = getattr(message_button, "text", None)
            if label is None:
                label = getattr(raw_button, "text", None)

            # A tile holds exactly one letter; ignore zero-width chars etc.
            label = _normalize_stylized_letters(_rich_to_str(label))
            label = re.sub(r"[^A-Za-z]", "", label)
            if not re.fullmatch(r"[A-Za-z]", label):
                valid_row = False
                break

            letters.append(label.lower())
            colors.append(_button_color(raw_button, message_button))

        if valid_row and len(letters) == word_length:
            rows.append(GuessFeedback(word="".join(letters), colors=colors))

    return rows


def extract_feedback_rows(
    raw_text: str,
    word_length: int,
    reply_markup=None,
) -> list[GuessFeedback]:
    """Parse either the new rich-button WordSeek board or the legacy emoji board."""
    # Prefer button metadata, because the new format may not contain any
    # letter/emoji rows in Message.raw_text at all.
    button_rows = _extract_button_feedback_rows(reply_markup, word_length)
    if button_rows:
        return button_rows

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


def detect_invalid_word(raw_text: str) -> Optional[str]:
    """If the game bot says '<word> is not a valid N-letter word', return that
    word (lowercase), else None. On a shared board this message can be about
    ANOTHER player's typo, so callers must compare it with their own guess."""
    if not raw_text:
        return None
    match = _INVALID_WORD_RE.search(raw_text)
    return match.group(1).lower() if match else None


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
    mode = _NEW_BOARD_MODE_RE.search(raw_text)
    if mode and (_NEW_BOARD_EMPTY_RE.search(raw_text) or _GAME_STARTED_GENERIC_RE.search(raw_text)):
        try:
            length = int(mode.group(1))
        except ValueError:
            return None
        return length if length in SUPPORTED_LENGTHS else None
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


async def _is_bot_owner(client) -> bool:
    """True only when the hosted account IS the bot owner (debug tools are owner-only)."""
    try:
        from config.settings import OWNER_ID
        me = await client.get_me()
        return bool(me) and me.id == OWNER_ID
    except Exception:
        return False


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


async def _is_from_game_bot(event) -> bool:
    if GAME_BOT_ID is None and GAME_BOT_USERNAME is None:
        return True
    sender_id = event.sender_id
    if GAME_BOT_ID is not None and sender_id == GAME_BOT_ID:
        return True
    if GAME_BOT_USERNAME is not None:
        sender = event.sender
        if sender is None:
            try:
                sender = await event.get_sender()
            except Exception:
                sender = None
        username = getattr(sender, "username", None)
        if username and username.lower() == GAME_BOT_USERNAME.lower():
            return True
    return False


async def _resolve_target(client, raw: Optional[str], default_chat_id: int) -> Optional[int]:
    """Turn what the user typed after the command into a Telegram chat id.

    Accepts: nothing (-> the chat the command was sent in), a full id
    (-1001234567890), a short/positive id (1234567890 or -1234567890, as shown
    by some clients/bots) or an @username / t.me name. Returns the id in the
    form Telethon uses for events, or None if the chat can't be found."""
    if not raw:
        return default_chat_id
    raw = raw.strip()

    if not re.fullmatch(r"-?\d+", raw):
        try:
            entity = await client.get_entity(raw.lstrip("@"))
            return utils.get_peer_id(entity)
        except Exception:
            return None

    n = int(raw)
    digits = str(abs(n))
    if n > 0:
        candidates = [int(f"-100{digits}"), -n, n]
    elif digits.startswith("100") and len(digits) > 10:
        candidates = [n]                      # already -100xxxxxxxxxx
    else:
        candidates = [n, int(f"-100{digits}")]

    for cand in candidates:
        try:
            entity = await client.get_entity(cand)
            return utils.get_peer_id(entity)
        except Exception:
            continue

    # Entity cache can be cold right after a restart: look the chat up in the
    # account's dialogs once and match by id.
    wanted = set(candidates)
    try:
        async for dialog in client.iter_dialogs():
            if dialog.id in wanted:
                return dialog.id
    except Exception:
        logger.exception("AutoWord could not scan dialogs while resolving %r", raw)
    return None


async def _tell_saved(client, text: str) -> None:
    try:
        await client.send_message(STATUS_LOG_CHAT, text, parse_mode="md")
    except Exception:
        logger.exception("AutoWord failed to write to Saved Messages")


async def _target_from_command(client, event, raw: Optional[str], action: str) -> Optional[int]:
    """Resolve the command's target chat. Reports problems to Saved Messages
    and returns None when the command should not proceed."""
    target = await _resolve_target(client, raw, event.chat_id)
    if target is None:
        await _tell_saved(
            client,
            f"⚠️ AutoWord: couldn't find chat `{raw}`.\n"
            "Use the group's id (like `-1001234567890`), or its @username, and "
            "make sure this account is a member of that group.",
        )
        return None
    try:
        me = await client.get_me()
        my_id = me.id if me else None
    except Exception:
        my_id = None
    if raw is None and action == "start" and (event.is_private and event.chat_id == my_id):
        await _tell_saved(
            client,
            "ℹ️ From Saved Messages, add the group id: "
            "`.autoword5 -1001234567890` (also `.autoword4`, `.autoword6`, `.autoword`).",
        )
        return None
    return target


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
# Diagnostics
# --------------------------------------------------------------------------- #

def _style_summary(style) -> str:
    if isinstance(style, str):
        return style
    if style is None:
        return "none"
    flags = [f for f in ("bg_success", "bg_danger", "bg_primary", "link") if getattr(style, f, None)]
    return "+".join(flags) or "empty"


def _describe_message(msg) -> str:
    """Compact dump of what Telethon actually received for a game message:
    text, entities, rich-message blocks and button rows with style flags."""
    lines = [f"text={ascii(_message_text(msg))}"]
    ents = getattr(msg, "entities", None) or []
    lines.append(
        "entities=" + (", ".join(f"{type(e).__name__}({e.offset},{e.length})" for e in ents[:25]) or "none")
    )
    rich = getattr(msg, "rich_message", None)
    if rich is None:
        lines.append("rich_message=None")
    else:
        names = [type(b).__name__ for b in (getattr(rich, "blocks", None) or [])[:25]]
        lines.append("rich_message blocks: " + (", ".join(names) or "none"))
    rm = getattr(msg, "reply_markup", None)
    lines.append("reply_markup=" + (type(rm).__name__ if rm is not None else "None"))
    for buttons in list(_iter_button_rows(msg))[:10]:
        cells = []
        for b in buttons[:8]:
            label = ascii(_rich_to_str(getattr(b, "text", None)))
            cells.append(f"{label}:{_style_summary(getattr(b, 'style', 'NOATTR'))}")
        lines.append("  [" + " | ".join(cells) + "]")
    return "\n".join(lines)


async def _report_timeout(client, chat_id: int, last_seen) -> None:
    """Explain a feedback timeout in Saved Messages with enough detail to
    tell WHY (no message arrived vs. board not recognised)."""
    try:
        import telethon
        from telethon.tl import alltlobjects
        ver = f"Telethon {telethon.__version__} (layer {getattr(alltlobjects, 'LAYER', '?')})"
    except Exception:
        ver = "Telethon version unknown"

    if last_seen is None:
        body = (
            "⚠️ AutoWord: guess sent, but NO game reply reached the handler.\n"
            f"{ver}\n"
            "WordSeek's board is a rich message: it needs Telethon >= 1.44.0. "
            "Run `pip install -U telethon`, then restart."
        )
    else:
        body = (
            "⚠️ AutoWord: got a reply, but no board row containing my guess.\n"
            f"{ver}\n\n```\n{_describe_message(last_seen)[:2800]}\n```"
        )
    logger.warning("AutoWord feedback timeout | chat_id=%s | %s", chat_id, body)
    # Diagnostics go to the bot owner only; the user just gets a short, friendly notice.
    await errors.notify_owner(f"🧩 AutoWord diagnostic\nChat: {chat_id}\n\n{body}", key=f"autoword:{chat_id}")
    await _log_status(client, chat_id, _GENERIC_STOP)


# --------------------------------------------------------------------------- #
# Core solve loop
# --------------------------------------------------------------------------- #

async def _human_delay() -> None:
    await asyncio.sleep(random.uniform(GUESS_DELAY_MIN, GUESS_DELAY_MAX))


def _arm(state: GameState) -> None:
    """Call BEFORE sending anything the game bot will answer. Drops stale
    queued messages and starts capturing replies immediately, so a fast reply
    can never arrive 'too early' and get lost."""
    while not state.inbox.empty():
        try:
            state.inbox.get_nowait()
        except asyncio.QueueEmpty:
            break
    state.awaiting_response = True


async def _wait_for_next_response(state: GameState, timeout: float):
    """Returns (text, reply_markup, message) of the next game-bot message, or None on
    timeout. Must be preceded by _arm(state) before the send."""
    try:
        return await asyncio.wait_for(state.inbox.get(), timeout=timeout)
    except asyncio.TimeoutError:
        return None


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
            _arm(state)
            await client.send_message(chat_id, new_game_cmd)

            reply = await _wait_for_next_response(state, RESPONSE_TIMEOUT)
            response_text = reply[0] if reply else None
            if response_text is None:
                logger.warning(
                    "AutoWord timed out waiting for %s response | chat_id=%s",
                    new_game_cmd, chat_id,
                )
                await _log_status(client, chat_id, _GENERIC_STOP)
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
                await _log_status(client, chat_id, _GENERIC_STOP)
                return

            await _human_delay()

            _arm(state)
            try:
                await client.send_message(chat_id, guess)
            except FloodWaitError as exc:
                logger.warning(
                    "FloodWaitError, sleeping %s seconds | chat_id=%s", exc.seconds, chat_id
                )
                await asyncio.sleep(exc.seconds + 1)
                _arm(state)
                await client.send_message(chat_id, guess)

            state.used_guesses.add(guess)
            logger.info(
                "Sent guess=%s | attempt=%d | chat_id=%s", guess.upper(), state.attempts + 1, chat_id
            )

            # On a shared board other players' boards can arrive too. Keep
            # reading until we see a board that contains OUR guess (or a
            # rejection / win / game-over message), or the deadline passes.
            response_text = None
            response_markup = None
            last_seen = None
            deadline = asyncio.get_event_loop().time() + RESPONSE_TIMEOUT
            while True:
                remaining = deadline - asyncio.get_event_loop().time()
                if remaining <= 0:
                    break
                reply = await _wait_for_next_response(state, remaining)
                if reply is None:
                    break
                response_text, response_markup, last_seen = reply
                bad_word = detect_invalid_word(response_text)
                if bad_word is not None:
                    if bad_word == guess:
                        break              # OUR guess was refused
                    response_text = None   # someone else's typo; keep waiting
                    continue
                if (
                    detect_word_rejected(response_text)
                    or detect_success(response_text)
                    or detect_game_over(response_text)
                ):
                    break
                seen_rows = extract_feedback_rows(
                    response_text, word_length, reply_markup=response_markup
                )
                if any(r.word == guess for r in seen_rows):
                    break
                response_text = None  # not our board yet; keep waiting

            if response_text is None:
                await _report_timeout(client, chat_id, last_seen)
                return

            if detect_invalid_word(response_text) == guess:
                # The game's dictionary doesn't accept this word. Drop it from
                # the in-memory list so it's never tried again (this game or
                # later ones), then pick another. No real attempt was used.
                try:
                    WORD_LISTS[word_length].remove(guess)
                except (KeyError, ValueError):
                    pass
                state.used_guesses.add(guess)
                logger.info(
                    "Guess %s not in game dictionary, removed | chat_id=%s",
                    guess.upper(), chat_id,
                )
                next_guess = choose_next_guess(state)
                if next_guess is None:
                    await _log_status(client, chat_id, _GENERIC_STOP)
                    return
                guess = next_guess
                continue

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
                    await _log_status(client, chat_id, _GENERIC_STOP)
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

            rows = extract_feedback_rows(
                response_text,
                word_length,
                reply_markup=response_markup,
            )
            if not rows:
                logger.warning(
                    "AutoWord could not parse feedback message | chat_id=%s | raw=%r",
                    chat_id, response_text,
                )
                await _log_status(client, chat_id, _GENERIC_STOP)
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
                await _log_status(client, chat_id, _GENERIC_STOP)
                return

            guess = next_guess

        logger.info("AutoWord reached max attempts | chat_id=%s", chat_id)

    except asyncio.CancelledError:
        logger.info("AutoWord task cancelled | chat_id=%s", chat_id)
        raise
    except Exception:
        logger.exception("AutoWord encountered an unexpected error | chat_id=%s", chat_id)
        try:
            await _log_status(client, chat_id, _GENERIC_STOP)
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
        "(`<gc_id>` can be the full id like `-1001234567890`, the short id, or an `@username`)",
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

    try:
        import telethon
        from telethon.tl import types as _tl_types
        if not hasattr(_tl_types, "PageBlockButtonRow"):
            logger.error(
                "AutoWord: Telethon %s is too old to read WordSeek's rich-message "
                "board (needs Telethon >= 1.44.0). Run: pip install -U telethon",
                telethon.__version__,
            )
    except Exception:
        pass

    @client.on(events.NewMessage(pattern=r"^\.autoword(?:\s+(\S+))?$"))
    async def _autoword5_default_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        target_chat_id = await _target_from_command(
            client, event, event.pattern_match.group(1), "start")
        if target_chat_id is None:
            return
        await _start_autoword(client, store, target_chat_id, 5)

    @client.on(events.NewMessage(pattern=r"^\.autoword([456])(?:\s+(\S+))?$"))
    async def _autoword_length_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        length = int(event.pattern_match.group(1))
        target_chat_id = await _target_from_command(
            client, event, event.pattern_match.group(2), "start")
        if target_chat_id is None:
            return
        await _start_autoword(client, store, target_chat_id, length)

    @client.on(events.NewMessage(pattern=r"^\.stopautoword\s+all([456])?$"))
    async def _stopautoword_all_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)

        length_str = event.pattern_match.group(1)
        word_length = int(length_str) if length_str else None

        await _stop_autoword_everywhere(client, store, word_length)

    @client.on(events.NewMessage(pattern=r"^\.stopautoword([456])?(?:\s+(?!all[456]?$)(\S+))?$"))
    async def _stopautoword_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)

        length_str = event.pattern_match.group(1)
        word_length = int(length_str) if length_str else None
        target_chat_id = await _target_from_command(
            client, event, event.pattern_match.group(2), "stop")
        if target_chat_id is None:
            return

        await _stop_autoword(client, store, target_chat_id, word_length)

    @client.on(events.NewMessage(pattern=r"^\.worddebug$"))
    async def _worddebug_handler(event):
        """Reply to a WordSeek board with .worddebug (or just send it in the
        group: it picks the newest message that has buttons). Sends a report
        of what Telethon received and what the parser makes of it to Saved
        Messages."""
        if not await is_authorized(event):
            return
        if not await _is_bot_owner(client):
            await _delete_command(event)   # not available to normal users; ignore silently
            return
        target = await event.get_reply_message() if event.is_reply else None
        chat_id = event.chat_id
        await _delete_command(event)

        if target is None:
            try:
                async for m in client.iter_messages(chat_id, limit=30):
                    if not m.out and (
                        getattr(m, "reply_markup", None) is not None
                        or getattr(m, "rich_message", None) is not None
                    ):
                        target = m
                        break
            except Exception:
                logger.exception("worddebug: could not read chat history")

        try:
            import telethon
            from telethon.tl import alltlobjects
            ver = f"Telethon {telethon.__version__} (layer {getattr(alltlobjects, 'LAYER', '?')})"
        except Exception:
            ver = "Telethon version unknown"

        lines = [ver]
        if target is None:
            lines.append("No message with buttons found in the last 30 messages.")
        else:
            lines.append(_describe_message(target))
            text = _message_text(target)
            mode = _NEW_BOARD_MODE_RE.search(text)
            lengths = [int(mode.group(1))] if mode else list(SUPPORTED_LENGTHS)
            for n in lengths:
                rows = extract_feedback_rows(text, n, reply_markup=target)
                if rows:
                    lines.append(f"parsed as {n}-letter board:")
                    for r in rows:
                        lines.append(f"  {r.word.upper()}  {' '.join(c[0].upper() for c in r.colors)}")
                else:
                    lines.append(f"parsed as {n}-letter board: NO ROWS")
        body = "🔧 AutoWord debug\n\n```\n" + "\n".join(lines)[:3300] + "\n```"
        try:
            await client.send_message(STATUS_LOG_CHAT, body, parse_mode="md")
        except Exception:
            logger.exception("worddebug: failed to send report")

    @client.on(events.NewMessage(pattern=r"^\.wordhelp$"))
    async def _wordhelp_handler(event):
        if not await is_authorized(event):
            return
        await _delete_command(event)
        try:
            await client.send_message(STATUS_LOG_CHAT, _build_help_text(), parse_mode="md")
        except Exception:
            logger.exception("AutoWord failed to send help text")

    async def _handle_game_message(event, edited: bool) -> None:
        chat_id = event.chat_id
        if event.out:
            # Ignore our own outgoing guess/command messages.
            return
        if not await _is_from_game_bot(event):
            return

        text = _message_text(event.message)
        markup = event.message   # board tiles live in message.rich_message

        state = store.sessions.get(chat_id)
        task = store.tasks.get(chat_id)
        task_running = task is not None and not task.done()

        # Route to the active task if it is waiting on a reply.
        if state is not None and not state.finished and state.awaiting_response and task_running:
            state.inbox.put_nowait((text, markup, event.message))
            return

        # Edits only matter for an active task; never start games from them.
        if edited:
            return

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

    @client.on(events.NewMessage())
    async def _feedback_listener(event):
        await _handle_game_message(event, edited=False)

    # If WordSeek edits its board message in place instead of sending a new
    # one, the update arrives as MessageEdited.
    @client.on(events.MessageEdited())
    async def _feedback_edit_listener(event):
        await _handle_game_message(event, edited=True)

    logger.info("AutoWord module registered")
