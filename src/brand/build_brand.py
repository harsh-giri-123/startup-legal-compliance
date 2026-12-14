"""Legally on Track brand assets: the Cornerstone Track symbol, the wordmark lockups and the favicon set.

    python3 src/brand/build_brand.py     # writes site/branding/*, site/favicon/* and docs/brand/concepts.*

Everything is generated from the geometry below and from src/brand/wordmark.json (the wordmark already converted to
outlines), so the SVGs need no web font. PNG and ICO files are rendered with headless Chrome (the same binary the
browser tests use; override with CHROME=...) and Pillow. See docs/brand/README.md for the specification.
"""
from __future__ import annotations

import glob
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BRAND = os.path.join(ROOT, "site", "branding")
FAV = os.path.join(ROOT, "site", "favicon")
WM = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "wordmark.json")))

# ------------------------------------------------------------------ palette (unchanged brand colours)
FOREST, PRIMARY, SECONDARY, ACCENT, MINT, INK, WHITE, BLACK = (
    "#063D34", "#087C60", "#075447", "#35C98B", "#78E4B0", "#14251F", "#FFFFFF", "#000000")

# ------------------------------------------------------------------ the symbol
# A square (the company) divided by one continuous channel (the track) that rises in two equal steps from the
# left edge to the top edge. It leaves two interlocking parts: the "frame" in the top-left corner (governance:
# the board, the rules, the records) and the "steps" (the company's operations, moving up one obligation at a
# time). The channel is 1/8 of the side; the steps sit on a 3 x 3 grid and mirror across the top-left/bottom-right
# diagonal.
#
# MASTER: 48-unit grid, used for every size above 32 px.
# SMALL : a pixel-hinted 16-unit version (1 unit padding, 2-unit channel on whole pixels) used for favicon.svg,
#         favicon-16 and favicon-32 so the browser tab stays crisp.

def _poly(pts, r=0.0, rounded=()):
    out = []
    n = len(pts)
    for i, (x, y) in enumerate(pts):
        cmd = "M" if not out else "L"
        if r and i in rounded:
            (px, py), (nx, ny) = pts[i - 1], pts[(i + 1) % n]
            def toward(bx, by):
                L = ((bx - x) ** 2 + (by - y) ** 2) ** 0.5
                return x + (bx - x) * r / L, y + (by - y) * r / L
            a, b = toward(px, py), toward(nx, ny)
            out.append(f"{cmd}{a[0]:g} {a[1]:g}Q{x:g} {y:g} {b[0]:g} {b[1]:g}")
        else:
            out.append(f"{cmd}{x:g} {y:g}")
    return "".join(out) + "Z"


def symbol_paths(size=48, a=16, b=32, h=3, r=3, off=0):
    """(frame, steps) path data. a, b: the channel's centre lines; h: half the channel width; r: outer corner radius."""
    S = size
    frame = [(0, 0), (b - h, 0), (b - h, a - h), (a - h, a - h), (a - h, b - h), (0, b - h)]
    steps = [(b + h, 0), (S, 0), (S, S), (0, S), (0, b + h), (a + h, b + h), (a + h, a + h), (b + h, a + h)]
    sh = lambda pts: [(x + off, y + off) for x, y in pts]
    return _poly(sh(frame), r, {0}), _poly(sh(steps), r, {1, 2, 3})


MASTER = symbol_paths()                                   # viewBox 0 0 48 48
SMALL = symbol_paths(size=14, a=5, b=9, h=1, r=1, off=1)  # viewBox 0 0 16 16

# Colour schemes: (frame, steps, wordmark)
SCHEMES = {
    "primary":    (FOREST, PRIMARY, INK),     # default, light backgrounds
    "reverse":    (WHITE, ACCENT, WHITE),     # full colour on dark green / dark UI
    "white":      (WHITE, WHITE, WHITE),      # single colour, dark backgrounds
    "monochrome": (BLACK, BLACK, BLACK),      # single colour, print / black-and-white export
    "green":      (PRIMARY, PRIMARY, PRIMARY),  # single colour in brand green
}

