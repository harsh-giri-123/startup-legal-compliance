"""TemplateParserService: the placeholder language shared by every template (built-in or uploaded DOCX).

Syntax (a small, safe subset of Handlebars; nothing in a template can execute code or query the database):

  {{company.legal_name}}                     simple placeholder (path into the document context)
  {{meeting.date | date:"DD/MM/YYYY"}}       formatter with an argument; several may be chained with |
  {{#if company.cin}} ... {{else}} ... {{/if}}          conditional section ({{#unless x}} … {{/unless}} is the negation)
  {{#if resolution.type == "special"}} ... {{/if}}      comparisons: == != > < >= <= against a "string" or number
  {{#each directors}} {{full_name}} – {{din}} {{/each}} repeating section; inside it names resolve on the item first,
                                             then outwards; {{@number}} is the 1-based position, {{@first}}/{{@last}}
  {{! a comment }}                           ignored

Formatters: date[:"fmt"] time number[:"intl"] inr inr_words words percent[:dp] upper lower title default:"text" join[:", "] count yesno.
A value is formatted by its catalogue type when no formatter is given (dates use the template's date format, amounts are
shown in Indian rupees with Indian digit grouping, percentages to two places). Money and percentages use Decimal.

The parser reports problems as plain-language messages; the validator checks every name against the field catalogue
(server/docgen_context.py) with the scope of each repeating section, so unknown variables are found before review.
"""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

TAG = re.compile(r"\{\{(.*?)\}\}", re.S)
PATH = re.compile(r"^(?:@(?:number|index|first|last)|this|(?:\.\./)*[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)$")
COND = re.compile(r'^(not\s+)?(\S+?)\s*(?:(==|!=|>=|<=|>|<)\s*("(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?))?$')
FILTER = re.compile(r'^([a-z_]+)(?:\s*:\s*("(?:[^"\\]|\\.)*"|-?\d+))?$')
FILTERS = {"date", "time", "number", "inr", "inr_words", "words", "percent", "upper", "lower", "title", "default", "join", "count", "yesno"}
DATE_FORMATS = ["DD Month YYYY", "DD/MM/YYYY", "Month DD, YYYY", "DD-MM-YYYY", "Do Month YYYY", "YYYY-MM-DD"]
DEFAULT_DATE_FORMAT = "DD Month YYYY"
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


class TemplateSyntaxError(Exception):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


# ---------------------------------------------------------------- tokens and tree
class Node:
    def __init__(self, kind, value=None, meta=None, arg=None):
        self.kind, self.value, self.meta, self.arg = kind, value, meta, arg
        self.children, self.other = [], []
        self._in_else = False


def _unq(s):
    return s[1:-1].replace('\\"', '"').replace("\\\\", "\\") if s.startswith('"') else s


def parse_var(body):
    """'a.b | date:"DD/MM/YYYY" | upper' → (path, [(filter, arg)]). Raises ValueError with a readable message."""
    parts = [p.strip() for p in re.split(r'\|(?=(?:[^"]*"[^"]*")*[^"]*$)', body)]
    path = parts[0]
    if not PATH.match(path):
        raise ValueError(f"“{path}” is not a valid field name. Use letters, numbers, underscores and dots, e.g. company.legal_name.")
    flt = []
    for f in parts[1:]:
        m = FILTER.match(f)
        if not m or m.group(1) not in FILTERS:
            raise ValueError(f"Unknown formatter “{f}”. Available: {', '.join(sorted(FILTERS))}.")
        arg = m.group(2)
        flt.append((m.group(1), _unq(arg) if arg is not None and arg.startswith('"') else (int(arg) if arg is not None else None)))
    for name, arg in flt:
        if name == "date" and arg is not None and not re.search(r"YYYY|MM|DD|Month|Mon|D", str(arg)):
            raise ValueError(f"The date format “{arg}” has no day, month or year. Try “DD/MM/YYYY” or “DD Month YYYY”.")
    return path, flt


