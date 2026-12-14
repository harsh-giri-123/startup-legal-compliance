"""DocumentRenderingService: one renderer for every template.

Every template version is stored as a DOCX file. Built-in templates are written in a small line-based markup that is
compiled to DOCX once (compile_markup); uploaded templates are used as they are. Rendering works inside the Word XML,
so the template's own formatting (fonts, tables, headers, footers, page numbers, images, page breaks) is preserved and
the output remains an editable DOCX:

  * a paragraph (or table row) that contains only {{#if …}}, {{else}}, {{/if}}, {{#each …}} or {{/each}} opens or closes a
    section that covers whole paragraphs / rows; tags inside a paragraph work on the text of that paragraph;
  * a placeholder split across differently formatted runs (as Word often stores it) takes the formatting of its first run;
  * paragraphs that held only placeholders and render empty are removed (an absent optional section leaves no gap);
  * any placeholder left unfilled (e.g. inside a text box or hyperlink) stops generation instead of shipping "{{…}}".

The PDF and the in-app preview are produced from the rendered DOCX itself (extract_blocks), so all three show the same
validated content. Uploaded files are inspected first (inspect_docx): no macros, ActiveX, embedded objects, external
links, alternative content chunks or DTDs, and bounded size.
"""
from __future__ import annotations

import copy
import io
import re
import threading
import zipfile
import xml.etree.ElementTree as ET

from . import docgen_lang as L
from . import docx as DX

WNS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
RNS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_LOCK = threading.Lock()                     # ElementTree's prefix registry is process-wide
MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED = 40 * 1024 * 1024
MAX_ENTRIES = 400
FIXED_TIME = (2020, 1, 1, 0, 0, 0)          # deterministic packages: the same inputs give the same bytes
CONTROL = re.compile(r"^\{\{\s*(#(?:if|unless|each)\b[^}]*|else|/(?:if|unless|each))\s*\}\}$")
HARMLESS_INLINE = {"bookmarkStart", "bookmarkEnd", "proofErr", "lastRenderedPageBreak", "permStart", "permEnd"}


def w(tag):
    return f"{{{WNS}}}{tag}"


class RenderError(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


# ---------------------------------------------------------------- package safety
def inspect_docx(data):
    """Returns a list of plain-language problems; empty means the file is a plain Word document we can use."""
    p = []
    if not data:
        return ["The file is empty."]
    if len(data) > MAX_TEMPLATE_BYTES:
        return ["Templates can be up to 5 MB."]
    if not data.startswith(b"PK\x03\x04"):
        return ["This is not a Word (.docx) file."]
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        return ["The Word file is damaged and cannot be opened."]
    with z:
        infos = z.infolist()
        names = {i.filename for i in infos}
        if len(infos) > MAX_ENTRIES:
            p.append("The file has too many parts to be a normal Word document.")
        if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED:
            p.append("The file expands to more than 40 MB; it cannot be used as a template.")
        if "[Content_Types].xml" not in names or "word/document.xml" not in names:
            return p + ["This is not a Word (.docx) document."]
        if p:
            return p
        for n in names:
            low = n.lower()
            if n.startswith("/") or ".." in n.split("/"):
                p.append("The file contains an unsafe path.")
            if low.endswith("vbaproject.bin") or "vbadata" in low:
                p.append("The file contains macros. Save it as a plain Word document (.docx), not .docm, and upload again.")
            elif "activex" in low:
                p.append("The file contains ActiveX controls, which are not allowed in templates.")
            elif low.startswith("word/embeddings/"):
                p.append("The file contains embedded objects (for example a spreadsheet or another file). Remove them and upload again.")
        ct = z.read("[Content_Types].xml").decode("utf-8", "replace")
        if "macroEnabled" in ct or "vbaProject" in ct:
            p.append("The file is a macro-enabled document. Save it as a plain Word document (.docx).")
        if "template.main" in ct:
            p.append("This is a Word template (.dotx). Open it in Word and save it as a document (.docx).")
        for n in names:
            if n.endswith(".xml") or n.endswith(".rels"):
                raw = z.read(n)
                if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                    p.append("The file contains a document type declaration, which is not allowed.")
                    break
                if n.endswith(".rels"):
                    for m in re.finditer(rb"<Relationship\b[^>]*>", raw):
                        tag = m.group(0)
                        if b'TargetMode="External"' in tag and b"/hyperlink" not in tag:
                            p.append("The file links to external content (for example a remote image or template). Embed or remove it.")
                        if re.search(rb'Type="[^"]*/(aFChunk|oleObject|package|attachedTemplate)"', tag):
                            p.append("The file contains embedded content that is not allowed in templates.")
        try:
            _load(z.read("word/document.xml"))
        except ET.ParseError:
            p.append("The document text could not be read.")
    return sorted(set(p))


# ---------------------------------------------------------------- XML parts
def _load(xml_bytes):
    text = xml_bytes.decode("utf-8")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ET.ParseError("DTD not allowed")
    for pfx, uri in re.findall(r'xmlns:([A-Za-z_][\w.\-]*)="([^"]*)"', text):
        if not re.match(r"ns\d+$", pfx):
            try:
                ET.register_namespace(pfx, uri)
            except ValueError:
                pass
    root = ET.fromstring(xml_bytes)
    m = re.search(r"<(?![?!])[^>]+>", text)
    return root, m.group(0)


def _dump(root, start_tag):
    s = ET.tostring(root, encoding="unicode")
    s = re.sub(r"^<[^>]+?>", lambda _: start_tag, s, count=1)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + s).encode("utf-8")


