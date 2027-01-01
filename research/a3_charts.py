"""Static, offline charts for total-payout results."""
from html import escape
import numpy as np
from .a3_report import group, main_rows, avg, summary


def charts(rows):
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>A3 · Policy comparisons</title><style>
body{background:#f6f4ee;color:#153f44;font:16px/1.5 system-ui;max-width:1100px;margin:auto;padding:3vw}
h1{font:46px Georgia;margin:0}section{background:white;border-radius:14px;padding:20px;margin:18px 0;overflow:auto}
text{font:13px system-ui;fill:#334446}svg{min-width:780px;width:100%}a{color:#005864}
</style><body><b>PRIVATE RESEARCH / A3</b><h1>Which candidates repay the extra search?</h1>
<p>Each method has 80 decisions per model across seven cases, with 20 in run 4. A is the single 20k winner. B and D split the same draw count into two or four blocks, retaining one and three per block respectively. C retains the indicated number from A. C5+ adds benchmarks.</p>
<p>Teal shows Legacy. Orange shows Pooled-history. All payout differences use final common draws. Hover for coordinates. Lines in the distribution panel describe dispersion across decisions, not confidence intervals.</p>
<a href="candidate-consolidation-research.md">Detailed tables and paired uncertainty</a>"""
    ]
    main = main_rows(rows)
    colors = ["#00746f", "#c45122"]

    def plot(title, xlabel, ylabel, points, labels=None, connect=False):
        xs = [a for _, _, a, b, _, _ in points]
        ys = [v for _, _, _, b, l, h in points for v in (l, b, h)]
        lo, hi = min(0, min(ys)), max(0.001, max(ys))
        x = lambda a: 85 + 830 * (a - min(xs)) / max(0.001, max(xs) - min(xs))
        y = lambda b: 292 - 250 * (b - lo) / (hi - lo)
        parts.append(
            f'<section><h2>{title}</h2><p>{ylabel} · horizontal axis in {xlabel}</p><svg viewBox="0 0 1000 350">'
        )
        for v in np.linspace(lo, hi, 6):
            parts.append(
                f'<text x="60" y="{y(v)+4}" text-anchor="end">{v:.2f}</text><path stroke="#d7e0de" d="M68 {y(v)}H955"/>'
            )
        parts.append(f'<path stroke="#637577" d="M68 {y(0)}H955"/>')
        for a in range(len(labels)) if labels else np.linspace(min(xs), max(xs), 6):
            label = labels[a] if labels else f"{a:.2f}"
            parts.append(f'<text text-anchor="middle" x="{x(a)}" y="320">{label}</text>')
        prev = {}
        for j, name, a, b, l, h in points:
            xx = x(a) + (j * 14 - 7 if labels else 0)
            c = colors[j]
            if connect and j in prev:
                parts.append(f'<path stroke="{c}" fill="none" d="M{prev[j]}L{xx} {y(b)}"/>')
            prev[j] = f"{xx} {y(b)}"
            parts.append(
                f'<path stroke="{c}" stroke-width="3" d="M{xx} {y(l)}V{y(h)}"/><circle fill="{c}" cx="{xx}" cy="{y(b)}" r="5"><title>{escape(name)} M{j+1} · {a:.3f}, {b:.3f} · {l:.3f} to {h:.3f}</title></circle>'
            )
            if labels is None:
                parts.append(f'<text x="{xx+5}" y="{y(b)+(-7 if j==0 else 16)}">{name}</text>')
        parts.append("</svg></section>")

    groups = group(main, lambda r: (r["m"], r["name"]))
    labels = list(dict.fromkeys(k for _, k in groups))
    for title, axis, fn in [
        ("Mean regret", "Payout units", lambda rs: avg(rs, "loss")),
        ("90th percentile regret", "Payout units", lambda rs: summary(rs)[9]),
        (
            "Costly recommendations",
            "Percent with regret above 10 units",
            lambda rs: 100 * sum(r["loss"] > 10 for r in rs) / len(rs),
        ),
        ("Improvement distribution", "Median and P10–P90 payout change vs A", None),
    ]:
        pts = []
        for (m, k), rs in groups.items():
            l, b, h = [fn(rs)] * 3 if fn else np.percentile([r["delta"] for r in rs], [10, 50, 90])
            pts.append((int(m[1]) - 1, k, labels.index(k), b, l, h))
        plot(title, "methods", axis, pts, labels)
    for field, title, axis in [
        ("seconds", "Cost and return", "seconds per decision"),
        ("hamming", "Pool diversity", "mean distinct-pair pick differences"),
    ]:
        pts = []
        for (m, k), rs in groups.items():
            b = avg(rs, "delta")
            pts.append((int(m[1]) - 1, k, avg(rs, field), b, b, b))
        plot(title, axis, "Mean payout change vs A", pts)
    pts = []
    for j, m in enumerate(("M1", "M2")):
        for idx, k in enumerate(("C3", "C5", "C10", "C20")):
            b = avg(groups[m, k], "delta")
            pts.append((j, k, idx, b, b, b))
    plot("Retained pool size", "ranked slates", "Mean payout change vs A", pts, ["3", "5", "10", "20"], True)
    for k in ("C5", "B4", "D4", "C20"):
        pts = []
        for j, m in enumerate(("M1", "M2")):
            for idx, n in enumerate((25000, 50000, 100000)):
                rs = [
                    r
                    for r in rows
                    if r["i"] in (4, 7, 16)
                    and r["o"] == "total"
                    and r["m"] == m
                    and r["name"].split("@")[0] == k
                    and r["budget"] == n
                ]
                b = avg(rs, "delta")
                pts.append((j, k, idx, b, b, b))
        plot(
            f"{k} validation budget · 40 decisions per model",
            "validation draws",
            "Mean payout change vs A",
            pts,
            ["25k", "50k", "100k"],
            True,
        )
    return "".join(parts) + "</body></html>"