def parse_cond(body):
    m = COND.match(body.strip())
    if not m or not PATH.match(m.group(2)):
        raise ValueError(f"“{body.strip()}” is not a valid condition. Use a field name, optionally compared with == or != to a \"text\".")
    lit = m.group(4)
    if lit is not None:
        lit = _unq(lit) if lit.startswith('"') else Decimal(lit)
    return {"neg": bool(m.group(1)), "path": m.group(2), "op": m.group(3), "lit": lit}


def tokens(text, meta=None):
    """Splits one text into ('text', s, meta) and ('tag', body, meta) tokens. Problems are reported, never ignored."""
    out, pos, problems = [], 0, []
    for m in TAG.finditer(text):
        if m.start() > pos:
            out.append(("text", text[pos:m.start()], meta))
        out.append(("tag", m.group(1).strip(), meta))
        pos = m.end()
    rest = text[pos:]
    if rest:
        out.append(("text", rest, meta))
    for kind, s, _ in out:
        if kind == "text" and ("{{" in s or "}}" in s):
            problems.append(f"Unbalanced braces near “{s.strip()[:40]}”: every placeholder needs both {{{{ and }}}}.")
    return out, problems


def build(toks):
    """Token list → tree. Returns (root children, problems). Block structure must balance."""
    root = Node("root")
    stack, problems = [root], []
    for kind, s, meta in toks:
        cur = stack[-1]
        target = cur.other if getattr(cur, "_in_else", False) else cur.children
        if kind == "text":
            target.append(Node("text", s, meta))
            continue
        if kind == "elem":
            target.append(s)
            continue
        if not s:
            problems.append("Empty placeholder {{}}.")
            continue
        if s.startswith("!"):
            continue
        if s.startswith("#"):
            word, _, rest = s[1:].partition(" ")
            if word in ("if", "unless"):
                try:
                    n = Node(word, parse_cond(rest), meta)
                except ValueError as e:
                    problems.append(str(e))
                    n = Node(word, {"neg": False, "path": "this", "op": None, "lit": None}, meta)
                if not rest.strip():
                    problems.append(f"{{{{#{word}}}}} needs a condition, e.g. {{{{#{word} company.cin}}}}.")
            elif word == "each":
                path = rest.strip()
                if not PATH.match(path) or path.startswith("@"):
                    problems.append(f"{{{{#each}}}} needs a list name, e.g. {{{{#each directors}}}} (found “{path}”).")
                n = Node("each", path, meta)
            else:
                problems.append(f"Unknown section “#{word}”. Use #if, #unless or #each.")
                continue
            target.append(n)
            n._in_else = False
            stack.append(n)
            continue
        if s == "else":
            if cur.kind not in ("if", "unless") or cur._in_else:
                problems.append("{{else}} must be inside an {{#if}} or {{#unless}} section (once).")
            else:
                cur._in_else = True
            continue
        if s.startswith("/"):
            word = s[1:].strip()
            if cur.kind == "root":
                problems.append(f"{{{{/{word}}}}} closes a section that was never opened.")
            elif cur.kind != word:
                problems.append(f"{{{{/{word}}}}} found where {{{{/{cur.kind}}}}} was expected (sections must close in order).")
                stack.pop()
            else:
                stack.pop()
            continue
        try:
            target.append(Node("var", parse_var(s), meta))
        except ValueError as e:
            problems.append(str(e))
    for n in stack[1:]:
        problems.append(f"A {{{{#{n.kind}}}}} section is never closed with {{{{/{n.kind}}}}}.")
    return root.children, problems


def parse(text):
    toks, problems = tokens(text)
    tree, p2 = build(toks)
    return tree, problems + p2


# ---------------------------------------------------------------- catalogue walking
def _lookup_schema(path, scopes):
    """scopes: list of schema dicts (innermost last). Returns (schema or None, root name or None)."""
    if path in ("@number", "@index"):
        return {"type": "number", "label": "Position"}, None
    if path in ("@first", "@last"):
        return {"type": "bool", "label": "Position"}, None
    if path == "this":
        return scopes[-1], None
    ups = 0
    while path.startswith("../"):
        ups, path = ups + 1, path[3:]
    parts = path.split(".")
    for i, sc in enumerate(reversed(scopes[: len(scopes) - ups] if ups else scopes)):
        fields = (sc or {}).get("fields") or {}
        if parts[0] in fields:
            s = fields[parts[0]]
            for p in parts[1:]:
                s = (s.get("fields") or {}).get(p) if s.get("type") == "object" else None
                if s is None:
                    return None, parts[0]
            return s, parts[0]
    return None, parts[0]


