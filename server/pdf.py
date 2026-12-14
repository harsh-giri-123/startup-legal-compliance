"""Minimal PDF writer (standard library only): A4 pages of left-aligned Helvetica text lines.

Used for the compliance calendar export and the clearly marked sample documents. Text is limited to the
WinAnsi range; other characters are replaced, so the output is always a valid PDF.
"""
from __future__ import annotations

PAGE_W, PAGE_H, MARGIN = 595, 842, 50
PAGE_BREAK = ("\f",)
REPL = {"–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"', "₹": "Rs ", "…": "...", "÷": "/", "•": "-", "→": "->", "\t": "  "}


# The Legally on Track symbol (src/brand/build_brand.py, 48-unit grid, y down), drawn as vector shapes in the
# top-right corner of every page with the name beside it. Frame: forest green; steps: primary green.
_FRAME = [(0, 0), (29, 0), (29, 13), (13, 13), (13, 29), (0, 29)]
_STEPS = [(35, 0), (48, 0), (48, 48), (0, 48), (0, 35), (19, 35), (19, 19), (35, 19)]
_NAME = "Legally on Track"
_NAME_W = 7892  # Helvetica-Bold advance widths of _NAME, in 1/1000 em


def _brand_mark(top=PAGE_H - 20, size=13.0, font=8.5) -> str:
    text_w = _NAME_W * font / 1000
    x0 = PAGE_W - MARGIN - text_w - 5 - size
    k = size / 48

    def poly(pts, rgb):
        ops = " ".join(f"{x0 + x * k:.2f} {top - y * k:.2f} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(pts))
        return f"{rgb} rg {ops} h f\n"
    return ("q\n" + poly(_FRAME, "0.024 0.239 0.204") + poly(_STEPS, "0.031 0.486 0.376")
            + f"0.078 0.145 0.122 rg BT /F2 {font} Tf {x0 + size + 5:.2f} {top - size / 2 - font * 0.36:.2f} Td ({_NAME}) Tj ET\nQ\n")


# The Legally on Track symbol (src/brand/build_brand.py, 48-unit grid, y down), drawn as vector shapes in the
# top-right corner of every page with the name beside it. Frame: forest green; steps: primary green.
_FRAME = [(0, 0), (29, 0), (29, 13), (13, 13), (13, 29), (0, 29)]
_STEPS = [(35, 0), (48, 0), (48, 48), (0, 48), (0, 35), (19, 35), (19, 19), (35, 19)]
_NAME = "Legally on Track"
_NAME_W = 7892  # Helvetica-Bold advance widths of _NAME, in 1/1000 em


def _brand_mark(top=PAGE_H - 20, size=13.0, font=8.5) -> str:
    text_w = _NAME_W * font / 1000
    x0 = PAGE_W - MARGIN - text_w - 5 - size
    k = size / 48

    def poly(pts, rgb):
        ops = " ".join(f"{x0 + x * k:.2f} {top - y * k:.2f} {'m' if i == 0 else 'l'}" for i, (x, y) in enumerate(pts))
        return f"{rgb} rg {ops} h f\n"
    return ("q\n" + poly(_FRAME, "0.024 0.239 0.204") + poly(_STEPS, "0.031 0.486 0.376")
            + f"0.078 0.145 0.122 rg BT /F2 {font} Tf {x0 + size + 5:.2f} {top - size / 2 - font * 0.36:.2f} Td ({_NAME}) Tj ET\nQ\n")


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


def render(lines, header=(), banner=None) -> bytes:
    """lines: list of (text, size, bold) or plain strings. header: lines repeated at the top of every page;
    banner: a warning printed at the top and bottom of every page (e.g. draft status)."""
    norm = [(l, 10, False) if isinstance(l, str) else l for l in lines]
    top = PAGE_H - MARGIN - (12 * len(header)) - (14 if banner else 0)
    pages, cur, y = [], [], top
    for item in norm:
        if item == PAGE_BREAK:
            if cur:
                pages.append(cur)
                cur, y = [], top
            continue
        text, size, bold = item[:3]
        align = item[3] if len(item) > 3 else None
        lead = size + 4
        if y - lead < MARGIN:
            pages.append(cur)
            cur, y = [], top
        y -= lead
        x = MARGIN
        if align in ("center", "right"):
            width = len(_esc(text)) * size * 0.5          # Helvetica: about half an em per character
            x = max(MARGIN, (PAGE_W - width) / 2 if align == "center" else PAGE_W - MARGIN - width)
        cur.append((text, size, bold, y, x))
    pages.append(cur)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for i, pg in enumerate(pages):
        body = "".join(f"BT /{'F2' if b else 'F1'} {s} Tf {xx:.1f} {yy} Td ({_esc(t)}) Tj ET\n" for t, s, b, yy, xx in pg)
        hy = PAGE_H - 30
        if banner:
            body += f"BT /F2 9 Tf {MARGIN} {hy} Td ({_esc(banner)}) Tj ET\n"
            hy -= 14
        for hl in header:
            body += f"BT /F1 8 Tf {MARGIN} {hy} Td ({_esc(hl)}) Tj ET\n"
            hy -= 12
        body += f"BT /F1 8 Tf {MARGIN} 25 Td (Page {i + 1} of {len(pages)}) Tj ET\n"
        body += _brand_mark()
        if banner:
            body += f"BT /F1 7 Tf {MARGIN} 14 Td ({_esc(banner)}) Tj ET\n"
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


def render_blocks(blocks, header=(), banner=None) -> bytes:
    """The DOCX block list (server/docx.py) as a PDF."""
    L = []
    for b in blocks:
        k = b[0]
        if k == "title":
            L += [(t, 14, True, "center") for t in wrap(b[1], 60)] + [("", 6, False)]
        elif k == "center":
            L += [(t, 10, False, "center") for t in wrap(b[1], 95)] + [("", 4, False)]
        elif k == "right":
            L += [(t, 10, False, "right") for t in wrap(b[1], 95)]
        elif k == "pagebreak":
            L.append(PAGE_BREAK)
        elif k == "subtitle":
            L += [(t, 9, False, "center") for t in wrap(b[1], 105)]
        elif k == "h":
            L += [("", 6, False)] + [(t, 11, True) for t in wrap(b[1], 85)]
        elif k == "p":
            L += [(t, 10, False) for t in wrap(b[1], 95)] + [("", 4, False)]
        elif k == "note":
            L += [("", 4, False)] + [(t, 8, True) for t in wrap(b[1], 115)] + [("", 4, False)]
        elif k == "pre":
            L += [(t, 9, False) for t in wrap(b[1], 105)]
        elif k in ("bullets", "numbered"):
            for i, t in enumerate(b[1], 1):
                w = wrap(t, 90)
                L += [((f"{i}. " if k == "numbered" else "- ") + w[0], 10, False)] + [("    " + x, 10, False) for x in w[1:]]
            L.append(("", 4, False))
        elif k == "table":
            L.append((" | ".join(str(h) for h in b[1]), 9, True))
            for r in b[2]:
                L += [(t, 9, False) for t in wrap(" | ".join("" if v is None else str(v) for v in r), 110)]
            L.append(("", 6, False))
        elif k == "sig":
            L += [("", 10, False), ("", 10, False)]
            for blk in b[1]:
                if not blk or not str(blk[0]).startswith("____"):
                    L.append(("____________________________", 10, False))
                L += [(t, 9, i == 0 or str(blk[0]).startswith("____") and i == 1) for i, t in enumerate(blk)] + [("", 8, False)]
        elif k == "space":
            L.append(("", 8, False))
    return render(L, header=header, banner=banner)
