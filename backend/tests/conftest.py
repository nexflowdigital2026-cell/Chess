import os
import shutil
import sys
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ["DB_PATH"] = os.path.join(_tmp, "test.sqlite3")
os.environ.setdefault("STOCKFISH_PATH", shutil.which("stockfish") or "/usr/games/stockfish")
os.environ["ANALYSIS_NODES"] = "20000"
os.environ["QUICK_NODES"] = "20000"
os.environ["STOCKFISH_THREADS"] = "1"
os.environ["STOCKFISH_HASH_MB"] = "16"
os.environ["OPENROUTER_API_KEY"] = ""
os.environ["SYNC_INTERVAL_MIN"] = "0"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db  # noqa: E402

db.init()


@pytest.fixture()
def conn():
    c = db.connect()
    yield c
    c.close()


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        r = c.post("/api/auth/setup", json={"email": "admin@example.com", "password": "secret123", "name": "Admin"})
        assert r.status_code == 200, r.text
        yield c


@pytest.fixture(scope="session")
def worker():
    from app.engine import Engine
    from app.jobs import Worker

    w = Worker(engine=Engine(1, 16))
    yield w
    w.engine.close()