# ------------------------------------------------------------------ lockups (units: symbol = 48)
SYM = 48
GAP = 14                       # symbol to wordmark
CAP = 0.58 * SYM               # wordmark cap height in the horizontal logo
C_EM = 24                      # compact: em size of each of the two lines


def _wm(d, scale, tx, ty, fill):
    return f'<path fill="{fill}" transform="translate({tx:g} {ty:g}) scale({scale:g})" d="{d}"/>'


def _sym(paths, fr, st, tx=0, ty=0, k=1.0):
    t = f' transform="translate({tx:g} {ty:g}) scale({k:g})"' if (tx or ty or k != 1) else ""
    return f'<g{t}><path fill="{fr}" d="{paths[0]}"/><path fill="{st}" d="{paths[1]}"/></g>'


def _svg(w, h, body, title, vb_x=0, vb_y=0):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb_x:g} {vb_y:g} {w:g} {h:g}" width="{w:g}" height="{h:g}" '
            f'role="img" aria-label="{title}"><title>{title}</title>{body}</svg>\n')


def horizontal(scheme):
    fr, st, tx = SCHEMES[scheme]
    k = CAP / WM["cap_height"]
    base = SYM / 2 + CAP / 2                      # cap height centred on the symbol
    w = SYM + GAP + WM["line"]["advance"] * k
    body = _sym(MASTER, fr, st) + _wm(WM["line"]["d"], k, SYM + GAP, base, tx)
    return _svg(round(w, 2), SYM, body, "Legally on Track")


def compact(scheme):
    fr, st, tx = SCHEMES[scheme]
    k = C_EM / WM["upm"]
    cap = WM["cap_height"] * k
    b1, b2 = cap, SYM                             # line 1 caps start at the top; line 2 sits on the symbol's base
    w = SYM + 12 + max(WM["line1"]["advance"], WM["line2"]["advance"]) * k
    body = (_sym(MASTER, fr, st) + _wm(WM["line1"]["d"], k, SYM + 12, b1, tx) + _wm(WM["line2"]["d"], k, SYM + 12, b2, tx))
    return _svg(round(w, 2), SYM, body, "Legally on Track")


def icon(scheme):
    fr, st, _ = SCHEMES[scheme]
    return _svg(48, 48, _sym(MASTER, fr, st), "Legally on Track")


def favicon_svg():
    # Hinted 16-unit geometry; light tabs get the brand greens, dark tabs the light greens.
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16">'
            f'<style>.f{{fill:{FOREST}}}.s{{fill:{PRIMARY}}}'
            f'@media (prefers-color-scheme:dark){{.f{{fill:{MINT}}}.s{{fill:{ACCENT}}}}}</style>'
            f'<path class="f" d="{SMALL[0]}"/><path class="s" d="{SMALL[1]}"/></svg>\n')


def tile(px, fr=WHITE, st=ACCENT, bg=FOREST, share=0.54):
    """Opaque square app icon (apple-touch-icon, PWA). The symbol fits Android's maskable safe zone."""
    s = px * share
    o = (px - s) / 2
    return _svg(px, px, f'<rect width="{px}" height="{px}" fill="{bg}"/>' + _sym(MASTER, fr, st, o, o, s / 48),
                "Legally on Track")


