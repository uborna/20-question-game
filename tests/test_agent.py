"""Tests for agent.py using a fake Gemini client (no network, no API key)."""
import base64
import json
import os
import unittest
from unittest import mock

from tests.helpers import FakeClient
from agent import (
    DEFAULT_MODEL, DEFAULT_TIMEOUT_MS, AgentError, GeminiAgent, UnavailableAgent, Verdict, WordPick,
    build_agent_from_env,
)


def make_agent(outputs, **kw) -> tuple[GeminiAgent, FakeClient]:
    client = FakeClient(outputs)
    kw.setdefault("retry_delay", 0)
    return GeminiAgent(client=client, model="gemini-3.5-flash-lite", **kw), client


class AnswerQuestionTests(unittest.TestCase):
    def test_parses_a_verdict_and_calls_the_interactions_api_correctly(self):
        agent, client = make_agent([json.dumps({"answer": "yes", "note": ""})])
        verdict = agent.answer_question("cat", "Is it alive?", [("Is it big?", "no")], "en")
        self.assertEqual(verdict, Verdict("yes", ""))

        req = client.requests[0]
        self.assertEqual(req["model"], "gemini-3.5-flash-lite")
        self.assertIs(req["store"], False)
        self.assertIn("20 Questions", req["system_instruction"])
        self.assertEqual(req["response_format"]["mime_type"], "application/json")
        self.assertIn("answer", req["response_format"]["schema"]["properties"])
        self.assertIn("Secret word: cat", req["input"])
        self.assertIn("Is it big? -> no", req["input"])
        self.assertIn("Is it alive?", req["input"])
        self.assertEqual(req["generation_config"]["temperature"], 0.0)

    def test_accepts_json_wrapped_in_code_fences(self):
        agent, _ = make_agent(['```json\n{"answer": "NO", "note": ""}\n```'])
        self.assertEqual(agent.answer_question("cat", "Is it red?", [], "en").answer, "no")

    def test_invalid_verdict_keeps_the_note(self):
        agent, _ = make_agent([json.dumps({"answer": "invalid", "note": "Not a question"})])
        self.assertEqual(agent.answer_question("cat", "hello", [], "en"), Verdict("invalid", "Not a question"))

    def test_thinking_level_is_only_sent_when_configured(self):
        agent, client = make_agent([json.dumps({"answer": "yes", "note": ""})], thinking_level="minimal")
        agent.answer_question("cat", "Is it alive?", [], "en")
        self.assertEqual(client.requests[0]["generation_config"]["thinking_level"], "minimal")


class RetryTests(unittest.TestCase):
    def test_retries_after_an_error_then_succeeds(self):
        good = json.dumps({"answer": "yes", "note": ""})
        agent, client = make_agent([RuntimeError("503"), good], max_retries=2)
        self.assertEqual(agent.answer_question("cat", "Is it alive?", [], "en").answer, "yes")
        self.assertEqual(len(client.requests), 2)

    def test_bad_json_and_bad_enum_are_retried_then_raise_agent_error(self):
        agent, client = make_agent(["not json", json.dumps({"answer": "maybe", "note": ""})], max_retries=1)
        with self.assertRaises(AgentError):
            agent.answer_question("cat", "Is it alive?", [], "en")
        self.assertEqual(len(client.requests), 2)

    def test_gives_up_after_max_retries(self):
        agent, client = make_agent([RuntimeError("boom")], max_retries=2)
        with self.assertRaises(AgentError):
            agent.judge_guess("cat", "dog", "en")
        self.assertEqual(len(client.requests), 3)


class PickWordTests(unittest.TestCase):
    def test_returns_word_and_category(self):
        agent, client = make_agent([json.dumps({"word": "گربه", "category": "animal"})])
        pick = agent.pick_word("animal", "fa", ["سگ"])
        self.assertEqual(pick, WordPick("گربه", "animal"))
        req = client.requests[0]
        self.assertIn("Persian", req["system_instruction"])
        self.assertIn("سگ", req["input"])
        self.assertEqual(req["generation_config"]["temperature"], 1.0)

    def test_rejects_avoided_or_unusable_words_and_asks_again(self):
        agent, client = make_agent([
            json.dumps({"word": "dog", "category": "animal"}),          # in avoid list
            json.dumps({"word": "r2d2", "category": "object"}),         # has digits
            json.dumps({"word": "tiger", "category": "animal"}),
        ], max_retries=3)
        self.assertEqual(agent.pick_word("any", "en", ["Dog"]).word, "tiger")
        self.assertEqual(len(client.requests), 3)

    def test_unknown_category_falls_back_to_object(self):
        agent, _ = make_agent([json.dumps({"word": "lamp", "category": "weird"})])
        self.assertEqual(agent.pick_word("any", "en", []).category, "object")


