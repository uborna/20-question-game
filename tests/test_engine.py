"""Tests for engine.py: rules, SQLite persistence and secrecy of the word.

Written with unittest.TestCase so they run with plain `python -m unittest`
and also under pytest (`pytest`).
"""
import os
import tempfile
import unittest

from tests.helpers import FakeAgent
from agent import AgentError, Verdict
from engine import EngineError, GameEngine, normalize


class NormalizeTests(unittest.TestCase):
    def test_case_articles_and_punctuation(self):
        self.assertEqual(normalize("  The  Cat!! "), "cat")
        self.assertEqual(normalize("An apple."), "apple")

    def test_persian_letter_variants(self):
        self.assertEqual(normalize("كتاب"), normalize("کتاب"))          # Arabic kaf
        self.assertEqual(normalize("ماهي"), normalize("ماهی"))          # Arabic yeh
        self.assertEqual(normalize("می‌خواهم"), normalize("میخواهم"))   # ZWNJ

    def test_accents_removed(self):
        self.assertEqual(normalize("café"), "cafe")


class EngineTestCase(unittest.TestCase):
    max_questions = 20

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.agent = FakeAgent(word="cat", rules={
            "animal": Verdict("yes"),
            "gibberish": Verdict("invalid", "Ask a yes/no question"),
            "leak": Verdict("invalid", "it is a Cat, silly"),
        }, synonyms=["kitten"])
        self.engine = GameEngine(os.path.join(self._tmp.name, "t.db"), self.agent,
                                 max_questions=self.max_questions)

    def start(self, **kw):
        return self.engine.start_game(**kw)


class StartGameTests(EngineTestCase):
    def test_new_game_hides_the_secret(self):
        state = self.start()
        self.assertEqual(state["status"], "active")
        self.assertEqual(state["remaining"], 20)
        self.assertEqual(state["hint_category"], "animal")
        self.assertNotIn("secret", state)

    def test_bad_language_and_category(self):
        with self.assertRaises(EngineError) as ctx:
            self.start(language="xx")
        self.assertEqual(ctx.exception.code, "bad_language")
        with self.assertRaises(EngineError) as ctx:
            self.start(category="cars")
        self.assertEqual(ctx.exception.code, "bad_category")

    def test_previous_words_are_passed_to_the_ai_to_avoid(self):
        self.start()
        self.start()
        _, (_, _, avoid) = self.agent.calls[-1]
        self.assertEqual(avoid, ("cat",))

    def test_agent_failure_propagates_and_creates_no_game(self):
        self.agent.fail_with = AgentError("down")
        with self.assertRaises(AgentError):
            self.start()
        self.assertEqual(self.engine.stats()["active"], 0)

    def test_unknown_game(self):
        with self.assertRaises(EngineError) as ctx:
            self.engine.get_state("nope")
        self.assertEqual(ctx.exception.status, 404)


class AskTests(EngineTestCase):
    def test_yes_no_answers_use_a_turn(self):
        game = self.start()["id"]
        res = self.engine.ask(game, "Is it an animal?")
        self.assertEqual(res["answer"], "yes")
        self.assertTrue(res["counted"])
        self.assertEqual(res["state"]["remaining"], 19)
        res = self.engine.ask(game, "Is it red?")
        self.assertEqual(res["answer"], "no")
        self.assertEqual(res["state"]["turns_used"], 2)

    def test_invalid_questions_are_free(self):
        game = self.start()["id"]
        res = self.engine.ask(game, "gibberish")
        self.assertEqual(res["answer"], "invalid")
        self.assertFalse(res["counted"])
        self.assertEqual(res["note"], "Ask a yes/no question")
        self.assertEqual(res["state"]["remaining"], 20)

    def test_duplicate_question_is_free_and_skips_the_ai(self):
        game = self.start()["id"]
        self.engine.ask(game, "Is it an animal?")
        res = self.engine.ask(game, "  is it an ANIMAL ")
        self.assertTrue(res["duplicate"])
        self.assertEqual(res["answer"], "yes")
        self.assertEqual(self.agent.count("answer_question"), 1)
        self.assertEqual(res["state"]["remaining"], 19)

    def test_history_is_sent_to_the_ai_for_consistency(self):
        game = self.start()["id"]
        self.engine.ask(game, "Is it an animal?")
        self.engine.ask(game, "Is it big?")
        name, (secret, question, history, language) = self.agent.calls[-1]
        self.assertEqual((name, secret, question, language), ("answer_question", "cat", "Is it big?", "fa"))
        self.assertEqual(history, (("Is it an animal?", "yes"),))

    def test_note_that_leaks_the_secret_is_dropped(self):
        game = self.start()["id"]
        res = self.engine.ask(game, "leak")
        self.assertEqual(res["note"], "")

    def test_empty_and_overlong_text(self):
        game = self.start()["id"]
        for bad, code in (("   ", "empty_text"), (None, "empty_text"), ("x" * 201, "text_too_long")):
            with self.assertRaises(EngineError) as ctx:
                self.engine.ask(game, bad)
            self.assertEqual(ctx.exception.code, code)

    def test_ai_failure_does_not_burn_a_turn(self):
        game = self.start()["id"]
        self.agent.fail_with = AgentError("down")
        with self.assertRaises(AgentError):
            self.engine.ask(game, "Is it an animal?")
        self.assertEqual(self.engine.get_state(game)["remaining"], 20)
        self.assertEqual(self.engine.get_state(game)["turns"], [])