def validate(tree, catalogue):
    """Checks names, list sections and conditions against the catalogue.
    Returns {"problems": [...], "used": {full path: schema}, "roots": set, "sections": {"if": n, "each": [paths]}}."""
    out = {"problems": [], "used": {}, "roots": set(), "ifs": [], "eaches": []}

    def full(prefix, path):
        return path if not prefix or path.startswith("@") else f"{prefix}[].{path}"

    def walk(nodes, scopes, prefix):
        for n in nodes:
            if n.kind == "var":
                path, flt = n.value
                sch, root = _lookup_schema(path, scopes)
                if sch is None:
                    out["problems"].append(f"Unknown field “{path}”" + (" inside a repeating section" if prefix else "") +
                                           ". Check the spelling against the list of available fields.")
                    continue
                if sch.get("type") in ("list", "object") and not any(f in ("count", "join") for f, _ in flt):
                    out["problems"].append(f"“{path}” is a {'list' if sch['type'] == 'list' else 'group of fields'}; use {{{{#each {path}}}}} "
                                           f"or one of its fields instead.")
                if prefix and root and root in (scopes[-1].get("fields") or {}):
                    out["used"][full(prefix, path)] = sch
                elif not path.startswith("@"):
                    out["used"][path.lstrip("./")] = sch
                    if root:
                        out["roots"].add(root)
            elif n.kind == "elem":
                walk(n.children, scopes, prefix)
            elif n.kind in ("if", "unless"):
                c = n.value
                sch, root = _lookup_schema(c["path"], scopes)
                if sch is None:
                    out["problems"].append(f"Unknown field “{c['path']}” in a condition.")
                elif root and not prefix:
                    out["roots"].add(root)
                    out["used"].setdefault(c["path"], sch)
                out["ifs"].append(c["path"])
                walk(n.children, scopes, prefix)
                walk(n.other, scopes, prefix)
            elif n.kind == "each":
                sch, root = _lookup_schema(n.value, scopes)
                if sch is None:
                    out["problems"].append(f"Unknown list “{n.value}” in {{{{#each}}}}.")
                    continue
                if sch.get("type") != "list":
                    out["problems"].append(f"“{n.value}” is not a list, so it cannot be repeated with {{{{#each}}}}.")
                    continue
                if root and not prefix:
                    out["roots"].add(root)
                out["eaches"].append(n.value)
                walk(n.children, scopes + [sch.get("item") or {"fields": {}}], full(prefix, n.value) if prefix else n.value)

    walk(tree, [catalogue], "")
    return out


# ---------------------------------------------------------------- rendering
class Missing(Exception):
    pass


def _get(path, scopes):
    """scopes: list of (value, schema) innermost last; returns (value, schema)."""
    if path.startswith("@"):
        meta = scopes[-1][2] if len(scopes[-1]) > 2 else {}
        return meta.get(path[1:]), {"type": "bool" if path in ("@first", "@last") else "number"}
    if path == "this":
        return scopes[-1][0], scopes[-1][1]
    ups = 0
    while path.startswith("../"):
        ups, path = ups + 1, path[3:]
    parts = path.split(".")
    cands = scopes[: len(scopes) - ups] if ups else scopes
    for sc in reversed(cands):
        val, sch = sc[0], sc[1] or {}
        if isinstance(val, dict) and parts[0] in val:
            v, s = val, sch
            for p in parts:
                s = (s.get("fields") or {}).get(p, {}) if isinstance(s, dict) else {}
                v = v.get(p) if isinstance(v, dict) else None
            return v, s
    return None, {}


def empty(v):
    return v is None or v == "" or v == [] or v == {}