class JudgeAndTranscribeTests(unittest.TestCase):
    def test_judge_guess(self):
        agent, _ = make_agent([json.dumps({"correct": True})])
        self.assertTrue(agent.judge_guess("cat", "kitty cat", "en"))

    def test_transcribe_sends_base64_audio_with_a_gemini_mime_type(self):
        agent, client = make_agent(["  is it an animal  "])
        text = agent.transcribe(b"\x00\x01\x02", "audio/mp4;codecs=mp4a", "en")
        self.assertEqual(text, "is it an animal")
        text_part, audio_part = client.requests[0]["input"]
        self.assertEqual(text_part["type"], "text")
        self.assertEqual(audio_part, {
            "type": "audio",
            "data": base64.b64encode(b"\x00\x01\x02").decode(),
            "mime_type": "audio/m4a",
        })
        self.assertNotIn("response_format", client.requests[0])


class ConfigTests(unittest.TestCase):
    def test_missing_api_key(self):
        with self.assertRaises(AgentError):
            GeminiAgent(api_key=None)

    def test_default_and_env_model(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(GeminiAgent(api_key="k").model, DEFAULT_MODEL)
        with mock.patch.dict(os.environ, {"GEMINI_MODEL": "gemini-3.5-flash-lite"}, clear=True):
            self.assertEqual(GeminiAgent(api_key="k").model, "gemini-3.5-flash-lite")

    def test_from_env_reads_key_and_model(self):
        env = {"GEMINI_API_KEY": "secret-key", "GEMINI_MODEL": "gemini-3.5-flash-lite"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("dotenv.load_dotenv"):
            agent = GeminiAgent.from_env()
        self.assertEqual((agent._api_key, agent.model), ("secret-key", "gemini-3.5-flash-lite"))
        self.assertEqual(agent.timeout_ms, DEFAULT_TIMEOUT_MS)

    def test_from_env_reads_timeout(self):
        env = {"GEMINI_API_KEY": "secret-key", "GEMINI_TIMEOUT_MS": "2500"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("dotenv.load_dotenv"):
            agent = GeminiAgent.from_env()
        self.assertEqual(agent.timeout_ms, 2500)

    @mock.patch("google.genai.Client")
    def test_sdk_client_has_a_bounded_timeout_and_no_internal_retries(self, client_factory):
        agent = GeminiAgent(api_key="secret-key", timeout_ms=2500)
        agent._get_client()
        options = client_factory.call_args.kwargs["http_options"]
        self.assertEqual(options.timeout, 2500)
        self.assertEqual(options.retry_options.attempts, 1)

    def test_timeout_must_be_positive(self):
        with self.assertRaises(ValueError):
            GeminiAgent(api_key="secret-key", timeout_ms=0)

    def test_without_a_key_the_app_gets_an_unavailable_agent(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch("dotenv.load_dotenv"):
            agent = build_agent_from_env()
        self.assertIsInstance(agent, UnavailableAgent)
        with self.assertRaises(AgentError):
            agent.pick_word("any", "en", [])
        with self.assertRaises(AgentError):
            agent.answer_question("cat", "q", [], "en")


class LoggingTests(unittest.TestCase):
    def test_ai_calls_are_logged(self):
        agent, _ = make_agent([json.dumps({"answer": "yes", "note": ""})])
        with self.assertLogs("twentyq.agent", "INFO") as logs:
            agent.answer_question("cat", "Is it alive?", [], "en")
        text = "\n".join(logs.output)
        self.assertIn("ai.answer_question ok", text)
        self.assertIn("Is it alive?", text)
        self.assertNotIn("cat", text.replace("answer_question", ""))   # secret never logged at INFO

    def test_secret_word_is_not_logged_at_info_but_is_at_debug(self):
        agent, _ = make_agent([json.dumps({"word": "tiger", "category": "animal"})] * 2)
        with self.assertLogs("twentyq.agent", "INFO") as logs:
            agent.pick_word("any", "en", [])
        self.assertNotIn("tiger", "\n".join(logs.output))
        with self.assertLogs("twentyq.agent", "DEBUG") as logs:
            agent.pick_word("any", "en", [])
        self.assertIn("tiger", "\n".join(logs.output))

    def test_failures_are_logged_as_warnings_and_errors(self):
        agent, _ = make_agent([RuntimeError("503 overloaded")], max_retries=1)
        with self.assertLogs("twentyq.agent", "WARNING") as logs, self.assertRaises(AgentError):
            agent.judge_guess("cat", "dog", "en")
        text = "\n".join(logs.output)
        self.assertIn("failed", text)
        self.assertIn("503 overloaded", text)
        self.assertIn("gave up", text)


if __name__ == "__main__":
    unittest.main()
