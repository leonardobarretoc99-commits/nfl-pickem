"""A single set of tables for the portable document and the offline chart book."""
from html import escape
from math import ceil
from pathlib import Path

from .dashboard import PALETTE, table

NA = "N/A"


def pct(x):
    return NA if x is None else f"{x:.1%}"


def pp(x):
    return NA if x is None else f"{100*x:+.1f} pp"


def num(x):
    return NA if x is None else f"{x:.4f}"


def signed(x):
    return NA if x is None else f"{x:+.1%}"


def safe(x):
    return escape(str(x if x is not None else NA)).replace("\n", " ")


def md(x):
    return safe(x).replace("|", "&#124;").replace("*", r"\*").replace("[", r"\[")


class Book:
    def __init__(self, title):
        self.title = title
        self.text = ["# " + md(title)]
        self.html = []
        self.links = []

    def heading(self, title, *, major=False):
        self.text.append(("## " if major else "### ") + md(title))
        if major:
            i = len(self.links)
            self.links.append(f'<a href="#s{i}">{safe(title)}</a>')
            if i:
                self.html.append("</section>")
            self.html.append(f'<section id="s{i}"><h2>{safe(title)}</h2>')
        else:
            self.html.append(f"<h3>{safe(title)}</h3>")

    def note(self, text):
        self.text.append(md(text))
        self.html.append(f"<p>{safe(text)}</p>")

    def grid(self, headers, rows, kind="", colors=()):
        rows = list(rows)
        if not rows:
            self.note("N/A · No eligible observations for this section.")
            return

        def line(row):
            return "| " + " | ".join(md(v) for v in row) + " |"

        self.text.append("\n".join([line(headers), line(["---"] * len(headers)), *map(line, rows)]))

        def cell(i, v):
            if i in colors and v != NA:
                style = "down" if str(v).startswith("-") else "up"
                return f'<b class="{style}">{safe(v)}</b>'
            return safe(v)

        if kind == "audit":
            self.html.append(FILTERS)
        self.html.append(
            table(map(safe, headers), [[cell(i, v) for i, v in enumerate(row)] for row in rows], kind)
        )

    def chart(self, names, points, *, lines=False, percent=True):
        """Points are (category, n, series values). Leave missing values disconnected."""
        if not any(v is not None for _, _, values in points for v in values):
            return
        step = max(105, min(190, 1020 // len(points)))
        width = step * len(points) + 72
        top = (
            1
            if percent
            else max(0.1, ceil(10 * max(v for _, _, vs in points for v in vs if v is not None)) / 10)
        )
        fmt = pct if percent else num
        parts = ['<div class="legend">']
        for name, color in zip(names, PALETTE):
            parts.append(f'<b style="color:{color}">● {safe(name)}</b>')
        parts.append(
            f'</div><div class="scroll"><svg width="{width}" height="254" role="img" '
            f'aria-label="{safe(" vs ".join(names))}">'
        )
        for i in range(5):
            y = 184 - 42 * i
            label = f"{i*25}%" if percent else f"{top*i/4:.2f}"
            parts.append(f'<text x="29" y="{y+4}">{label}</text><path stroke="#34435b" d="M56 {y}H{width}"/>')
        for i, (label, n, values) in enumerate(points):
            x = 56 + step * (i + 0.5)
            parts.append(f'<text x="{x}" y="208">{safe(label)}</text><text x="{x}" y="229">n={n}</text>')
            for j, v in enumerate(values):
                if v is None:
                    continue
                y = 184 - 168 * v / top
                color = PALETTE[j]
                title = f"<title>{safe(label)} · {safe(names[j])} · {fmt(v)} · n={n}</title>"
                if lines:
                    prev = points[i - 1][2][j] if i else None
                    if prev is not None:
                        parts.append(
                            f'<path stroke="{color}" stroke-width="2" d="M{x-step} {184-168*prev/top}L{x} {y}"/>'
                        )
                    parts.append(f'<circle fill="{color}" cx="{x}" cy="{y}" r="4">{title}</circle>')
                else:
                    w = step * 0.75 / len(names)
                    start = x + (j - len(names) / 2) * w
                    parts.append(
                        f'<rect x="{start}" y="{y}" width="{w-2}" height="{184-y}" '
                        f'rx="2" fill="{color}">{title}</rect>'
                    )
        self.html.append("".join(parts) + "</svg></div>")

    def bar(self, label, value, annotation, *, diverge=False):
        if value is None:
            return
        start = 50 + min(0, 100 * value) if diverge else 0
        color = PALETTE[3 if value < 0 else 0]
        amount = pp(value) if diverge else pct(value)
        self.html.append(
            f'<div class="meter"><b>{safe(label)}</b><div class="track">'
            f'<i style="left:{start}%;width:{100*abs(value)}%;background:{color}"></i></div>'
            f"<b>{amount}</b><span>{safe(annotation)}</span></div>"
        )

    def finish(self):
        css = Path(__file__).with_name("dashboard.css").read_text()
        title = safe(self.title)
        return (
            "\n\n".join(self.text) + "\n",
            f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>{css}{STYLE}</style><body><main id="top">
<div class="kicker">Opponent forecasts · prospective only</div><h1>{title}</h1>
<nav>{''.join(self.links)}</nav>{''.join(self.html)}</section>
<a href="#top">Back to top ↑</a></main><script>{SCRIPT}</script></body></html>""",
        )


STYLE = """
section{padding:24px;background:var(--tile);border:1px solid var(--rule);border-radius:14px;margin:18px 0}
section h3{margin:24px 0 8px}section p{margin:8px 0}.scroll{overflow:auto;margin:12px 0 20px}
.legend{font-size:13px;margin-top:16px}svg text{fill:#d3def2;text-anchor:middle;font:12px sans-serif}
.scroll svg{max-width:none}th{cursor:pointer}td,th{white-space:nowrap}
.heat{max-width:620px}.heat td:not(:first-child){font-size:22px;font-weight:700;background:#6c2c42}
.heat tr:first-child td:nth-child(2),.heat tr:nth-child(2) td:nth-child(3){background:#166047}
.meter{display:grid;grid-template-columns:18% 1fr 86px 32%;gap:10px;align-items:center;font-size:13px;margin:10px 0}
.track{background:#283449;position:relative;height:14px}.track i{position:absolute;height:100%}
form{display:flex;flex-wrap:wrap;gap:12px}input,select{padding:6px;border:1px solid #597390;border-radius:5px}
input{width:86px}label{font-size:13px}a{color:var(--sky)}tr[hidden]{display:none}
"""
FILTERS = """<form onsubmit="return false"><label>From week <input type="number" min="1"></label>
<label>Through <input type="number" min="1"></label>
<label>Correct <select><option></option><option>Yes</option><option>No</option></select></label>
<label>Min confidence % <input type="number" min="50" max="100"></label>
<label>Predicted <select><option></option><option>Favorite</option><option>Underdog</option></select></label>
<label>Venue <select><option></option><option>Home</option><option>Away</option></select></label>
<label>Team <input></label><button type="reset">Clear</button></form>"""
SCRIPT = """
for(const t of document.querySelectorAll('table:not(.heat)')){
 const b=t.tBodies[0];
 for(const [i,h] of Array.from(t.tHead.rows[0].cells).entries()){
  h.tabIndex=0; h.title='Sort';
  h.onclick=()=>{
   const d=h.dataset.dir==='desc'?1:-1; h.dataset.dir=d===1?'asc':'desc';
   const val=r=>r.cells[i].textContent;
   const ordered=Array.from(b.rows).sort((a,c)=>{
    const x=val(a), y=val(c);
    if(x==='N/A'||y==='N/A')return (x==='N/A')-(y==='N/A');
    const diff=parseFloat(x)-parseFloat(y);
    return d*(isNaN(diff)?x.localeCompare(y):diff);
   });
   b.append(...ordered);
  };
  h.onkeydown=e=>{if(e.key==='Enter')h.click()};
 }
 if(!t.classList.contains('audit'))continue;
 const form=t.closest('.scroll').previousElementSibling;
 form.oninput=()=>{
  const [lo,hi,hit,conf,side,venue,team]=Array.from(form.elements,e=>e.value);
  for(const row of b.rows){
   const v=Array.from(row.cells,c=>c.textContent);
   row.hidden=!!((lo&&+v[0]<+lo)||(hi&&+v[0]>+hi)||(hit&&v[5]!==hit)||
    (conf&&parseFloat(v[3])<+conf)||(side&&v[9]!==side)||(venue&&v[10]!==venue)||
    (team&&!v[1].toLowerCase().includes(team.toLowerCase())));
  }
 };
 form.onreset=()=>setTimeout(form.oninput,0);
}
"""