def _content_parts(z):
    return ["word/document.xml"] + sorted(n for n in z.namelist() if re.match(r"word/(header|footer|footnotes|endnotes)\d*\.xml$", n))


# ---------------------------------------------------------------- compile (structure)
def _atoms(p):
    atoms = []
    for ch in list(p):
        if ch.tag == w("pPr"):
            continue
        if ch.tag == w("r"):
            rpr = ch.find(w("rPr"))
            for sub in ch:
                if sub.tag == w("rPr"):
                    continue
                if sub.tag == w("t"):
                    atoms.append({"kind": "text", "rpr": rpr, "text": sub.text or ""})
                else:
                    r = ET.Element(w("r"))
                    if rpr is not None:
                        r.append(copy.deepcopy(rpr))
                    r.append(copy.deepcopy(sub))
                    atoms.append({"kind": "opaque", "el": r, "content": sub.tag not in (w("lastRenderedPageBreak"),)})
        else:
            local = ch.tag.split("}")[-1]
            atoms.append({"kind": "opaque", "el": ch, "content": local not in HARMLESS_INLINE})
    return atoms


def _ptext(atoms):
    return "".join(a["text"] for a in atoms if a["kind"] == "text")


def _ptokens(atoms, problems):
    s, spans = "", []
    for i, a in enumerate(atoms):
        if a["kind"] == "text":
            spans.append((len(s), len(s) + len(a["text"]), i))
            s += a["text"]
        else:
            spans.append((len(s), len(s), i))
    tags = [(m.start(), m.end(), m.group(1).strip()) for m in L.TAG.finditer(s)]
    toks, c, ti, emitted = [], 0, 0, set()
    for a0, b0, i in spans:
        a = atoms[i]
        if a["kind"] == "opaque":
            if any(t0 < a0 < t1 for t0, t1, _ in tags):
                if not a["content"]:
                    continue                          # spell-check / bookmark markers Word puts inside a word
                problems.append("A placeholder is interrupted by a tab, line break, image or field. Retype it as plain text.")
            n = L.Node("elem", "inline", a["el"])
            toks.append(("elem", n, None))
            continue
        c = max(c, a0)
        while c < b0:
            while ti < len(tags) and tags[ti][1] <= c:
                ti += 1
            if ti < len(tags) and tags[ti][0] <= c:
                if ti not in emitted:
                    toks.append(("tag", tags[ti][2], i))
                    emitted.add(ti)
                c = tags[ti][1]
                continue
            nxt = min(b0, tags[ti][0]) if ti < len(tags) else b0
            piece = s[c:nxt]
            if "{{" in piece or "}}" in piece:
                problems.append(f"Unbalanced braces near “{piece.strip()[:40]}”: every placeholder needs both {{{{ and }}}}.")
            toks.append(("text", piece, i))
            c = nxt
    return toks, bool(tags)


