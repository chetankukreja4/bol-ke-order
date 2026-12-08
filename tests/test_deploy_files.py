"""Deploy files: the shop PIN reaches the container, and the optional HTTPS
(Caddy) service stays off for a plain `docker compose up`."""
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
ROOT = Path(__file__).resolve().parent.parent


def test_compose_passes_the_pin_and_keeps_caddy_optional():
    c = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    env = c["services"]["bol-ke-order"]["environment"]
    assert any(e.startswith("BKO_PIN=") for e in env)  # else a PIN in .env is silently ignored
    assert not any(e.startswith("BKO_DEMO") for e in env)  # demo reset never reaches a real shop
    caddy = c["services"]["caddy"]
    assert caddy["profiles"] == ["https"] and "./Caddyfile:/etc/caddy/Caddyfile:ro" in caddy["volumes"]


def test_caddyfile_proxies_to_the_app():
    s = (ROOT / "Caddyfile").read_text(encoding="utf-8")
    assert "{$BKO_DOMAIN}" in s and "reverse_proxy bol-ke-order:8000" in s


def test_ci_workflow_is_valid_yaml():
    w = yaml.safe_load((ROOT / ".github/workflows/tests.yml").read_text(encoding="utf-8"))
    assert {"pytest", "compose"} <= set(w["jobs"])  # a broken file silently runs no CI at all
