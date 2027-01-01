"""Self-contained A2 total payout charts."""
from html import escape
import numpy as np
from .a2_report import aggregate


def charts(data):
    out = [
        """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Simulation stability · A2</title><style>
body{max-width:1040px;background:#f2f4ef;color:#143337;margin:auto;font:16px/1.5 system-ui;padding:3vw}
h1{font:48px Georgia;margin:0}h2{font-size:21px}section{background:white;padding:20px;border-radius:12px;margin:22px 0;overflow:auto}svg{width:100%;min-width:600px}text{font-size:13px;fill:#31474b}
td,th{padding:6px;text-align:right;font-variant-numeric:tabular-nums}th{font-size:14px}table{width:100%}
a{color:#006b64}summary{cursor:pointer}</style><body>
<b>PRIVATE RESEARCH / A2</b><h1>Simulation stability</h1><p>Total expected payout · Seven archived cases · Hover over markers for values. Lines connect measured settings.</p>
<a href="simulation-stability-research.md">Detailed Markdown tables</a>"""
    ]

    def plot(title, xlabel, ylabel, series):
        points = [p for _, ps in series for p in ps]
        xs, ys = zip(*points)
        low, high = min(0, min(ys)), max(0.01, max(ys))
        x = lambda a: 90 + 770 * (a - min(xs)) / max(0.001, max(xs) - min(xs))
        y = lambda a: 222 - 196 * (a - low) / (high - low)
        out.append(
            f'<section><h2>{title}</h2><p>{ylabel} · horizontal axis in {xlabel}</p><svg viewBox="0 0 920 272">'
        )
        for v in np.linspace(low, high, 5):
            out.append(
                f'<text x="76" text-anchor="end" y="{y(v)+4}">{v:.2f}</text><path stroke="#dce5e4" d="M90 {y(v)}H868"/>'
            )
        for v in np.linspace(min(xs), max(xs), 6):
            out.append(f'<text x="{x(v)}" y="246" text-anchor="middle">{v:.2f}</text>')
        legend = []
        for (name, ps), color in zip(series, ["#006e70", "#bd4922", "#7258bc", "#467b24"]):
            legend.append(f'<b style="color:{color}">● {name}</b>')
            coords = " ".join(f"{x(a)},{y(b)}" for a, b in ps)
            out.append(f'<polyline stroke="{color}" fill="none" stroke-width="2" points="{coords}"/>')
            for a, b in ps:
                out.append(
                    f'<circle cx="{x(a)}" cy="{y(b)}" r="5" fill="{color}"><title>{name} · {a:.3f}, {b:.4f}</title></circle>'
                )
        out.append("</svg>" + " &nbsp; ".join(legend) + "</section>")

    rows = aggregate([g for d in data for g in d["groups"] if g["n"] <= 20000])
    out.append(
        "<p>80 repetitions per model per budget including 20 in run 4. Regret pools repetitions. Hamming, search time and optimism weight cases equally. The smaller 50k subset appears in the case tables.</p>"
    )
    for title, ylabel, ix, cols in [
        (
            "Distance from the validation winner",
            "Final regret in payout units",
            1,
            [(8, "mean"), (10, "P90")],
        ),
        ("Pick instability", "Mean games differing across seed pairs", 1, [(6, "Hamming")]),
        ("Search cost and quality", "Mean final regret in payout units", 4, [(8, "mean")]),
        ("Apparent optimism", "Fit minus final payout units", 1, [(13, "optimism")]),
    ]:
        plot(
            title,
            "thousands of draws" if ix == 1 else "seconds",
            ylabel,
            [
                (
                    label + " " + metric,
                    [(r[ix] / (1000 if ix == 1 else 1), r[col]) for r in rows if r[0] == m],
                )
                for m, label in [("M1", "Legacy"), ("M2", "Pooled")]
                for col, metric in cols
            ],
        )
    plot(
        "Paired evaluation precision",
        "thousands of draws",
        "SE in payout units, one fixed Legacy pair per case",
        [
            (
                f"Run {d['run']}",
                [
                    (int(n) / 1000, v["se"])
                    for n, v in d["evaluation"]["M1"]["rows"]["total"]["precision"].items()
                ],
            )
            for d in data
            if d["run"] in (4, 7, 16)
        ],
    )
    for d in data:
        series = []
        for m in ("M1", "M2"):
            vals = [v["ev"] for v in d["evaluation"][m]["rows"]["total"]["scores"].values()]
            series.append(
                (f"{m} · n={len(vals)}", [(p, float(np.percentile(vals, p))) for p in range(0, 101, 5)])
            )
        plot(
            f"Run {d['run']} · distinct candidate pool",
            "percentiles",
            "Final payout units, M1 Legacy and M2 Pooled",
            series,
        )
        out.append(
            "<section><h2>Underdog selection frequency</h2><p>Across optimizer repetitions, not NFL outcome probabilities. Darker cells indicate more underdog selections.</p><table><tr><th>Dog vs favorite</th>"
        )
        groups = [g for g in d["groups"] if g["goal"] == "total" and g["model"] != "M5"]
        for g in groups:
            out.append(f'<th>{g["model"]}<br>{g["n"]//1000}k</th>')
        for i, (a, b) in enumerate(d["games"]):
            out.append(f"<tr><th>{escape(b)} vs {escape(a)}</th>")
            for g in groups:
                v = g["freq"][i]
                out.append(
                    f'<td style="background:rgba(0,98,102,{v});color:{"white" if v>.55 else "#112525"}">{v:.0%}</td>'
                )
        out.append("</table></section>")
    return "".join(out) + "</body></html>"