def truthy(c, scopes):
    v, _ = _get(c["path"], scopes)
    if c["op"]:
        lit = c["lit"]
        if isinstance(lit, Decimal):
            try:
                a = Decimal(str(v))
            except (InvalidOperation, TypeError, ValueError):
                r = False
            else:
                r = {"==": a == lit, "!=": a != lit, ">": a > lit, "<": a < lit, ">=": a >= lit, "<=": a <= lit}[c["op"]]
        else:
            s = "" if v is None else (("yes" if v else "no") if isinstance(v, bool) else str(v))
            r = {"==": s == lit, "!=": s != lit, ">": s > lit, "<": s < lit, ">=": s >= lit, "<=": s <= lit}[c["op"]]
    else:
        r = (not empty(v)) and v is not False and v != 0
    return (not r) if c["neg"] else r


def render_nodes(nodes, scopes, prefix="", settings=None, on_value=None, out=None):
    """Renders inline nodes with the given scopes [(value, schema[, loop meta])] to a list of (meta, text);
    element nodes inside the text (images, tabs, links) are passed through as (("elem", node), None)."""
    settings = settings or {}
    out = [] if out is None else out
    for n in nodes:
        if n.kind == "text":
            out.append((n.meta, n.value))
        elif n.kind == "elem":
            out.append((("elem", n), None))
        elif n.kind == "var":
            path, flt = n.value
            v, sch = _get(path, scopes)
            key = path if not prefix or path.startswith("@") or path.startswith("../") else f"{prefix}[].{path}"
            if on_value and not path.startswith("@"):
                on_value(key, v)
            out.append((n.meta, fmt(v, sch or {}, flt, settings)))
        elif n.kind in ("if", "unless"):
            ok = truthy(n.value, scopes)
            if n.kind == "unless":
                ok = not ok
            render_nodes(n.children if ok else n.other, scopes, prefix, settings, on_value, out)
        elif n.kind == "each":
            for sc, pre in each_scopes(n, scopes, prefix):
                render_nodes(n.children, sc, pre, settings, on_value, out)
    return out


def each_scopes(n, scopes, prefix):
    items, sch = _get(n.value, scopes)
    items = items if isinstance(items, list) else []
    isch = (sch or {}).get("item") or {}
    pre = f"{prefix}[].{n.value}" if prefix else n.value
    return [(scopes + [(it, isch, {"number": i + 1, "index": i, "first": i == 0, "last": i == len(items) - 1})], pre)
            for i, it in enumerate(items)]


def branch(n, scopes):
    ok = truthy(n.value, scopes)
    if n.kind == "unless":
        ok = not ok
    return n.children if ok else n.other


def render(tree, context, catalogue, settings=None, on_value=None):
    """Renders a tree to a list of (meta, text). on_value(path, value) is called for every placeholder actually printed."""
    return render_nodes(tree, [(context, catalogue)], "", settings, on_value)


# ---------------------------------------------------------------- formatting
def to_decimal(v):
    if v is None or v == "":
        return None
    if isinstance(v, Decimal):
        return v
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def group_indian(n: int) -> str:
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if int(n) < 0 else "") + s


def fmt_number(v, style=None):
    d = to_decimal(v)
    if d is None:
        return ""
    if d == d.to_integral_value():
        return f"{int(d):,}" if style == "intl" else group_indian(int(d))
    q = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, frac = str(abs(q)).split(".")
    w = f"{int(whole):,}" if style == "intl" else group_indian(int(whole))
    return ("-" if q < 0 else "") + w + "." + frac


def fmt_inr(v):
    d = to_decimal(v)
    if d is None:
        return ""
    q = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, frac = str(abs(q)).split(".")
    return ("-" if q < 0 else "") + "₹" + group_indian(int(whole)) + ("" if frac == "00" else "." + frac)


ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen",
        "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")


def _three(n):
    h, r = divmod(n, 100)
    return " ".join(x for x in ((ONES[h] + " Hundred") if h else "", ("and " if h and r else "") + _two(r) if r else "") if x)


