"""Downloadable, self-contained HTML assessment report (print to PDF from the browser)."""
from __future__ import annotations

import html

from .assessment import STATUSES, STATUS_LABEL
from .kb import REPORT_CATEGORIES

DISCLAIMER = ("This assessment is based on the information provided by your company and the legal rules currently "
              "available in the system. Requirements requiring additional information or professional interpretation "
              "have been identified separately. This assessment is not a substitute for professional legal advice.")

COLORS = {"APPLICABLE": "#1f6f43", "NOT_APPLICABLE": "#5b6470", "CONDITIONAL": "#8a5a00",
          "INFORMATION_REQUIRED": "#1d4ed8", "PROFESSIONAL_REVIEW_REQUIRED": "#9f1239"}


def e(s):
    return html.escape("" if s is None else str(s))


def render(view) -> str:
    a, c = view["assessment"], view["company"]
    counts = a["summary"]["counts"]
    cards = "".join(f'<div class="card"><b style="color:{COLORS[s]}">{counts.get(s, 0)}</b><span>{e(STATUS_LABEL[s])}</span></div>'
                    for s in STATUSES)
    sections = []
    for cat in REPORT_CATEGORIES:
        items = [i for i in view["items"] if i["category"] == cat]
        if not items:
            continue
        rows = []
        for i in sorted(items, key=lambda i: (STATUSES.index(i["status"]), i["title"])):
            miss = ""
            if i["missing_information"]:
                miss = "<div class='miss'>Information needed: " + e(", ".join(m["label"] for m in i["missing_information"])) + "</div>"
            done = ""
            if i["completed"]:
                done = "<div class='done'>Marked done: " + e(", ".join(x["completed_on"] for x in i["completed"])) + "</div>"
            rows.append(f"<tr><td><b>{e(i['title'])}</b><div class='why'>{e(i['why'])}</div>{miss}{done}</td>"
                        f"<td><span class='pill' style='border-color:{COLORS[i['status']]};color:{COLORS[i['status']]}'>{e(i['status_label'])}</span></td>"
                        f"<td>{e(i['reason'])}</td></tr>")
        sections.append(f"<h2>{e(cat)}</h2><table><thead><tr><th>Requirement</th><th>Status</th><th>Why</th></tr></thead>"
                        f"<tbody>{''.join(rows)}</tbody></table>")
    assumptions = "".join(f"<li>{e(x['text'])}</li>" for x in a.get("assumptions") or [])
    sample = "<p class='sample'>Sample company with fictional data.</p>" if c.get("is_sample") else ""
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>{e(c['name'])} – Applicability assessment v{a['version']}</title>
<style>body{{font:14px/1.5 system-ui,sans-serif;color:#1c2430;max-width:960px;margin:32px auto;padding:0 16px}}
h1{{font-size:22px;margin:0}}h2{{font-size:17px;margin:28px 0 8px;border-bottom:1px solid #dde2e8;padding-bottom:4px}}
.meta{{color:#5b6470}}.cards{{display:grid;grid-template-columns:repeat(5,1fr);gap:8px;margin:16px 0}}
.card{{border:1px solid #dde2e8;border-radius:8px;padding:10px;text-align:center}}.card b{{display:block;font-size:22px}}
table{{width:100%;border-collapse:collapse}}td,th{{text-align:left;vertical-align:top;padding:8px;border-bottom:1px solid #eef1f4}}
th{{font-size:12px;color:#5b6470;text-transform:uppercase}}.why{{color:#5b6470;font-size:13px}}.miss{{color:#1d4ed8;font-size:13px}}
.done{{color:#1f6f43;font-size:13px}}.pill{{border:1px solid;border-radius:999px;padding:1px 8px;font-size:12px;white-space:nowrap}}
.disclaimer{{margin-top:28px;padding:12px;border:1px solid #dde2e8;border-radius:8px;background:#f7f9fb}}.sample{{color:#8a5a00}}
@media print{{body{{margin:0}}}}</style></head><body>
<h1>Understanding Your Company's Legal Responsibilities</h1>
<p class="meta">{e(c['name'])} · Assessment version {a['version']} · Completed {e((a['completed_at'] or '')[:10])} · Assessed as of {e(a['as_of'])}</p>
{sample}<p>We have evaluated your company information against the applicable Companies Act requirements.</p>
<div class="cards">{cards}</div>
{('<h2>Assumptions</h2><ul>' + assumptions + '</ul>') if assumptions else ''}
{''.join(sections)}
<p class="disclaimer">{e(DISCLAIMER)}</p>
<p class="meta">Legal rules version {e(a['kb_version'])}.</p></body></html>"""
