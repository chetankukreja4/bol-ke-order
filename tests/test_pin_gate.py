"""The shop PIN screen (11 Dec 2026): it was a window.prompt, which a tap anywhere outside
closed, and the app shell then showed without the PIN. Now a full-page gate that only a
right PIN opens. The data itself was never open: every /api call needs the PIN cookie."""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "static")


def _read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def test_pin_is_asked_on_a_gate_not_a_prompt():
    js = _read("app.js")
    assert not re.search(r"\bprompt\(", js)  # no browser prompt call anywhere
    body = js[js.index("function askPin()"):js.index("const post =")]
    assert "pinGate" in body and "locked" in body
    assert "resolve(false)" not in body  # nothing but a right PIN closes it


def test_gate_covers_the_app_and_has_no_close_button():
    html = _read("index.html")
    gate = re.search(r'<div id="pinGate".*?</div>\s*<div id="toast"', html, re.S).group(0)
    assert 'aria-modal="true"' in gate and 'type="password"' in gate
    assert "Band" not in gate and "close" not in gate.lower().replace("closes", "")
    css = _read("style.css")
    assert re.search(r"\.pin-gate \{[^}]*position: fixed; inset: 0;", css)
    assert "body.locked > main" in css
