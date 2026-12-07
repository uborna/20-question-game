"""Shared test doubles: a scripted GameAgent and a fake Gemini client."""
from __future__ import annotations

import os
import sys
from types import SimpleNamespace
from typing import Any, Callable, Optional, Sequence

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import AgentError, Intent, Verdict, WordPick  # noqa: E402


class FakeAgent:
    """Deterministic GameAgent. Answers come from `rules` (substring -> verdict)."""

    def __init__(self, word: str = "cat", category: str = "animal",
                 rules: Optional[dict[str, Verdict]] = None,
                 synonyms: Sequence[str] = ()) -> None:
        self.word, self.category = word, category
        self.rules = rules or {}
        self.synonyms = {s.casefold() for s in synonyms}
        self.fail_with: Optional[Exception] = None   # raise on every call
        self.fail_judge = False
        self.calls: list[tuple[str, tuple]] = []

    def _check(self, name: str, *args: Any) -> None:
        self.calls.append((name, args))
        if self.fail_with:
            raise self.fail_with

    def count(self, name: str) -> int:
        return sum(1 for n, _ in self.calls if n == name)

    def pick_word(self, category, language, avoid):
        self._check("pick_word", category, language, tuple(avoid))
        return WordPick(self.word, self.category)

    def answer_question(self, secret, question, history, language):
        self._check("answer_question", secret, question, tuple(history), language)
        for needle, verdict in self.rules.items():
            if needle in question:
                return verdict
        return Verdict("no")

    def judge_guess(self, secret, guess, language):
        self._check("judge_guess", secret, guess, language)
        if self.fail_judge:
            raise AgentError("judge down")
        return guess.casefold() in self.synonyms

    def classify_message(self, text, language):
        self._check("classify_message", text, language)
        if text.startswith("guess:"):
            return Intent("guess", text[6:].strip())
        return Intent("question")

    def transcribe(self, audio, mime_type, language):
        self._check("transcribe", len(audio), mime_type, language)
        return "is it an animal"


class FakeClient:
    """Mimics `genai.Client().interactions.create(...)`.

    `outputs` is a list of strings (returned in order) or Exceptions (raised).
    The last item repeats once the list is exhausted.
    """

    def __init__(self, outputs: Sequence[Any]) -> None:
        self.outputs = list(outputs)
        self.requests: list[dict[str, Any]] = []
        self.interactions = SimpleNamespace(create=self._create)

    def _create(self, **kwargs: Any):
        self.requests.append(kwargs)
        item = self.outputs[min(len(self.requests), len(self.outputs)) - 1]
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(output_text=item)
