"""main.py - Flask app for the 20 Questions web game.

Run:   python main.py            (dev server, http://127.0.0.1:5000)
Prod:  gunicorn "main:create_app()"

Configuration comes from .env (see .env.example).
"""
from __future__ import annotations

import logging
import os
import time
from logging.handlers import RotatingFileHandler
from typing import Any, Optional

from dotenv import load_dotenv
from flask import Flask, g, jsonify, render_template, request

from agent import AgentError, GameAgent, UnavailableAgent, build_agent_from_env
from engine import EngineError, GameEngine, LANGUAGES

logger = logging.getLogger("twentyq.app")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_AUDIO_BYTES = 8 * 1024 * 1024


def setup_logging(level: Optional[str] = None, log_dir: Optional[str] = None) -> None:
    """Console + rotating file logging for everything under 'twentyq'.

    The AI's activity is logged by agent.py under 'twentyq.agent'; the file
    log is the place to read what the AI did (picked a word, answered, judged...).
    """
    level_name = (level or os.getenv("LOG_LEVEL") or "INFO").upper()
    root = logging.getLogger("twentyq")
    root.setLevel(getattr(logging, level_name, logging.INFO))
    root.propagate = False
    if root.handlers:  # create_app() can run many times (tests, reloader)
        return
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)
    log_dir = log_dir or os.getenv("LOG_DIR") or os.path.join(BASE_DIR, "logs")
    try:
        os.makedirs(log_dir, exist_ok=True)
        file_handler = RotatingFileHandler(
            os.path.join(log_dir, "app.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except OSError as exc:  # read-only disk etc. - console logging still works
        root.warning("file logging disabled: %s", exc)


def create_app(test_config: Optional[dict[str, Any]] = None, agent: Optional[GameAgent] = None) -> Flask:
    load_dotenv()
    app = Flask(__name__)
    app.config.update(
        DB_PATH=os.getenv("DB_PATH", os.path.join(BASE_DIR, "twentyq.db")),
        MAX_CONTENT_LENGTH=MAX_AUDIO_BYTES + 64 * 1024,
        JSON_AS_ASCII=False,
        CORS_ORIGINS=os.getenv("CORS_ORIGINS", ""),
    )
    if test_config:
        app.config.update(test_config)

    configured_origins = app.config["CORS_ORIGINS"]
    if isinstance(configured_origins, str):
        configured_origins = configured_origins.split(",")
    cors_origins = {
        origin.strip().rstrip("/")
        for origin in configured_origins
        if isinstance(origin, str) and origin.strip()
    }

    setup_logging(app.config.get("LOG_LEVEL"), app.config.get("LOG_DIR"))
    agent = agent or build_agent_from_env()
    engine = GameEngine(app.config["DB_PATH"], agent)
    app.extensions["engine"] = engine
    app.extensions["agent"] = agent

    # -- request logging ---------------------------------------------------
    @app.before_request
    def _start_timer() -> None:
        g.t0 = time.perf_counter()

    @app.after_request
    def _log_request(resp):
        if request.path.startswith("/api/"):
            logger.info("%s %s -> %d (%d ms)", request.method, request.path, resp.status_code,
                        (time.perf_counter() - g.t0) * 1000)
            origin = request.headers.get("Origin", "").rstrip("/")
            if origin and origin in cors_origins:
                resp.headers["Access-Control-Allow-Origin"] = origin
                resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
                resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
                resp.vary.add("Origin")
        return resp

    # -- errors ------------------------------------------------------------
    @app.errorhandler(EngineError)
    def _engine_error(err: EngineError):
        return jsonify(error=err.code, message=err.message), err.status

    @app.errorhandler(AgentError)
    def _agent_error(err: AgentError):
        logger.error("AI unavailable: %s", err)
        return jsonify(error="ai_unavailable", message="The AI is not available right now."), 503

    @app.errorhandler(404)
    def _not_found(_):
        return jsonify(error="not_found", message="Not found."), 404

    @app.errorhandler(413)
    def _too_big(_):
        return jsonify(error="too_large", message="Recording is too long."), 413

    # -- pages & API -------------------------------------------------------
    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", ai=not isinstance(agent, UnavailableAgent))

    def _json() -> dict[str, Any]:
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    @app.post("/api/games")
    def start_game():
        data = _json()
        return jsonify(engine.start_game(data.get("language", "fa"), data.get("category", "any"))), 201

    @app.get("/api/games/<game_id>")
    def get_game(game_id: str):
        return jsonify(engine.get_state(game_id))

    @app.post("/api/games/<game_id>/message")
    def message(game_id: str):
        return jsonify(engine.submit(game_id, _json().get("text")))

    @app.post("/api/games/<game_id>/ask")
    def ask(game_id: str):
        return jsonify(engine.ask(game_id, _json().get("question")))

    @app.post("/api/games/<game_id>/guess")
    def guess(game_id: str):
        return jsonify(engine.guess(game_id, _json().get("guess")))

    @app.post("/api/games/<game_id>/give-up")
    def give_up(game_id: str):
        return jsonify(engine.give_up(game_id))

    @app.get("/api/stats")
    def stats():
        return jsonify(engine.stats())

    @app.post("/api/transcribe")
    def transcribe():
        file = request.files.get("audio")
        language = request.form.get("language", "fa")
        if file is None or language not in LANGUAGES:
            raise EngineError("bad_audio", "Send an audio file in the 'audio' field.")
        audio = file.read(MAX_AUDIO_BYTES + 1)
        if not audio:
            raise EngineError("bad_audio", "The recording is empty.")
        if len(audio) > MAX_AUDIO_BYTES:
            raise EngineError("too_large", "Recording is too long.", 413)
        text = agent.transcribe(audio, file.mimetype or "audio/webm", language)
        return jsonify(text=text)

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG") == "1",
    )
