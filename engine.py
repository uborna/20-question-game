"""engine.py - game rules + SQLite persistence for 20 Questions.

The engine owns the *rules*; the agent (agent.py) owns the *AI*. The secret
word is stored server-side and is never included in a game state until the
game is over.

Rules
-----
* The player has 20 turns. A counted question costs one turn; so does a wrong guess.
* Messages the AI marks ``invalid`` (not a yes/no question...) are free.
* Asking the same question twice returns the old answer for free.
* When no turns are left the player gets one final guess; a wrong final guess loses.
* The player can give up at any time to see the word.
"""
from __future__ import annotations

import logging
import re
import secrets
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator, Optional

from agent import AgentError, GameAgent, Intent

logger = logging.getLogger("twentyq.engine")

MAX_QUESTIONS = 20
MAX_TEXT_LENGTH = 200
CATEGORIES = ("any", "animal", "object", "food", "place", "nature")
LANGUAGES = ("fa", "en")

SCHEMA = """
CREATE TABLE IF NOT EXISTS games (
    id              TEXT PRIMARY KEY,
    language        TEXT NOT NULL,
    category        TEXT NOT NULL,
    secret          TEXT NOT NULL,
    secret_category TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'active',
    turns_used      INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    finished_at     TEXT
);
CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id    TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,              -- 'question' | 'guess'
    text       TEXT NOT NULL,
    answer     TEXT NOT NULL,              -- yes | no | invalid | correct | wrong
    note       TEXT NOT NULL DEFAULT '',
    counted    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_game ON turns(game_id, id);
"""