def words(n: int) -> str:
    """Indian numbering system: crore, lakh, thousand."""
    n = int(n)
    if n == 0:
        return "Zero"
    if n < 0:
        return "Minus " + words(-n)
    parts = []
    crore, n = divmod(n, 10 ** 7)
    lakh, n = divmod(n, 10 ** 5)
    thousand, n = divmod(n, 1000)
    if crore:
        parts.append(words(crore) + " Crore")
    if lakh:
        parts.append(_two(lakh) + " Lakh")
    if thousand:
        parts.append(_two(thousand) + " Thousand")
    if n:
        parts.append(_three(n))
    return " ".join(parts)


def inr_words(v):
    d = to_decimal(v)
    if d is None:
        return ""
    q = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    rupees = int(q)
    paise = int((q - rupees) * 100)
    s = "Rupees " + words(rupees)
    if paise:
        s += " and " + _two(paise) + " Paise"
    return s + " only"


def fmt_date(v, f=None):
    if not v:
        return ""
    try:
        d = v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return str(v)
    f = f or DEFAULT_DATE_FORMAT
    sfx = "th" if 10 <= d.day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(d.day % 10, "th")
    rep = {"YYYY": f"{d.year:04d}", "Month": MONTHS[d.month - 1], "Mon": MONTHS[d.month - 1][:3], "MM": f"{d.month:02d}",
           "DD": f"{d.day:02d}", "Do": f"{d.day}{sfx}", "D": str(d.day)}
    return re.sub(r"YYYY|Month|Mon|MM|DD|Do|D", lambda m: rep[m.group(0)], f)


def fmt_time(v):
    if not v:
        return ""
    m = re.match(r"^(\d{1,2}):(\d{2})", str(v))
    if not m:
        return str(v)
    h, mi = int(m.group(1)), int(m.group(2))
    return f"{(h % 12) or 12}:{mi:02d} {'AM' if h < 12 else 'PM'}"


def fmt_percent(v, dp=2):
    d = to_decimal(v)
    if d is None:
        return ""
    q = d.quantize(Decimal(1).scaleb(-int(dp)), ROUND_HALF_UP) if dp else d.quantize(Decimal(1), ROUND_HALF_UP)
    return f"{q}%"


def fmt(v, sch, flt, settings):
    t = sch.get("type")
    names = [f for f, _ in flt]
    if "default" in names and empty(v):
        v = dict(flt)["default"]
        return str(v)
    if "count" in names:
        return str(len(v) if isinstance(v, list) else 0)
    flt = [(f, a) for f, a in flt if f != "default"]
    if flt and all(f in ("upper", "lower", "title") for f, _ in flt) and not empty(v):
        v = fmt(v, sch, [], settings)                 # format by type first, then change the case
    if not flt:
        if empty(v):
            return ""
        if t == "date":
            return fmt_date(v, settings.get("date_format"))
        if t == "time":
            return fmt_time(v)
        if t == "money":
            return fmt_inr(v)
        if t == "number":
            return fmt_number(v)
        if t == "percent":
            return fmt_percent(v)
        if t == "bool" or isinstance(v, bool):
            return "Yes" if v else "No"
        return str(v)
    s = v
    for name, arg in flt:
        if name == "default":
            continue
        if empty(s) and name not in ("yesno",):
            s = ""
            continue
        if name == "date":
            s = fmt_date(s, arg or settings.get("date_format"))
        elif name == "time":
            s = fmt_time(s)
        elif name == "number":
            s = fmt_number(s, arg)
        elif name == "inr":
            s = fmt_inr(s)
        elif name == "inr_words":
            s = inr_words(s)
        elif name == "words":
            d = to_decimal(s)
            s = words(int(d)) if d is not None else ""
        elif name == "percent":
            s = fmt_percent(s, arg if arg is not None else 2)
        elif name == "upper":
            s = str(s).upper()
        elif name == "lower":
            s = str(s).lower()
        elif name == "title":
            s = str(s).title()
        elif name == "yesno":
            s = "Yes" if (s and s not in ("no", "0")) else "No"
        elif name == "join":
            s = (arg if arg is not None else ", ").join(str(x) for x in s) if isinstance(s, list) else str(s)
    return "" if s is None else str(s)