def _compile_p(p, problems):
    atoms = _atoms(p)
    toks, has = _ptokens(atoms, problems)
    tree, pr = L.build(toks)
    problems += pr
    n = L.Node("elem", "p", {"el": p, "atoms": atoms, "has_tags": has})
    n.children = tree
    return n


def _row_text(tr):
    return "".join(t.text or "" for t in tr.iter(w("t")))


def _compile_container(elems, problems):
    toks = []
    for el in elems:
        if el.tag == w("p"):
            atoms = _atoms(el)
            txt = _ptext(atoms).strip()
            if CONTROL.match(txt) and not any(a["kind"] == "opaque" and a["content"] for a in atoms):
                toks.append(("tag", CONTROL.match(txt).group(1).strip(), None))
                continue
            toks.append(("elem", _compile_p(el, problems), None))
        elif el.tag == w("tbl"):
            n = L.Node("elem", "tbl", {"el": el})
            rtoks = []
            for tr in el.findall(w("tr")):
                txt = _row_text(tr).strip()
                if CONTROL.match(txt):
                    rtoks.append(("tag", CONTROL.match(txt).group(1).strip(), None))
                    continue
                rn = L.Node("elem", "tr", {"el": tr})
                for tc in tr.findall(w("tc")):
                    cn = L.Node("elem", "tc", {"el": tc})
                    cn.children = _compile_container([x for x in tc if x.tag != w("tcPr")], problems)
                    rn.children.append(cn)
                rtoks.append(("elem", rn, None))
            tree, pr = L.build(rtoks)
            problems += pr
            n.children = tree
            toks.append(("elem", n, None))
        else:
            n = L.Node("elem", "opaque", {"el": el})
            for p in el.iter(w("p")):          # paragraphs inside content controls / text boxes: inline placeholders only
                n.children.append(_compile_p(p, problems))
            toks.append(("elem", n, None))
    tree, pr = L.build(toks)
    problems += [x.replace("must be inside", "must be on its own line inside") if "{{else}}" in x else x for x in pr]
    return tree


def compile_docx(data):
    """Parses every content part. Returns ({part: (root, start_tag, tree)}, problems)."""
    problems, parts = [], {}
    with _LOCK, zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in _content_parts(z):
            root, start = _load(z.read(name))
            container = root.find(w("body")) if root.tag == w("document") else root
            if container is None:
                continue
            pr = []
            tree = _compile_container(list(container), pr)
            problems += [f"{_part_label(name)}: {x}" if name != "word/document.xml" else x for x in pr]
            parts[name] = (root, start, tree)
    return parts, sorted(set(problems), key=problems.index)


def _part_label(name):
    return "Header" if "header" in name else "Footer" if "footer" in name else "Notes"


def template_tree(data):
    """One tree over all parts (for validation against the field catalogue)."""
    parts, problems = compile_docx(data)
    tree = []
    for _, (_, _, t) in parts.items():
        tree += t
    return tree, problems