def small_png_svg(px, colour=PRIMARY):
    """Raster favicons: hinted geometry in one colour, which reads on both light and dark browser tabs."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="{px}" height="{px}">'
            f'<path fill="{colour}" d="{SMALL[0]}"/><path fill="{colour}" d="{SMALL[1]}"/></svg>')


# ------------------------------------------------------------------ rendering
def chrome():
    c = os.environ.get("CHROME") or next(iter(sorted(glob.glob(os.path.expanduser(
        "~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")))), None)
    if not c:
        sys.exit("Headless Chrome not found: set CHROME=/path/to/chrome")
    return c


def render(svg_text, w, h, out):
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "a.svg")
        open(src, "w").write(svg_text)
        page = os.path.join(tmp, "a.html")
        open(page, "w").write(f'<!doctype html><style>html,body{{margin:0;background:transparent}}img{{display:block}}</style>'
                              f'<img src="a.svg" width="{w}" height="{h}">')
        subprocess.run([chrome(), "--headless", "--hide-scrollbars", "--force-device-scale-factor=1",
                        f"--window-size={w},{h}", "--default-background-color=00000000",
                        f"--screenshot={out}", "file://" + page], check=True, capture_output=True, timeout=60)


def render_page(page, w, h, out):
    subprocess.run([chrome(), "--headless", "--hide-scrollbars", "--force-device-scale-factor=1", f"--window-size={w},{h}",
                    f"--screenshot={out}", "file://" + page], check=True, capture_output=True, timeout=60)


# ------------------------------------------------------------------ design exploration (docs/brand)
# The three interpretations of the corporate geometric direction that were compared before C was chosen.
def _concept_a():
    sq = lambda x, y, w: _poly([(x, y), (x + w, y), (x + w, y + w), (x, y + w)], 2.5, {0, 1, 2, 3})
    return [(sq(0, 4, 20), FOREST), (sq(0, 28, 20), FOREST), (sq(24, 28, 20), FOREST), (sq(28, 0, 20), ACCENT)]


def _concept_b(t=11, gap=4):
    fr = [(0, 0), (48 - t - gap, 0), (48 - t - gap, t), (t, t), (t, 48 - t - gap), (0, 48 - t - gap)]
    st = [(48, t + gap), (48, 48), (t + gap, 48), (t + gap, 48 - t), (48 - t, 48 - t), (48 - t, t + gap)]
    core = [(17, 17), (31, 17), (31, 31), (17, 31)]
    return [(_poly(fr, 3, {0}), FOREST), (_poly(st, 3, {1}), PRIMARY), (_poly(core), ACCENT)]


CONCEPTS = [
    ("A", "Module", _concept_a,
     "Four equal squares on a 2 × 2 grid with a 4-unit gutter. The top-right module is lifted 4 units and "
     "pushed 4 units right, out of line with the others.",
     "The company as a set of departments that fit together; one part moving ahead of the rest.",
     "Very easy to read and to reproduce; the lifted module hints at progress.",
     "Excellent: four blocks survive at 16 px.",
     ["Very simple", "Perfect at small sizes"],
     ["Four-square grids are already strongly associated with other technology brands",
      "Says “software”, not “governance”: nothing in it is about rules or accountability",
      "The lifted square looks like a misalignment at a glance"],
     (2, 5, 3, 5, 3, 2)),
    ("B", "Charter Frame", _concept_b,
     "Two identical L-shaped brackets, 11 units thick, rotated 180° against each other with a 4-unit opening "
     "at two corners. A 14-unit square sits at the centre.",
     "Governance (the brackets) holding the company (the core) — a structure that protects what is inside.",
     "The most literal expression of “corporate governance”; calm and institutional.",
     "Fair: the core shrinks to about 4 px and the two openings close up at 16 px.",
     ["Clear governance story", "Balanced, symmetrical, stable"],
     ["Bracket-and-core marks are common in consulting and fintech identities",
      "Three parts and two gaps lose definition at favicon size",
      "Static: no sense of forward movement"],
     (3, 4, 3, 3, 5, 4)),
    ("C", "Cornerstone Track", lambda: [(MASTER[0], FOREST), (MASTER[1], PRIMARY)],
     "A 48-unit square on a 3 × 3 grid, divided by one channel (6 units, 1/8 of the side) that rises in two equal "
     "steps from the left edge to the top edge. The cut is symmetrical about the top-left/bottom-right diagonal.",
     "The square is the company. The channel is the track: one continuous path through the organisation that "
     "climbs step by step. It leaves two interlocking parts: the frame in the top-left corner (governance — "
     "board, rules, records) and the steps (operations moving forward one obligation at a time).",
     "It carries the product name (“on Track”) and the product promise (step-by-step progress inside a firm "
     "structure) in one shape, without any legal or security clichés. A cornerstone is also the oldest "
     "architectural symbol of a well-founded organisation.",
     "Excellent: two solid shapes and one 2 px channel, hinted to whole pixels at 16 × 16.",
     ["Ownable shape that is not used by other brands in the category", "Reads at 16 px",
      "Progress without a growth-chart look", "Works in one colour"],
     ["The steps can read as a staircase icon if shown very small without the name",
      "Needs the hinted small version to stay crisp below 24 px (provided)"],
     (5, 4, 5, 5, 4, 5)),
]
CRITERIA = ("Distinctiveness", "Simplicity", "Memorability", "Scalability", "Fit for compliance", "Long-term potential")


def _inline(parts, px, vb="0 0 48 48", one=None):
    return (f'<svg viewBox="{vb}" width="{px}" height="{px}" aria-hidden="true">'
            + "".join(f'<path fill="{one or c}" d="{d}"/>' for d, c in parts) + "</svg>")


def concept_sheet():
    out = os.path.join(ROOT, "docs", "brand")
    os.makedirs(os.path.join(out, "concepts"), exist_ok=True)
    cards, rows = [], []
    for key, name, fn, cons, meaning, why, fav, pros, cons_, score in CONCEPTS:
        parts = fn()
        open(os.path.join(out, "concepts", f"concept-{key.lower()}.svg"), "w").write(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" width="48" height="48">'
            + "".join(f'<path fill="{c}" d="{d}"/>' for d, c in parts) + "</svg>\n")
        chosen = key == "C"
        ramp = "".join(_inline(parts, px) for px in (48, 32, 16))
        dark = "".join(_inline(parts, px, one=WHITE) for px in (32, 16))
        cards.append(f'''<article class="c{' pick' if chosen else ''}">
<header><span class="k">{key}</span><h2>{name}</h2>{'<span class="tag">Selected</span>' if chosen else ''}</header>
<div class="art"><div class="big">{_inline(parts, 150)}</div><div class="ramp"><div>{ramp}</div><div class="dk">{dark}</div></div></div>
<dl><dt>Construction</dt><dd>{cons}</dd><dt>Meaning</dt><dd>{meaning}</dd><dt>Why it suits Legally on Track</dt><dd>{why}</dd>
<dt>As a favicon</dt><dd>{fav}</dd></dl>
<div class="pc"><div><h3>Strengths</h3><ul>{''.join(f'<li>{p}</li>' for p in pros)}</ul></div>
<div><h3>Weaknesses</h3><ul>{''.join(f'<li>{p}</li>' for p in cons_)}</ul></div></div></article>''')
        rows.append(f'<tr{" class=pick" if chosen else ""}><th>{key} · {name}</th>' + "".join(f"<td>{s}</td>" for s in score)
                    + f"<td><b>{sum(score)}</b></td></tr>")
    lock = lambda f: open(os.path.join(BRAND, f)).read().split("<title>Legally on Track</title>")[1].rsplit("</svg>", 1)[0]
    def svgf(f, h):
        t = open(os.path.join(BRAND, f)).read()
        w, hh = float(t.split('width="')[1].split('"')[0]), float(t.split('height="')[1].split('"')[0])
        return f'<svg viewBox="0 0 {w:g} {hh:g}" height="{h}" width="{w * h / hh:.1f}" aria-label="Legally on Track">{lock(f)}</svg>'
    small = (f'<svg viewBox="0 0 16 16" width="128" height="128" shape-rendering="crispEdges">'
             f'<path fill="{FOREST}" d="{SMALL[0]}"/><path fill="{PRIMARY}" d="{SMALL[1]}"/></svg>')
    html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Legally on Track: logo concepts</title><style>
:root{{--f:{FOREST};--p:{PRIMARY};--a:{ACCENT};--m:{MINT};--i:{INK};--mu:#5B6B65;--ln:#DCE5E1}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--i);background:#F6F8F7}}
.w{{max-width:1240px;margin:0 auto;padding:48px 32px 64px}}h1{{font-size:34px;letter-spacing:-.02em;margin:0 0 6px}}
.lede{{color:var(--mu);max-width:78ch;margin:0 0 32px}}.g{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:20px}}
.c{{background:#fff;border:1px solid var(--ln);border-radius:16px;padding:22px;display:flex;flex-direction:column;gap:14px}}
.c.pick{{border:2px solid var(--p);box-shadow:0 10px 30px -18px rgba(8,124,96,.6)}}
.c header{{display:flex;align-items:center;gap:10px}}.c h2{{font-size:19px;margin:0}}.k{{width:28px;height:28px;border-radius:8px;background:var(--i);color:#fff;display:grid;place-items:center;font-weight:700;font-size:14px}}
.tag{{margin-left:auto;background:#E3F6EE;color:var(--p);font-weight:600;font-size:12px;padding:3px 10px;border-radius:99px}}
.art{{display:grid;grid-template-columns:auto 1fr;gap:18px;align-items:center}}.big{{padding:10px}}
.ramp>div{{display:flex;gap:14px;align-items:flex-end;padding:12px;border-radius:10px}}.ramp .dk{{background:var(--f);margin-top:8px}}
dl{{margin:0}}dt{{font-weight:600;font-size:13px;margin-top:10px}}dd{{margin:2px 0 0;color:#33443E;font-size:14px}}
.pc{{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:auto}}.pc h3{{font-size:13px;margin:0 0 4px}}.pc ul{{margin:0;padding-left:18px;font-size:13.5px;color:#33443E}}
h2.s{{font-size:24px;margin:48px 0 6px;letter-spacing:-.01em}}table{{border-collapse:collapse;width:100%;background:#fff;border:1px solid var(--ln);border-radius:12px;overflow:hidden;font-size:14px}}
th,td{{padding:10px 12px;border-bottom:1px solid var(--ln);text-align:center}}th:first-child{{text-align:left}}thead th{{background:#EEF3F1;font-size:12.5px}}tr.pick{{background:#EAF7F1;font-weight:600}}
.lk{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:14px}}.p{{border-radius:14px;padding:30px;display:flex;flex-wrap:wrap;gap:28px;align-items:center;border:1px solid var(--ln)}}
.p small{{display:block;width:100%;font-size:12px;opacity:.7}}.wt{{background:#fff}}.dkp{{background:var(--f);color:#fff}}.nb{{background:#16171A;color:#ccc}}
ol.r{{max-width:86ch;color:#33443E}}@media(max-width:1000px){{.g,.lk{{grid-template-columns:1fr}}}}
</style></head><body><div class="w">
<h1>Legally on Track: logo concepts</h1>
<p class="lede">Three interpretations of the corporate geometric direction: same palette, same grid (48 units), same rules: no legal, security or document imagery. Each is shown large, at 48, 32 and 16 px, and in white on forest green.</p>
<div class="g">{''.join(cards)}</div>
<h2 class="s">Comparison</h2><p class="lede">Scored 1–5 against the selection criteria.</p>
<table><thead><tr><th>Concept</th>{''.join(f'<th>{c}</th>' for c in CRITERIA)}<th>Total / 30</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
<h2 class="s">Selected: C · Cornerstone Track, refined</h2>
<ol class="r"><li>Two-tone by default: the governance frame in forest green, the steps in primary green. Single-colour versions in green, white and black.</li>
<li>Outer corners rounded to 3 units (1/16 of the side) to sit with modern SaaS UI; the channel's inside corners stay sharp.</li>
<li>A separate pixel-hinted 16-unit drawing for favicons: 1 px padding, a 2 px channel on whole pixels, so nothing blurs at 16 × 16.</li>
<li>Wordmark in Plus Jakarta Sans SemiBold, letter-spacing −1.2%, converted to outlines. Cap height is 58% of the symbol; gap is 14/48 of the symbol.</li></ol>
<div class="lk">
<div class="p wt"><small>Primary horizontal</small>{svgf("logo-primary.svg", 56)}</div>
<div class="p dkp"><small>White, on forest green</small>{svgf("logo-white.svg", 56)}</div>
<div class="p wt"><small>Compact · icon · monochrome</small>{svgf("logo-compact.svg", 48)}{svgf("logo-icon.svg", 48)}{svgf("logo-monochrome.svg", 30)}</div>
<div class="p nb"><small>Reverse (dark UI) · 16 px favicon, enlarged 8×</small>{svgf("logo-reverse.svg", 34)}{small}</div>
</div></div></body></html>
'''
    page = os.path.join(out, "concepts.html")
    open(page, "w").write(html)
    render_page(page, 1300, 2330, os.path.join(out, "concepts.png"))


def main():
    from PIL import Image
    os.makedirs(BRAND, exist_ok=True)
    os.makedirs(FAV, exist_ok=True)
    files = {
        "logo-primary.svg": horizontal("primary"),
        "logo-reverse.svg": horizontal("reverse"),
        "logo-white.svg": horizontal("white"),
        "logo-monochrome.svg": horizontal("monochrome"),
        "logo-compact.svg": compact("primary"),
        "logo-compact-reverse.svg": compact("reverse"),
        "logo-compact-white.svg": compact("white"),
        "logo-icon.svg": icon("primary"),
        "logo-icon-reverse.svg": icon("reverse"),
        "logo-icon-green.svg": icon("green"),
        "logo-icon-white.svg": icon("white"),
        "logo-icon-black.svg": icon("monochrome"),
    }
    for name, text in files.items():
        open(os.path.join(BRAND, name), "w").write(text)
    open(os.path.join(FAV, "favicon.svg"), "w").write(favicon_svg())

    # Raster logos for document templates (transparent background).
    for name in ("logo-primary", "logo-monochrome", "logo-white"):
        svg = files[name + ".svg"]
        w = float(svg.split('width="')[1].split('"')[0])
        H = 192
        render(svg, round(w * H / SYM), H, os.path.join(BRAND, name + ".png"))

    # Favicons.
    for px in (16, 32, 48):
        render(small_png_svg(px), px, px, os.path.join(FAV, f"favicon-{px}x{px}.png"))
    for px, name in ((180, "apple-touch-icon.png"), (192, "icon-192.png"), (512, "icon-512.png")):
        render(tile(px), px, px, os.path.join(FAV, name))
    imgs = [Image.open(os.path.join(FAV, f"favicon-{px}x{px}.png")).convert("RGBA") for px in (16, 32, 48)]
    imgs[2].save(os.path.join(FAV, "favicon.ico"), sizes=[(16, 16), (32, 32), (48, 48)], append_images=imgs[:2])
    os.remove(os.path.join(FAV, "favicon-48x48.png"))
    json.dump({"name": "Legally on Track", "short_name": "On Track", "start_url": "/", "display": "standalone",
               "background_color": "#FFFFFF", "theme_color": FOREST,
               "icons": [{"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
                         {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}]},
              open(os.path.join(FAV, "site.webmanifest"), "w"), indent=1)
    concept_sheet()
    print("wrote", len(files) + 3, "files to site/branding and 7 to site/favicon; docs/brand/concepts.html and .png")


if __name__ == "__main__":
    main()