class TwentyQuestionLimitTests(EngineTestCase):
    max_questions = 3

    def test_no_questions_after_the_limit_but_a_final_guess_is_allowed(self):
        game = self.start()["id"]
        for i in range(3):
            self.engine.ask(game, f"Question number {i}?")
        state = self.engine.get_state(game)
        self.assertEqual(state["remaining"], 0)
        self.assertTrue(state["final_guess"])
        with self.assertRaises(EngineError) as ctx:
            self.engine.ask(game, "One more?")
        self.assertEqual(ctx.exception.code, "no_questions_left")

        res = self.engine.guess(game, "dog")           # final guess, wrong
        self.assertFalse(res["correct"])
        self.assertEqual(res["state"]["status"], "lost")
        self.assertEqual(res["state"]["secret"], "cat")

    def test_final_guess_can_still_win(self):
        game = self.start()["id"]
        for i in range(3):
            self.engine.ask(game, f"Question number {i}?")
        res = self.engine.guess(game, "Cat")
        self.assertEqual(res["state"]["status"], "won")


class GuessTests(EngineTestCase):
    def test_exact_guess_wins_without_calling_the_ai(self):
        game = self.start()["id"]
        res = self.engine.guess(game, "  the CAT! ")
        self.assertTrue(res["correct"])
        self.assertEqual(res["state"]["status"], "won")
        self.assertEqual(res["state"]["secret"], "cat")
        self.assertEqual(self.agent.count("judge_guess"), 0)

    def test_ai_accepts_a_synonym(self):
        game = self.start()["id"]
        self.assertTrue(self.engine.guess(game, "kitten")["correct"])

    def test_wrong_guess_costs_one_turn_and_game_continues(self):
        game = self.start()["id"]
        res = self.engine.guess(game, "dog")
        self.assertFalse(res["correct"])
        self.assertEqual(res["state"]["status"], "active")
        self.assertEqual(res["state"]["remaining"], 19)
        self.assertNotIn("secret", res["state"])

    def test_if_the_judge_is_down_a_non_exact_guess_counts_as_wrong(self):
        game = self.start()["id"]
        self.agent.fail_judge = True
        res = self.engine.guess(game, "kitten")
        self.assertFalse(res["correct"])
        self.assertEqual(res["state"]["status"], "active")

    def test_finished_game_rejects_more_moves(self):
        game = self.start()["id"]
        self.engine.guess(game, "cat")
        for call in (lambda: self.engine.ask(game, "Is it big?"),
                     lambda: self.engine.guess(game, "cat"),
                     lambda: self.engine.give_up(game)):
            with self.assertRaises(EngineError) as ctx:
                call()
            self.assertEqual((ctx.exception.code, ctx.exception.status), ("game_over", 409))


class GiveUpAndStatsTests(EngineTestCase):
    def test_give_up_reveals_the_word(self):
        game = self.start()["id"]
        state = self.engine.give_up(game)
        self.assertEqual(state["status"], "gave_up")
        self.assertEqual(state["secret"], "cat")

    def test_stats(self):
        a, b, c = (self.start()["id"] for _ in range(3))
        self.engine.ask(a, "Is it big?")
        self.engine.guess(a, "cat")          # win after 1 turn
        self.engine.give_up(b)
        stats = self.engine.stats()
        self.assertEqual((stats["won"], stats["lost"], stats["active"]), (1, 1, 1))
        self.assertEqual(stats["avg_turns_to_win"], 1.0)

    def test_state_survives_a_new_engine_instance(self):
        game = self.start()["id"]
        self.engine.ask(game, "Is it an animal?")
        reopened = GameEngine(self.engine.db_path, self.agent)
        state = reopened.get_state(game)
        self.assertEqual(state["turns"][0]["text"], "Is it an animal?")
        self.assertEqual(state["remaining"], 19)


class SubmitTests(EngineTestCase):
    def test_question_goes_to_ask(self):
        game = self.engine.start_game("en")
        res = self.engine.submit(game["id"], "is it an animal?")
        self.assertEqual(res["kind"], "question")
        self.assertEqual(res["answer"], "yes")

    def test_guess_is_judged(self):
        game = self.engine.start_game("en")
        res = self.engine.submit(game["id"], "guess: kitten")
        self.assertEqual((res["kind"], res["correct"]), ("guess", True))
        self.assertEqual(res["state"]["status"], "won")

    def test_wrong_guess_costs_a_turn(self):
        game = self.engine.start_game("en")
        res = self.engine.submit(game["id"], "guess: dog")
        self.assertEqual((res["kind"], res["correct"]), ("guess", False))
        self.assertEqual(res["state"]["remaining"], self.max_questions - 1)

    def test_falls_back_to_heuristic_when_ai_cannot_classify(self):
        game = self.engine.start_game("en")
        self.agent.classify_message = lambda *a: (_ for _ in ()).throw(AgentError("down"))
        self.assertEqual(self.engine.submit(game["id"], "dog")["kind"], "guess")
        self.assertEqual(self.engine.submit(game["id"], "is it big?")["kind"], "question")


class SubmitFinalTests(EngineTestCase):
    max_questions = 1

    def test_last_message_is_always_a_guess(self):
        game = self.engine.start_game("en")
        self.engine.ask(game["id"], "is it an animal?")
        res = self.engine.submit(game["id"], "is it a cat?")
        self.assertEqual(res["kind"], "guess")
        self.assertEqual(self.agent.count("classify_message"), 0)


if __name__ == "__main__":
    unittest.main()
