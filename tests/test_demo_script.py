"""scripts/demo.py builds the finale's offline demo data through the app's own API."""
import json
import os
import sqlite3
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _seed(db_path):
    env = dict(os.environ, BKO_NO_DOTENV="1", PYTHONIOENCODING="utf-8")
    env.pop("SARVAM_API_KEY", None)
    env.pop("BKO_SHOP_ITEMS", None)  # the demo shows only the 20 kirana samples
    return subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "demo.py"), "--seed-only", "--db", db_path],
                          cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)


def _orders(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return [dict(r) for r in c.execute("SELECT * FROM orders ORDER BY id")]


def test_demo_data_is_built_and_marked_practice(tmp_path):
    db_path = str(tmp_path / "demo.db")
    r = _seed(db_path)
    assert r.returncode == 0, r.stdout + r.stderr
    orders = _orders(db_path)
    assert len(orders) == 5
    assert [o["status"] for o in orders].count("dispatched") == 1
    assert all(json.loads(o["stats"])["test"] for o in orders)  # no made-up Pilot numbers
    assert "Tata Tea 1kg" in orders[-1]["items"]
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 20  # no pipe/tank list (11 Dec)
    assert "bill date" in r.stdout and "-04-01" in r.stdout  # Busy's Demo Copy takes 1-15 April only
    c = sqlite3.connect(db_path)
    meta = dict(c.execute("SELECT k, v FROM meta WHERE k LIKE 'busy_%'"))
    assert "<Config>" in meta["busy_company"]  # the demo Busy company's settings
    assert "gupta kirana" in json.loads(meta["busy_parties"])
    assert json.loads(meta["busy_units"])["lux soap"] == "Ctn."


def test_demo_data_starts_fresh_each_run(tmp_path):
    db_path = str(tmp_path / "demo.db")
    assert _seed(db_path).returncode == 0
    assert _seed(db_path).returncode == 0
    assert len(_orders(db_path)) == 5  # not 10: the old demo data is replaced
