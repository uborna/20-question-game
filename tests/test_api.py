"""Tests for main.py: HTTP API, error mapping and logging setup."""
import io
import logging
import os
import tempfile
import unittest

from tests.helpers import FakeAgent
from agent import AgentError, Verdict
from main import create_app, setup_logging

LOG_DIR = tempfile.mkdtemp(prefix="twentyq-test-logs-")


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.agent = FakeAgent(word="cat", rules={"animal": Verdict("yes")}, synonyms=["kitten"])
        app = create_app({"TESTING": True, "DB_PATH": os.path.join(self._tmp.name, "t.db"),
                          "LOG_DIR": LOG_DIR}, agent=self.agent)
        self.client = app.test_client()

    def start(self, **body):
        res = self.client.post("/api/games", json={"language": "en", "category": "animal", **body})
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        return res.get_json()


class PagesTests(ApiTestCase):
    def test_index_page(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        html = res.get_data(as_text=True)
        self.assertIn("/static/app.js", html)
        self.assertIn('dir="rtl"', html)

    def test_static_files_are_served(self):
        for path in ("/static/app.js", "/static/config.js", "/static/style.css"):
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_api_allows_configured_github_pages_origin(self):
        app = create_app(
            {"TESTING": True, "DB_PATH": os.path.join(self._tmp.name, "cors.db"),
             "LOG_DIR": LOG_DIR, "CORS_ORIGINS": "https://uborna.github.io"},
            agent=self.agent,
        )
        response = app.test_client().options(
            "/api/games",
            headers={
                "Origin": "https://uborna.github.io",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(response.headers["Access-Control-Allow-Origin"], "https://uborna.github.io")
        self.assertIn("POST", response.headers["Access-Control-Allow-Methods"])
        self.assertIn("Content-Type", response.headers["Access-Control-Allow-Headers"])
        self.assertIn("Origin", response.headers["Vary"])

    def test_api_does_not_allow_unconfigured_origins(self):
        response = self.client.get(
            "/api/health", headers={"Origin": "https://attacker.example"}
        )
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    def test_health(self):
        self.assertEqual(self.client.get("/api/health").get_json(), {"status": "ok", "ai": True})


class GameFlowTests(ApiTestCase):
    def test_full_game_win(self):
        game = self.start()
        self.assertNotIn("secret", game)

        res = self.client.post(f"/api/games/{game['id']}/ask", json={"question": "Is it an animal?"})
        body = res.get_json()
        self.assertEqual((res.status_code, body["answer"], body["counted"]), (200, "yes", True))
        self.assertEqual(body["state"]["remaining"], 19)
        self.assertNotIn("secret", body["state"])

        res = self.client.post(f"/api/games/{game['id']}/guess", json={"guess": "cat"})
        body = res.get_json()
        self.assertTrue(body["correct"])
        self.assertEqual((body["state"]["status"], body["state"]["secret"]), ("won", "cat"))

        # state can be reloaded later (page refresh)
        again = self.client.get(f"/api/games/{game['id']}").get_json()
        self.assertEqual(again["status"], "won")
        self.assertEqual(len(again["turns"]), 2)

    def test_give_up_and_stats(self):
        game = self.start()
        body = self.client.post(f"/api/games/{game['id']}/give-up").get_json()
        self.assertEqual((body["status"], body["secret"]), ("gave_up", "cat"))
        self.assertEqual(self.client.get("/api/stats").get_json()["lost"], 1)

    def test_wrong_json_or_missing_fields(self):
        game = self.start()
        res = self.client.post(f"/api/games/{game['id']}/ask", data="not json", content_type="text/plain")
        self.assertEqual((res.status_code, res.get_json()["error"]), (400, "empty_text"))
        res = self.client.post("/api/games", json={"language": "de"})
        self.assertEqual((res.status_code, res.get_json()["error"]), (400, "bad_language"))

    def test_unknown_game_and_finished_game(self):
        self.assertEqual(self.client.get("/api/games/missing").status_code, 404)
        game = self.start()
        self.client.post(f"/api/games/{game['id']}/give-up")
        res = self.client.post(f"/api/games/{game['id']}/ask", json={"question": "Is it big?"})
        self.assertEqual((res.status_code, res.get_json()["error"]), (409, "game_over"))

    def test_unknown_route_returns_json_404(self):
        res = self.client.get("/api/nothing")
        self.assertEqual((res.status_code, res.get_json()["error"]), (404, "not_found"))


class AiFailureTests(ApiTestCase):
    def test_ai_outage_maps_to_503(self):
        self.agent.fail_with = AgentError("quota exceeded")
        res = self.client.post("/api/games", json={"language": "en"})
        self.assertEqual((res.status_code, res.get_json()["error"]), (503, "ai_unavailable"))

    def test_outage_during_a_game_keeps_the_game_playable(self):
        game = self.start()
        self.agent.fail_with = AgentError("flaky")
        res = self.client.post(f"/api/games/{game['id']}/ask", json={"question": "Is it an animal?"})
        self.assertEqual(res.status_code, 503)
        self.agent.fail_with = None
        res = self.client.post(f"/api/games/{game['id']}/ask", json={"question": "Is it an animal?"})
        self.assertEqual(res.get_json()["state"]["remaining"], 19)


class TranscribeTests(ApiTestCase):
    def post_audio(self, data=b"abc", **extra):
        form = {"language": "en", **extra}
        if data is not None:
            form["audio"] = (io.BytesIO(data), "voice.webm", "audio/webm;codecs=opus")
        return self.client.post("/api/transcribe", data=form, content_type="multipart/form-data")

    def test_transcribes_audio(self):
        res = self.post_audio()
        self.assertEqual(res.get_json(), {"text": "is it an animal"})
        name, (size, mime, language) = self.agent.calls[-1]
        self.assertEqual((name, size, language), ("transcribe", 3, "en"))
        self.assertTrue(mime.startswith("audio/webm"))

    def test_rejects_missing_or_empty_audio(self):
        self.assertEqual(self.post_audio(data=None).status_code, 400)
        self.assertEqual(self.post_audio(data=b"").status_code, 400)

    def test_rejects_huge_recordings(self):
        self.assertEqual(self.post_audio(data=b"x" * (9 * 1024 * 1024)).status_code, 413)


class LoggingTests(ApiTestCase):
    def test_requests_are_logged(self):
        with self.assertLogs("twentyq.app", "INFO") as logs:
            self.client.get("/api/health")
        self.assertIn("GET /api/health -> 200", "\n".join(logs.output))

    def test_engine_events_are_logged(self):
        with self.assertLogs("twentyq.engine", "INFO") as logs:
            game = self.start()
            self.client.post(f"/api/games/{game['id']}/ask", json={"question": "Is it an animal?"})
        text = "\n".join(logs.output)
        self.assertIn("started", text)
        self.assertIn("answer=yes", text)

    def test_setup_logging_writes_a_rotating_log_file(self):
        root = logging.getLogger("twentyq")
        saved = root.handlers[:]
        root.handlers.clear()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                setup_logging("DEBUG", tmp)
                logging.getLogger("twentyq.agent").info("ai.pick_word ok hello-file")
                for handler in root.handlers:
                    handler.flush()
                with open(os.path.join(tmp, "app.log"), encoding="utf-8") as fh:
                    self.assertIn("ai.pick_word ok hello-file", fh.read())
                for handler in root.handlers:
                    handler.close()
        finally:
            root.handlers[:] = saved


class MessageEndpointTests(ApiTestCase):
    def test_message_routes_question_and_guess(self):
        game = self.start()
        q = self.client.post(f"/api/games/{game['id']}/message", json={"text": "is it an animal?"})
        self.assertEqual((q.status_code, q.get_json()["kind"], q.get_json()["answer"]), (200, "question", "yes"))
        g = self.client.post(f"/api/games/{game['id']}/message", json={"text": "guess: kitten"})
        self.assertEqual((g.get_json()["kind"], g.get_json()["correct"]), ("guess", True))

    def test_message_rejects_empty_text(self):
        game = self.start()
        res = self.client.post(f"/api/games/{game['id']}/message", json={"text": "  "})
        self.assertEqual(res.status_code, 400)


if __name__ == "__main__":
    unittest.main()