class EngineError(Exception):
    """A rule violation or bad input. Carries an HTTP-friendly code/status."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def normalize(text: str) -> str:
    """Canonical form for comparing words: case, accents, Persian/Arabic letter variants, punctuation."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c))
    text = unicodedata.normalize("NFC", text)
    text = text.translate(str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ۀ": "ه", "ة": "ه"}))
    text = text.replace("\u200c", "").replace("\u0640", "")  # ZWNJ, tatweel
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return re.sub(r"^(the|a|an) ", "", text)


_QUESTION_WORDS = re.compile(
    r"^(آیا|چرا|چه|چی|کدام|کی|کجا|چگونه|is|are|does|do|can|has|have|was|will|would|could|should|what|which|where|how)\b",
    re.IGNORECASE,
)


def heuristic_intent(text: str) -> Intent:
    """Offline fallback when the AI cannot classify: question marks/question words mean a question."""
    if re.search(r"[?؟]", text) or _QUESTION_WORDS.match(text.strip()) or len(text.split()) > 3:
        return Intent("question")
    return Intent("guess", text.strip())


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class GameEngine:
    def __init__(self, db_path: str, agent: GameAgent, max_questions: int = MAX_QUESTIONS) -> None:
        self.db_path = db_path
        self.agent = agent
        self.max_questions = max_questions
        self._init_db()

    # -- database ----------------------------------------------------------
    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._db() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)

    def _load(self, conn: sqlite3.Connection, game_id: str) -> sqlite3.Row:
        row = conn.execute("SELECT * FROM games WHERE id = ?", (game_id,)).fetchone()
        if row is None:
            raise EngineError("game_not_found", "Game not found.", 404)
        return row

    def _load_active(self, conn: sqlite3.Connection, game_id: str) -> sqlite3.Row:
        row = self._load(conn, game_id)
        if row["status"] != "active":
            raise EngineError("game_over", "This game is already finished.", 409)
        return row

    # -- state for the client ----------------------------------------------
    def _state(self, conn: sqlite3.Connection, game: sqlite3.Row) -> dict[str, Any]:
        turns = conn.execute(
            "SELECT kind, text, answer, note, counted FROM turns WHERE game_id = ? ORDER BY id",
            (game["id"],),
        ).fetchall()
        remaining = max(self.max_questions - game["turns_used"], 0)
        state: dict[str, Any] = {
            "id": game["id"],
            "language": game["language"],
            "hint_category": game["secret_category"],
            "status": game["status"],
            "turns_used": game["turns_used"],
            "remaining": remaining,
            "max_questions": self.max_questions,
            "final_guess": game["status"] == "active" and remaining == 0,
            "turns": [
                {"kind": t["kind"], "text": t["text"], "answer": t["answer"],
                 "note": t["note"], "counted": bool(t["counted"])}
                for t in turns
            ],
        }
        if game["status"] != "active":
            state["secret"] = game["secret"]  # only revealed once the game is over
        return state

    @staticmethod
    def _clean_text(text: Any) -> str:
        if not isinstance(text, str) or not text.strip():
            raise EngineError("empty_text", "Write something first.")
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) > MAX_TEXT_LENGTH:
            raise EngineError("text_too_long", f"Keep it under {MAX_TEXT_LENGTH} characters.")
        return text

    # -- public API --------------------------------------------------------
    def start_game(self, language: str = "fa", category: str = "any") -> dict[str, Any]:
        if language not in LANGUAGES:
            raise EngineError("bad_language", "Unsupported language.")
        if category not in CATEGORIES:
            raise EngineError("bad_category", "Unknown category.")

        with self._db() as conn:
            avoid = [r["secret"] for r in conn.execute(
                "SELECT secret FROM games WHERE language = ? ORDER BY created_at DESC LIMIT 25",
                (language,),
            )]
        pick = self.agent.pick_word(category, language, avoid)  # may raise AgentError

        game_id = secrets.token_urlsafe(9)
        with self._db() as conn:
            conn.execute(
                "INSERT INTO games (id, language, category, secret, secret_category, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (game_id, language, category, pick.word, pick.category, _now()),
            )
            state = self._state(conn, self._load(conn, game_id))
        logger.info("game %s started language=%s category=%s", game_id, language, category)
        return state

    def get_state(self, game_id: str) -> dict[str, Any]:
        with self._db() as conn:
            return self._state(conn, self._load(conn, game_id))

    def submit(self, game_id: str, text: Any) -> dict[str, Any]:
        """One input box: the AI decides whether the message is a question or a guess."""
        text = self._clean_text(text)
        with self._db() as conn:
            game = self._load_active(conn, game_id)
            final, language = game["turns_used"] >= self.max_questions, game["language"]
        if final:  # no questions left: whatever the player writes is the final guess
            return {"kind": "guess", **self.guess(game_id, text)}
        try:
            intent = self.agent.classify_message(text, language)
        except (AgentError, AttributeError) as exc:
            logger.warning("game %s intent unavailable (%s); using heuristic", game_id, exc)
            intent = heuristic_intent(text)
        if intent.kind == "guess" and intent.guess:
            return {"kind": "guess", **self.guess(game_id, intent.guess)}
        return {"kind": "question", **self.ask(game_id, text)}

    def ask(self, game_id: str, question: Any) -> dict[str, Any]:
        question = self._clean_text(question)
        with self._db() as conn:
            game = self._load_active(conn, game_id)
            if game["turns_used"] >= self.max_questions:
                raise EngineError("no_questions_left",
                                  "No questions left - make your final guess.", 409)
            rows = conn.execute(
                "SELECT text, answer FROM turns WHERE game_id = ? AND kind = 'question' ORDER BY id",
                (game_id,),
            ).fetchall()
            secret, language = game["secret"], game["language"]

        # Same question again? Answer for free, without bothering the AI.
        key = normalize(question)
        for row in rows:
            if row["answer"] in ("yes", "no") and normalize(row["text"]) == key:
                logger.info("game %s duplicate question %r", game_id, question)
                return {"answer": row["answer"], "note": "", "counted": False,
                        "duplicate": True, "state": self.get_state(game_id)}

        history = [(r["text"], r["answer"]) for r in rows if r["answer"] in ("yes", "no")][-self.max_questions:]
        verdict = self.agent.answer_question(secret, question, history, language)  # may raise AgentError

        note = verdict.note
        if note and normalize(secret) in normalize(note):
            logger.warning("game %s AI note leaked the secret; note dropped", game_id)
            note = ""
        counted = verdict.answer in ("yes", "no")

        with self._db() as conn:
            game = self._load_active(conn, game_id)
            conn.execute(
                "INSERT INTO turns (game_id, kind, text, answer, note, counted, created_at)"
                " VALUES (?, 'question', ?, ?, ?, ?, ?)",
                (game_id, question, verdict.answer, note, int(counted), _now()),
            )
            if counted:
                conn.execute("UPDATE games SET turns_used = turns_used + 1 WHERE id = ?", (game_id,))
            state = self._state(conn, self._load(conn, game_id))
        logger.info("game %s question=%r answer=%s counted=%s remaining=%d",
                    game_id, question, verdict.answer, counted, state["remaining"])
        return {"answer": verdict.answer, "note": note, "counted": counted,
                "duplicate": False, "state": state}

    def guess(self, game_id: str, guess: Any) -> dict[str, Any]:
        guess = self._clean_text(guess)
        with self._db() as conn:
            game = self._load_active(conn, game_id)
            secret, language = game["secret"], game["language"]
            final = game["turns_used"] >= self.max_questions

        if normalize(guess) == normalize(secret):
            correct, judged_by = True, "exact"
        else:
            try:
                correct, judged_by = self.agent.judge_guess(secret, guess, language), "ai"
            except AgentError as exc:
                logger.warning("game %s guess judge unavailable (%s); treating as wrong", game_id, exc)
                correct, judged_by = False, "fallback"

        with self._db() as conn:
            self._load_active(conn, game_id)
            conn.execute(
                "INSERT INTO turns (game_id, kind, text, answer, counted, created_at)"
                " VALUES (?, 'guess', ?, ?, ?, ?)",
                (game_id, guess, "correct" if correct else "wrong", 0 if correct or final else 1, _now()),
            )
            if correct:
                conn.execute("UPDATE games SET status='won', finished_at=? WHERE id=?", (_now(), game_id))
            elif final:
                conn.execute("UPDATE games SET status='lost', finished_at=? WHERE id=?", (_now(), game_id))
            else:
                conn.execute("UPDATE games SET turns_used = turns_used + 1 WHERE id = ?", (game_id,))
            state = self._state(conn, self._load(conn, game_id))
        logger.info("game %s guess=%r correct=%s judged_by=%s status=%s",
                    game_id, guess, correct, judged_by, state["status"])
        return {"correct": correct, "state": state}

    def give_up(self, game_id: str) -> dict[str, Any]:
        with self._db() as conn:
            self._load_active(conn, game_id)
            conn.execute("UPDATE games SET status='gave_up', finished_at=? WHERE id=?", (_now(), game_id))
            state = self._state(conn, self._load(conn, game_id))
        logger.info("game %s gave up", game_id)
        return state

    def stats(self) -> dict[str, Any]:
        with self._db() as conn:
            counts = {r["status"]: r["n"] for r in conn.execute(
                "SELECT status, COUNT(*) AS n FROM games GROUP BY status")}
            avg: Optional[float] = conn.execute(
                "SELECT AVG(turns_used) FROM games WHERE status = 'won'").fetchone()[0]
        return {
            "won": counts.get("won", 0),
            "lost": counts.get("lost", 0) + counts.get("gave_up", 0),
            "active": counts.get("active", 0),
            "avg_turns_to_win": round(avg, 1) if avg is not None else None,
        }
