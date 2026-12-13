"""Minimal DOCX (WordprocessingML) writer, standard library only.

Renders the same block list the PDF renderer uses:
  ("title", text) ("subtitle", text) ("h", text) ("p", text) ("bullets", [text]) ("numbered", [text])
  ("table", headers, rows) ("sig", [[line, ...], ...]) ("note", text) ("pre", text) ("space",)
with a running header (company line and draft banner) and a footer with page numbers (PAGE / NUMPAGES fields).
"""
from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _x(s):
    s = "".join(ch for ch in str(s) if ch in "\t\n" or ord(ch) >= 32)
    return escape(s)


def _run(text, bold=False, size=None, italic=False, color=None):
    rpr = ""
    if bold or size or italic or color:
        rpr = "<w:rPr>" + ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + (f'<w:color w:val="{color}"/>' if color else "") + \
              (f'<w:sz w:val="{size * 2}"/>' if size else "") + "</w:rPr>"
    parts = str(text).split("\n")
    out = []
    for i, p in enumerate(parts):
        if i:
            out.append("<w:br/>")
        out.append(f'<w:t xml:space="preserve">{_x(p)}</w:t>')
    return f"<w:r>{rpr}{''.join(out)}</w:r>"


def _p(runs, align=None, space_after=120, ind=None, numbered=None, keep=False, shade=None, border=False):
    ppr = f'<w:spacing w:after="{space_after}"/>'
    if align:
        ppr += f'<w:jc w:val="{align}"/>'
    if ind:
        ppr += f'<w:ind w:left="{ind}" w:hanging="300"/>' if numbered else f'<w:ind w:left="{ind}"/>'
    if keep:
        ppr += "<w:keepNext/>"
    if shade:
        ppr += f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>'
    if border:
        ppr += '<w:pBdr><w:top w:val="single" w:sz="6" w:space="4" w:color="999999"/><w:bottom w:val="single" w:sz="6" w:space="4" w:color="999999"/></w:pBdr>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"


def _table(headers, rows):
    cell = lambda t, b=False: f'<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/></w:tcPr>{_p(_run(t, bold=b, size=10), space_after=40)}</w:tc>'
    border = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="888888"/>' for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    out = [f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{border}</w:tblBorders></w:tblPr>']
    out.append("<w:tr>" + "".join(cell(h, True) for h in headers) + "</w:tr>")
    for r in rows:
        out.append("<w:tr>" + "".join(cell("" if v is None else v) for v in r) + "</w:tr>")
    out.append("</w:tbl>")
    return "".join(out) + _p("", space_after=120)


def _sig(blocks):
    if not blocks:
        return ""
    n = len(blocks)
    cells = "".join(f'<w:tc><w:tcPr><w:tcW w:w="{5000 // n}" w:type="pct"/></w:tcPr>' +
                    _p(_run("\n\n\n____________________________"), space_after=40) +
                    "".join(_p(_run(line, bold=i == 0, size=10), space_after=20) for i, line in enumerate(b)) + "</w:tc>" for b in blocks)
    return f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/></w:tblPr><w:tr>{cells}</w:tr></w:tbl>'


def body_xml(blocks):
    out = []
    for b in blocks:
        k = b[0]
        if k == "title":
            out.append(_p(_run(b[1], bold=True, size=14), align="center", space_after=160))
        elif k == "subtitle":
            out.append(_p(_run(b[1], size=10), align="center", space_after=60))
        elif k == "h":
            out.append(_p(_run(b[1], bold=True, size=11), space_after=80, keep=True))
        elif k == "p":
            out.append(_p(_run(b[1], size=11), align="both"))
        elif k == "note":
            out.append(_p(_run(b[1], italic=True, size=9, color="7A4A00"), shade="FFF4DC", border=True))
        elif k == "pre":
            for line in str(b[1]).split("\n"):
                out.append(_p(_run(line, size=10), space_after=20))
        elif k in ("bullets", "numbered"):
            for i, t in enumerate(b[1], 1):
                out.append(_p(_run(f"{i}.\t{t}" if k == "numbered" else f"•\t{t}", size=11), ind=600, numbered=True, space_after=60))
        elif k == "table":
            out.append(_table(b[1], b[2]))
        elif k == "sig":
            out.append(_sig(b[1]))
        elif k == "space":
            out.append(_p(""))
    return "".join(out)


def render(blocks, header_lines=(), banner=None, title="Document") -> bytes:
    hdr = "".join(_p(_run(l, size=8, color="555555"), align="right", space_after=0) for l in header_lines)
    if banner:
        hdr = _p(_run(banner, bold=True, size=9, color="B00020"), align="center", space_after=40) + hdr
    ftr = (_p('<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">Page </w:t></w:r>'
              '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
              '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>'
              '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve"> of </w:t></w:r>'
              '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> NUMPAGES </w:instrText></w:r>'
              '<w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r><w:r><w:rPr><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r>',
              align="center", space_after=0) + (_p(_run(banner, size=7, color="B00020"), align="center", space_after=0) if banner else ""))
    doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{body_xml(blocks)}'
           '<w:sectPr><w:headerReference w:type="default" r:id="rIdH"/><w:footerReference w:type="default" r:id="rIdF"/>'
           '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1300" w:right="1200" w:bottom="1200" w:left="1300" w:header="600" w:footer="500" w:gutter="0"/>'
           '</w:sectPr></w:body></w:document>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                               '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                               '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                               '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
                               '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
                               '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                               '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                       '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                       '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
        "word/_rels/document.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                        '<Relationship Id="rIdH" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
                                        '<Relationship Id="rIdF" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
                                        '<Relationship Id="rIdS" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "word/document.xml": doc,
        "word/header1.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr {W}>{hdr or _p("")}</w:hdr>',
        "word/footer1.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {W}>{ftr}</w:ftr>',
        "word/styles.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr>'
                           '<w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-IN"/></w:rPr></w:rPrDefault></w:docDefaults></w:styles>',
        "docProps/core.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                             f'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{_x(title)}</dc:title></cp:coreProperties>',
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return buf.getvalue()
