"""Plain-text PDF of the deck, for upload forms that check the text.

Scaler's checker refused the Edge-printed deck ("We can't read text in this PDF")
but took a plain Helvetica one (30 Nov). This writes that kind of PDF from
docs/deck/deck.html with only the standard library: the built-in Helvetica fonts
(nothing embedded), WinAnsi text, A4 pages, one slide after another.

    python scripts/deck_text_pdf.py [deck.html] [out.pdf]
"""
import html.parser
import re
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCKS = {"h1", "h2", "p", "li", "tr", "div"}
SWAP = {"₹": "Rs ", "→": "->", "×": "x", "·": "-", "दस": "das (Hindi script)", " ": " "}


class Deck(html.parser.HTMLParser):
    """Collects (kind, text) lines per slide; kind is title, head, item or text."""

    def __init__(self):
        super().__init__()
        self.slides, self.buf, self.stack, self.skip = [], [], [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("style", "script"):
            self.skip += 1
        if tag == "section":
            self.slides.append([])
        if tag in BLOCKS or tag in ("td", "th", "br"):
            self.flush()
        if tag in ("td", "th") and self.buf == []:
            self.buf.append("")
        if tag == "img" and self.slides:
            self.slides[-1].append(("text", f"[Picture: {a.get('alt', '')}]"))
        self.stack.append((tag, a.get("class", "")))

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self.skip -= 1
        if tag in ("b", "span", "strong", "a", "code"):
            self.buf.append("\x00")  # a space only if a word follows
        if tag in ("td", "th"):
            self.buf.append(" | ")
            return self.stack.pop() if self.stack else None
        if tag in BLOCKS:
            self.flush(tag)
        while self.stack:
            if self.stack.pop()[0] == tag:
                break

    def handle_data(self, data):
        if not self.skip and self.slides:
            self.buf.append(data)

    def flush(self, tag=None):
        text = re.sub(r"\x00(?=\w)", " ", "".join(self.buf)).replace("\x00", "")
        text = " ".join(text.split()).strip(" |")
        self.buf = []
        if not text or not self.slides:
            return
        tags = [t for t, _ in self.stack]
        kind = "title" if "h1" in tags or tag == "h1" else "head" if "h2" in tags or tag == "h2" else (
            "item" if "li" in tags or tag == "li" else "text")
        self.slides[-1].append((kind, text))


def pdf_text(s):
    for a, b in SWAP.items():
        s = s.replace(a, b)
    s = s.encode("cp1252", "replace").decode("cp1252")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def layout(slides):
    """Pages as lists of (font, size, x, text)."""
    pages, page, y = [], [], 800
    style = {"title": ("F2", 15, 64), "head": ("F2", 12, 76), "item": ("F1", 11, 92), "text": ("F1", 11, 92)}

    def put(font, size, width, text, indent=0):
        nonlocal page, y
        for k, line in enumerate(textwrap.wrap(text, width) or [""]):
            if y < 60:
                pages.append(page)
                page, y = [], 800
            page.append((font, size, 56 + (indent if k else 0), y, line))
            y -= size + 4

    for n, slide in enumerate(slides, 1):
        if y < 200:
            pages.append(page)
            page, y = [], 800
        put("F2", 10, 100, f"Slide {n}")
        for kind, text in slide:
            font, size, width = style[kind]
            if kind in ("title", "head"):
                y -= 4
            put(font, size, width, ("- " if kind == "item" else "") + text, 10 if kind == "item" else 0)
        y -= 18
    pages.append(page)
    return [p for p in pages if p]


def write_pdf(pages, out):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for lines in pages:
        body = "".join(f"BT /{f} {s} Tf {x} {y} Td ({pdf_text(t)}) Tj ET\n" for f, s, x, y, t in lines)
        data = body.encode("cp1252")
        objs.append(f"<< /Length {len(data)} >>\nstream\n" + data.decode("cp1252") + "endstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {len(objs)} 0 R "
                    "/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>")
        kids.append(f"{len(objs)} 0 R")
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out_b, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out_b))
        out_b += f"{i} 0 obj\n{o}\nendobj\n".encode("cp1252")
    xref = len(out_b)
    out_b += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out_b += "".join(f"{o:010d} 00000 n \n" for o in offs).encode()
    out_b += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    Path(out).write_bytes(bytes(out_b))
    return len(kids)


def main(src=ROOT / "docs/deck/deck.html", out=ROOT / "docs/deck/Bol-ke-Order_Idea_Deck_text.pdf"):
    d = Deck()
    d.feed(Path(src).read_text(encoding="utf-8"))
    d.flush()
    n = write_pdf(layout(d.slides), out)
    print(f"{len(d.slides)} slides -> {n} pages: {out}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
