"""Minimal PDF writer (standard library only): A4 pages of left-aligned Helvetica text lines.

Used for the compliance calendar export and the clearly marked sample documents. Text is limited to the
WinAnsi range; other characters are replaced, so the output is always a valid PDF.
"""
from __future__ import annotations

PAGE_W, PAGE_H, MARGIN = 595, 842, 50
REPL = {"–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "₹": "Rs ", "…": "...", "÷": "/", "•": "-", "→": "->"}


def _esc(s: str) -> str:
    for a, b in REPL.items():
        s = s.replace(a, b)
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def wrap(text, width=95):
    out = []
    for para in str(text).split("\n"):
        line = ""
        for w in para.split(" "):
            if len(line) + len(w) + 1 > width and line:
                out.append(line)
                line = w
            else:
                line = (line + " " + w) if line else w
        out.append(line)
    return out


def render(lines) -> bytes:
    """lines: list of (text, size, bold) or plain strings."""
    norm = [(l, 10, False) if isinstance(l, str) else l for l in lines]
    pages, cur, y = [], [], PAGE_H - MARGIN
    for text, size, bold in norm:
        lead = size + 4
        if y - lead < MARGIN:
            pages.append(cur)
            cur, y = [], PAGE_H - MARGIN
        y -= lead
        cur.append((text, size, bold, y))
    pages.append(cur)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for i, pg in enumerate(pages):
        body = "".join(f"BT /{'F2' if b else 'F1'} {s} Tf {MARGIN} {yy} Td ({_esc(t)}) Tj ET\n" for t, s, b, yy in pg)
        body += f"BT /F1 8 Tf {MARGIN} 25 Td (Page {i + 1} of {len(pages)}) Tj ET\n"
        stream = body.encode("latin-1")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n" + stream.decode("latin-1") + "endstream")
        content_no = len(objs)
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                    f"/Contents {content_no} 0 R >>")
        kids.append(len(objs))
    objs[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for n, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