def template_text(data):
    """Plain text of the template (for search and for showing reviewers what changed between versions)."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in _content_parts(z):
            root, _ = _load(z.read(name))
            for p in root.iter(w("p")):
                out.append("".join(t.text or "" for t in p.iter(w("t"))))
    return "\n".join(out)


# ---------------------------------------------------------------- render
def _new_run(rpr, text):
    r = ET.Element(w("r"))
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    for i, line in enumerate(text.split("\n")):
        if i:
            ET.SubElement(r, w("br"))
        if line:
            t = ET.SubElement(r, w("t"))
            t.text = line
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return r


def _render_p(n, scopes, prefix, ctx):
    meta = n.meta
    p = ET.Element(w("p"), meta["el"].attrib)
    ppr = meta["el"].find(w("pPr"))
    if ppr is not None:
        p.append(copy.deepcopy(ppr))
    out = L.render_nodes(n.children, scopes, prefix, ctx["settings"], ctx["on_value"])
    content, cur_i, buf = False, None, []

    def flush():
        nonlocal content
        if cur_i is not None and buf:
            txt = "".join(buf)
            if txt:
                p.append(_new_run(meta["atoms"][cur_i]["rpr"], txt))
                content = content or bool(txt.strip())

    for m, txt in out:
        if isinstance(m, tuple) and m and m[0] == "elem":
            flush()
            cur_i, buf = None, []
            el = copy.deepcopy(m[1].meta)
            _render_nested(el, scopes, prefix, ctx)
            p.append(el)
            local = m[1].meta.tag.split("}")[-1]
            if local not in HARMLESS_INLINE:
                content = True
            continue
        if m != cur_i:
            flush()
            cur_i, buf = m, []
        buf.append(txt)
    flush()
    if meta["has_tags"] and not content:
        return None                                  # held only placeholders that rendered empty: leave no blank line
    return p


def _render_nested(el, scopes, prefix, ctx):
    """Inline placeholders inside text boxes / content controls / hyperlinks copied as a whole."""
    for p in list(el.iter(w("p"))):
        pr = []
        n = _compile_p(p, pr)
        if pr or not n.meta["has_tags"]:
            continue
        new = _render_p(n, scopes, prefix, ctx)
        for ch in list(p):
            p.remove(ch)
        for ch in list(new if new is not None else []):
            p.append(ch)


def _render_block(nodes, scopes, prefix, ctx):
    out = []
    for n in nodes:
        if n.kind in ("if", "unless"):
            out += _render_block(L.branch(n, scopes), scopes, prefix, ctx)
        elif n.kind == "each":
            for sc, pre in L.each_scopes(n, scopes, prefix):
                out += _render_block(n.children, sc, pre, ctx)
        elif n.kind == "elem":
            typ, meta = n.value, n.meta
            if typ == "p":
                p = _render_p(n, scopes, prefix, ctx)
                if p is not None:
                    out.append(p)
            elif typ == "tbl":
                t = ET.Element(w("tbl"), meta["el"].attrib)
                for ch in meta["el"]:
                    if ch.tag != w("tr"):
                        t.append(copy.deepcopy(ch))
                rows = _render_block(n.children, scopes, prefix, ctx)
                if rows:
                    for r in rows:
                        t.append(r)
                    out.append(t)
            elif typ == "tr":
                tr = ET.Element(w("tr"), meta["el"].attrib)
                for ch in meta["el"]:
                    if ch.tag != w("tc"):
                        tr.append(copy.deepcopy(ch))
                for cn in n.children:
                    tc = ET.Element(w("tc"), cn.meta["el"].attrib)
                    tcpr = cn.meta["el"].find(w("tcPr"))
                    if tcpr is not None:
                        tc.append(copy.deepcopy(tcpr))
                    inner = _render_block(cn.children, scopes, prefix, ctx)
                    for x in inner:
                        tc.append(x)
                    if not any(x.tag == w("p") for x in inner):
                        tc.append(ET.Element(w("p")))     # a cell must end with a paragraph
                    tr.append(tc)
                out.append(tr)
            elif typ == "opaque":
                el = copy.deepcopy(meta["el"])
                _render_nested(el, scopes, prefix, ctx)
                out.append(el)
    return out


def _banner_p(text, size=9):
    return ET.fromstring(f'<w:p xmlns:w="{WNS}"><w:pPr><w:jc w:val="center"/><w:spacing w:after="80"/></w:pPr>'
                         f'<w:r><w:rPr><w:b/><w:color w:val="B00020"/><w:sz w:val="{size * 2}"/></w:rPr>'
                         f'<w:t xml:space="preserve">{DX._x(text)}</w:t></w:r></w:p>')


def render_docx(template_bytes, context, catalogue, settings=None, banners=(), on_value=None, title=None):
    """Fills the template. banners: lines added at the top of the document and of every header (draft / sample status).
    Returns the DOCX bytes. Raises RenderError when the output would still contain placeholders."""
    ctx = {"settings": settings or {}, "on_value": on_value}
    scopes = [(context, catalogue)]
    with _LOCK:
        zin = zipfile.ZipFile(io.BytesIO(template_bytes))
        parts = _content_parts(zin)
        rendered, leftovers = {}, []
        for name in parts:
            root, start = _load(zin.read(name))
            container = root.find(w("body")) if root.tag == w("document") else root
            if container is None:
                continue
            pr = []
            tree = _compile_container(list(container), pr)
            if pr:
                raise RenderError(pr)
            new = _render_block(tree, scopes, "", ctx)
            for ch in list(container):
                container.remove(ch)
            if name == "word/document.xml":
                for i, b in enumerate(banners):
                    container.append(_banner_p(b, 10))
            elif "header" in name:
                for b in banners[:1]:
                    container.append(_banner_p(b, 8))
            for x in new:
                container.append(x)
            if root.tag == w("document"):
                if container.find(w("sectPr")) is None and not any(x.tag == w("p") for x in container):
                    container.append(ET.Element(w("p")))
            elif not any(x.tag in (w("p"), w("tbl")) for x in container):
                container.append(ET.Element(w("p")))
            for t in root.iter(w("t")):
                if t.text and ("{{" in t.text or "}}" in t.text):
                    leftovers.append(t.text.strip()[:60])
            rendered[name] = _dump(root, start)
        if leftovers:
            raise RenderError([f"Some placeholders could not be filled (they may be inside a hyperlink or field): {', '.join(sorted(set(leftovers))[:5])}"])
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for info in zin.infolist():
                data = rendered.get(info.filename)
                if data is None:
                    data = zin.read(info.filename)
                    if info.filename == "docProps/core.xml" and title:
                        data = re.sub(rb"<dc:title>.*?</dc:title>", f"<dc:title>{DX._x(title)}</dc:title>".encode(), data)
                zi = zipfile.ZipInfo(info.filename, FIXED_TIME)
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.external_attr = 0o600 << 16
                zout.writestr(zi, data)
        zin.close()
    return out.getvalue()


# ---------------------------------------------------------------- read back (PDF and preview)
def _rpr_flags(r):
    rpr = r.find(w("rPr"))
    if rpr is None:
        return False, False, None
    sz = rpr.find(w("sz"))
    b = rpr.find(w("b"))
    i = rpr.find(w("i"))
    return (b is not None and b.get(w("val"), "1") not in ("0", "false")), (i is not None and i.get(w("val"), "1") not in ("0", "false")), \
        (int(sz.get(w("val"))) // 2 if sz is not None and (sz.get(w("val")) or "").isdigit() else None)


def _para(p):
    txt, bold_all, any_text, italic, size, brk = [], True, False, False, None, False
    for r in p.iter(w("r")):
        b, i, sz = _rpr_flags(r)
        for ch in r:
            if ch.tag == w("t"):
                txt.append(ch.text or "")
                if (ch.text or "").strip():
                    any_text = True
                    bold_all = bold_all and b
                    italic = italic or i
                    size = max(size or 0, sz or 0) or None
            elif ch.tag == w("tab"):
                txt.append("\t")
            elif ch.tag == w("br"):
                if ch.get(w("type")) == "page":
                    brk = True
                else:
                    txt.append("\n")
            elif ch.tag == w("instrText") and "PAGE" in (ch.text or ""):
                pass
    ppr = p.find(w("pPr"))
    style = jc = None
    shaded = numbered = False
    if ppr is not None:
        st = ppr.find(w("pStyle"))
        style = st.get(w("val")) if st is not None else None
        j = ppr.find(w("jc"))
        jc = j.get(w("val")) if j is not None else None
        shaded = ppr.find(w("shd")) is not None
        numbered = ppr.find(w("numPr")) is not None
        brk = brk or ppr.find(w("pageBreakBefore")) is not None
    return {"text": "".join(txt), "bold": bold_all and any_text, "italic": italic, "size": size, "style": style or "", "jc": jc,
            "shaded": shaded, "numbered": numbered, "page_break": brk}


def _classify(d):
    t, st = d["text"], d["style"].lower()
    if not t.strip():
        return ("space",)
    if st == "title" or (d["jc"] == "center" and d["bold"] and (d["size"] or 11) >= 13):
        return ("title", t)
    if st.startswith("heading") or (d["bold"] and len(t) < 160 and d["jc"] != "center"):
        return ("h", t)
    if d["italic"] and d["shaded"]:
        return ("note", t)
    if d["jc"] == "center":
        return ("center", t)
    if d["jc"] == "right":
        return ("right", t)
    if d["numbered"]:
        return ("p", "• " + t)
    return ("p", t)


def _bordered(tbl):
    pr = tbl.find(w("tblPr"))
    if pr is None:
        return False
    if pr.find(w("tblStyle")) is not None and "grid" in (pr.find(w("tblStyle")).get(w("val")) or "").lower():
        return True
    b = pr.find(w("tblBorders"))
    return b is not None and any((x.get(w("val")) or "none") not in ("none", "nil") for x in b)


def extract_blocks(docx_bytes, banners=()):
    """Rendered DOCX → (blocks, header lines). The same block list drives the PDF and the preview.
    Banner lines added by the engine are left out (the PDF prints them on every page itself)."""
    with _LOCK, zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        root, _ = _load(z.read("word/document.xml"))
        header = []
        for n in sorted(x for x in z.namelist() if re.match(r"word/header\d*\.xml$", x))[:1]:
            hr, _ = _load(z.read(n))
            header = [d["text"] for d in (_para(p) for p in hr.iter(w("p"))) if d["text"].strip() and d["text"] not in banners]
    body = root.find(w("body"))
    blocks = []
    for el in body:
        if el.tag == w("p"):
            d = _para(el)
            if d["page_break"]:
                blocks.append(("pagebreak",))
            if d["text"] in banners:
                continue
            blocks.append(_classify(d))
        elif el.tag == w("tbl"):
            rows = []
            for tr in el.findall(w("tr")):
                rows.append(["\n".join(_para(p)["text"] for p in tc.findall(w("p"))).strip() for tc in tr.findall(w("tc"))])
            if not rows:
                continue
            if _bordered(el):
                blocks.append(("table", rows[0], rows[1:]))
            else:
                for r in rows:
                    blocks.append(("sig", [[x for x in c.split("\n") if x.strip()] for c in r if c.strip()]))
    while blocks and blocks[-1] == ("space",):
        blocks.pop()
    out = []
    for b in blocks:                                   # collapse runs of empty lines
        if b == ("space",) and out and out[-1] == ("space",):
            continue
        out.append(b)
    return out, header


# ---------------------------------------------------------------- markup → DOCX (built-in templates)
def _runs(text, size=11, bold=False, italic=False, color=None):
    """**bold** spans inside a line."""
    out = []
    for i, part in enumerate(re.split(r"\*\*", text)):
        if part:
            out.append(DX._run(part, bold=bold or i % 2 == 1, size=size, italic=italic, color=color))
    return "".join(out) or DX._run("", size=size)


def _cells(row):
    """'| a | {{x | inr}} |' → ['a', '{{x | inr}}'] (a | inside a placeholder is a formatter, not a column)."""
    cells, cur, depth, k = [], "", 0, 0
    row = row.strip()[1:] if row.strip().startswith("|") else row
    while k < len(row):
        if row.startswith("{{", k):
            depth, cur, k = depth + 1, cur + "{{", k + 2
        elif row.startswith("}}", k):
            depth, cur, k = max(0, depth - 1), cur + "}}", k + 2
        elif row[k] == "|" and depth == 0:
            cells.append(cur.strip())
            cur, k = "", k + 1
        else:
            cur, k = cur + row[k], k + 1
    if cur.strip():
        cells.append(cur.strip())
    return cells


def _markup_body(lines):
    out, i = [], 0
    while i < len(lines):
        raw = lines[i].rstrip("\n")
        s = raw.strip()
        i += 1
        if not s or s.startswith("//"):
            continue
        if s == "@blank":
            out.append(DX._p(""))
        elif s == "@pagebreak":
            out.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        elif s.startswith("@table"):
            rows = [_cells(s[6:])] if s[6:].strip() else []
            while i < len(lines) and lines[i].strip() != "@end":
                r = lines[i].strip()
                i += 1
                if r.startswith("|"):
                    rows.append(_cells(r))
            i += 1
            border = "".join(f'<w:{x} w:val="single" w:sz="4" w:space="0" w:color="888888"/>' for x in ("top", "left", "bottom", "right", "insideH", "insideV"))
            t = [f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{border}</w:tblBorders></w:tblPr>']
            for n, r in enumerate(rows):
                ctl = len(r) == 1 and CONTROL.match(r[0])
                cells = r if not ctl else r
                t.append("<w:tr>" + "".join(f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/></w:tcPr>'
                                              f'{DX._p(_runs(c, size=10, bold=n == 0 and not ctl), space_after=40)}</w:tc>' for c in cells) + "</w:tr>")
            t.append("</w:tbl>")
            out.append("".join(t) + DX._p("", space_after=120))
        elif s.startswith("@sig"):
            cols = []
            while i < len(lines) and lines[i].strip() != "@end":
                cols.append([c.strip() for c in lines[i].split("||")])
                i += 1
            i += 1
            n = max((len(c) for c in cols), default=1)
            cells = []
            for k in range(n):
                col = [c[k] if k < len(c) else "" for c in cols]
                cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{5000 // n}" w:type="pct"/></w:tcPr>' + DX._p(_runs("\n\n____________________________", size=10), space_after=40) +
                             "".join(DX._p(_runs(line, size=10, bold=j == 0), space_after=20) for j, line in enumerate(col) if line) + "</w:tc>")
            out.append('<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders><w:top w:val="none"/><w:left w:val="none"/><w:bottom w:val="none"/>'
                       '<w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/></w:tblBorders></w:tblPr>'
                       f'<w:tr>{"".join(cells)}</w:tr></w:tbl>')
        elif s.startswith("# "):
            out.append(DX._p(_runs(s[2:], size=14, bold=True), align="center", space_after=160))
        elif s.startswith("## "):
            out.append(DX._p(_runs(s[3:], size=10), align="center", space_after=60))
        elif s.startswith("### "):
            out.append(DX._p(_runs(s[4:], size=11, bold=True), space_after=80, keep=True))
        elif s.startswith("> "):
            out.append(DX._p(_runs(s[2:], size=9, italic=True, color="7A4A00"), shade="FFF4DC", border=True))
        elif s.startswith("- "):
            out.append(DX._p(_runs("•\t" + s[2:]), ind=600, numbered=True, space_after=60))
        elif s.startswith("@center "):
            out.append(DX._p(_runs(s[8:]), align="center"))
        elif s.startswith("@right "):
            out.append(DX._p(_runs(s[7:]), align="right"))
        elif CONTROL.match(s):
            out.append(DX._p(DX._run(s)))
        else:
            out.append(DX._p(_runs(s), align="both"))
    return "".join(out)


def split_markup(src):
    """@header / @footer lines are taken out of the body."""
    body, header, footer = [], [], []
    for line in src.splitlines():
        s = line.strip()
        if s.startswith("@header "):
            header.append(s[8:])
        elif s.startswith("@footer "):
            footer.append(s[8:])
        else:
            body.append(line)
    return body, header, footer


def compile_markup(src, title="Template"):
    """Built-in template source → DOCX template (deterministic). Header lines are right-aligned and small; the footer
    always carries "Page X of Y"."""
    body, header, footer = split_markup(src)
    hdr = "".join(DX._p(_runs(l, size=8, color="555555"), align="right", space_after=0) for l in header) or DX._p("")
    fld = lambda instr: ('<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
                         f'<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> {instr} </w:instrText></w:r>'
                         '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r>'
                         '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>')
    ftr = "".join(DX._p(_runs(l, size=7, color="555555"), align="center", space_after=0) for l in footer) + \
        DX._p(DX._run("Page ", size=8) + fld("PAGE") + DX._run(" of ", size=8) + fld("NUMPAGES"), align="center", space_after=0)
    blob = DX.render([], header_lines=(), banner=None, title=title)
    zin = zipfile.ZipFile(io.BytesIO(blob))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "word/document.xml":
                data = data.replace(b"<w:body>", b"<w:body>" + _markup_body(body).encode("utf-8"), 1)
            elif info.filename == "word/header1.xml":
                data = re.sub(rb"(<w:hdr [^>]*>).*(</w:hdr>)", lambda m: m.group(1) + hdr.encode("utf-8") + m.group(2), data, flags=re.S)
            elif info.filename == "word/footer1.xml":
                data = re.sub(rb"(<w:ftr [^>]*>).*(</w:ftr>)", lambda m: m.group(1) + ftr.encode("utf-8") + m.group(2), data, flags=re.S)
            zi = zipfile.ZipInfo(info.filename, FIXED_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return out.getvalue()
