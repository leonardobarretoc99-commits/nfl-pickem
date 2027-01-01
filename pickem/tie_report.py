"""Render frozen score recommendations without recalculating probabilities."""
from html import escape
from .target_report import Report
from .domain import TEAM_NAMES

LABEL = {"B0": "Market", "B1": "Historical", "B2": "ATS cover", "B3": "Competitive"}


def charts(row, index):
    plots = row["plots"]
    u, v = row["scores"][row["use"]]
    n = max(60, u, v, max(max(h, a) for h, a, p in plots["B1"]))
    peak = max(p for grid in plots.values() for h, a, p in grid)
    x = lambda h: 48 + 300 * h / n
    y = lambda a: 330 - 300 * a / n
    line = row["yahoo"]
    prefix = f"tie{index}"
    buttons, panels, css = [], [], []
    for name, grid in plots.items():
        key = prefix + name
        buttons.append(
            f'<input type="radio" name="{prefix}" id="{key}" '
            f'{"checked" if name==row["use"] else ""}><label for="{key}">{LABEL[name]} </label>'
        )
        css.append(f"#{key}:checked ~ .{key}{{display:block}}")
        cells = "".join(
            f'<rect x="{x(h)-150/n:.2f}" y="{y(a)-150/n:.2f}" width="{300/n:.2f}" '
            f'height="{300/n:.2f}" fill="#58e4bc" opacity="{(p/peak)**.5:.3f}">'
            f"<title>Home {h} · Away {a} · {p:.3%}</title></rect>"
            for h, a, p in grid
        )
        ticks = "".join(
            f'<text x="{x(i)}" y="347">{i}</text><text x="27" y="{y(i)+4}">{i}</text>'
            for i in range(0, n + 1, 10)
        )
        panels.append(
            f"""<svg class="heat {key}" viewBox="0 0 390 372" fill="currentColor"
            text-anchor="middle" font-size="12" aria-label="{LABEL[name]} score probability">
            <rect x="45" y="27" width="306" height="306" fill="#182738"/>{cells}{ticks}
            <path d="M{x(max(line,0))} {y(max(-line,0))} L{x(min(n,n+line))} {y(min(n,n-line))}"
            stroke="#7ebaff" stroke-dasharray="4 2"/>
            <circle cx="{x(u)}" cy="{y(v)}" r="6" stroke="#ffc579" stroke-width="2" fill="none"/>
            <text x="190" y="17">Away · {escape(row["away"])} ↑</text><text x="190" y="367">Home · {escape(row["home"])} →</text></svg>"""
        )
    totals = {}
    for name in ("B1", "B3"):
        if name in plots:
            dist = totals[name] = {}
            for h, a, p in plots[name]:
                dist[h + a] = dist.get(h + a, 0) + p
    limit = max(max(totals["B1"]), sum(row["scores"]["B0"]), u + v)
    ceiling = max(max(d.values()) for d in totals.values())
    tx = lambda i: 52 + 600 * i / limit
    paths = []
    for name, color in [("B1", "#7ebaff"), ("B3", "#58e4bc")]:
        if name in totals:
            points = " ".join(
                f"{tx(i):.1f},{155-130*totals[name].get(i,0)/ceiling:.1f}" for i in range(limit + 1)
            )
            paths.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
    for t, color, dash in [(u + v, "#ffc579", "none"), (sum(row["scores"]["B0"]), "white", "4 4")]:
        paths.append(f'<path d="M{tx(t)} 15 V155" stroke="{color}" stroke-dasharray="{dash}"/>')
    ticks = "".join(f'<text x="{tx(i)}" y="173">{i}</text>' for i in range(0, limit + 1, 10))
    return f"""<div><style>.heat{{display:none;max-width:440px;width:100%}}{"".join(css)}</style>
    {"".join(buttons)}{"".join(panels)}
    <p>Brighter green means more probability. Hover for values. Gold ring marks the recommendation.
    Home covers below the dashed spread line, away above. Integer equality pushes.</p>
    <svg viewBox="0 0 675 196" fill="currentColor" font-size="12" text-anchor="middle">
    <text x="25" y="28">{ceiling:.1%}</text><text x="25" y="155">0%</text>
    <path d="M52 25 V155 H652" fill="none" stroke="currentColor"/>{ticks}{"".join(paths)}
    <text x="350" y="192">Total points</text></svg>
    <p>Blue B1 · {"Green B3" if "B3" in totals else "B3 unavailable"} · dashed white market · solid gold recommendation</p></div>"""


def render(data, html=False):
    try:
        return report(data or {}, html)
    except Exception as exc:
        return f"Score report unavailable ({type(exc).__name__})"


def report(data, html):
    doc = Report(html)
    doc.title("Yahoo tiebreakers")
    if not data or data.get("diagnostic"):
        doc.note(data.get("diagnostic") or "Unavailable in this revision.")
    doc.note("Verify submission availability on Yahoo. Local freezes are not verified Yahoo deadlines.")
    team_report(doc, data, html)
    games = data.get("games", [])
    if games:
        doc.note(
            "Recommended ATS slate, independent of saved entries. Enter manually only before lock. "
            "Yahoo compares total, home, then away for game 1 before game 2."
        )
        rows = []
        for i, g in enumerate(games, 1):
            if "use" in g:
                h, a = g["scores"][g["use"]]
                handicap = -g["yahoo"] if g["chosen"] == g["home"] else g["yahoo"]
                rows.append(
                    [
                        i,
                        f'{g["chosen"]} {handicap:+g}',
                        f'{TEAM_NAMES[g["home"]]} {h}',
                        f'{TEAM_NAMES[g["away"]]} {a}',
                        h + a,
                        g["lock"],
                    ]
                )
            else:
                doc.note(f'Game {i} · {g["away"]} at {g["home"]} · {g["error"]} · lock {g["lock"]}')
                if "scores" in g:
                    doc.note(f'Market only (home, away) {tuple(g["scores"]["B0"])}')
        if rows:
            doc.table(["Priority", "ATS", "Home", "Away", "Total", "Freeze (UTC)"], rows)
        if len(games) < 2:
            doc.note("Second designation unavailable.")
    c = data.get("context")
    if c:
        season = "unavailable until final period" if c["season"] is None else f'{c["season"]:.2%}'
        doc.note(
            f'Prize ties · weekly {c["weekly"]:.2%} · cumulative {season}. '
            f'{c["objective"]} · {c["n"]}/{c["draws"]} relevant draws · effective {c["ess"]:.0f}. '
            f'Mean prize range exposed {c["exposure"]:.2f} · mean objective weight {c["weight"]:.3f}. '
            "Effective draws reflect simulation precision. Forecast ranges below reflect score uncertainty."
        )
    elif games:
        doc.note("Competitive tie probabilities unavailable.")
    for i, g in enumerate(games, 1):
        if "use" not in g:
            continue
        use = g["use"]
        q = g["quote"]
        doc.title(f'{i} · {g["away"]} at {g["home"]} · {use}', 3)
        doc.note(
            f'{g["reason"]}. Predicted ATS result · {g["grade"]}. Market total {q["total"]:g} '
            f'({q["book"]}, snapshot {q["snapshot"]}). All expected errors evaluated under {use}.'
        )
        doc.table(
            ["Model", "Home", "Away", "Total", "Total MAE"],
            [[k + " " + LABEL[k], u, v, u + v, f'{g["mae"][k]:.3f}'] for k, (u, v) in g["scores"].items()],
        )
        doc.table(
            ["Distribution", "Mean total", "Median", "Home", "Away", "Home margin", "ATS cover"],
            [[k, *[f"{v:.2f}" for v in s[:-1]], f"{s[-1]:.2%}"] for k, s in g["stats"].items()],
        )
        if use == "B3":
            doc.note(
                f"Weighting shared outcomes by tie relevance moves ATS cover from "
                f'{g["stats"]["B1"][-1]:.1%} to {g["stats"]["B3"][-1]:.1%}. '
                "The discrete score medians can shift even when the total stays near market."
            )
        else:
            doc.note("B3 unavailable. B1 uses all outcomes without tie weighting.")
        if tuple(g["scores"][use]) != tuple(g["scores"]["B0"]):
            doc.note(
                "The rounded market split differs from the total-first medians of historical score pairs."
            )
        doc.note(
            use
            + " total probability · "
            + " · ".join(
                f"{k} {p:.2%}" for k, p in zip(("exact", "within 1", "within 3", "within 7"), g["within"])
            )
        )
        if html:
            doc.parts.append(charts(g, i))
    doc.title("Frozen predictions", 3)
    done = [s for s in data.get("settled", []) if "errors" in s]
    doc.note(
        f'{len(done)} settled · {len(data.get("settled",[]))-len(done)} pending. '
        "Actual Yahoo score submissions unavailable."
    )
    if done:
        rows = []
        for model in ("production", "B0", "B1", "B2", "B3"):
            values = [s["errors"][model] for s in done if model in s["errors"]]
            if values:
                rows.append([model, len(values), *[f"{sum(map(abs,x))/len(x):.2f}" for x in zip(*values)]])
        doc.table(["Model", "Games", "Home MAE", "Away MAE", "Total MAE"], rows)
    return doc.render()


def team_report(doc, data, html):
    info = data.get("teams", {})
    doc.title("Most and fewest points", 3)
    if "keys" in info:
        doc.note(
            f'{len(info["quotes"])} priced + {len(info["completed"])} completed of {len(info["keys"])} games. '
            f'Local freeze {info["freeze"]}.'
        )
    if "highest" not in info:
        doc.note(info.get("error", "Weekly scores unavailable") + " · " + ", ".join(info.get("missing", [])))
    else:
        doc.note(
            f'{info["draws"]:,} shared draws. Includes co-leaders. Yahoo grading of tied teams unverified. '
            "SE measures Monte Carlo noise only. Recommendations use unconditional probabilities."
        )
        doc.table(
            ["Question", "Recommendation", "Probability", "Expected points"],
            [
                [label.title(), TEAM_NAMES[r["team"]], f'{r["p"]:.2%}', f'{r["mean"]:.1f}']
                for label in ("highest", "lowest")
                for r in [info[label][0]]
            ],
        )
        for label in ("highest", "lowest"):
            rows = info[label]
            doc.title(label.title(), 4)
            doc.table(
                ["Team", "Including ties", "Outright", "Points", "SE", "Competitive"],
                [
                    [
                        TEAM_NAMES[r["team"]],
                        f'{r["p"]:.2%}',
                        f'{r["solo"]:.2%}',
                        f'{r["mean"]:.1f}',
                        f'{r["se"]:.2%}',
                        "—" if r["conditional"] is None else f'{r["conditional"]:.2%}',
                    ]
                    for r in rows[:6]
                ],
            )
            if html:
                doc.parts.append(
                    "".join(
                        f'<div>{r["team"]} <span style="display:inline-block;background:#58e4bc;height:10px;width:{70*r["p"]:.2f}%"></span> {r["p"]:.1%}</div>'
                        for r in rows[:6]
                    )
                )
            if rows[0]["conditional"] is not None:
                best = max(rows, key=lambda r: r["conditional"])
                doc.note(
                    f'Weighting shared scores toward objective-relevant ties favors {best["team"]} '
                    f'({best["conditional"]:.2%} versus {best["p"]:.2%} unconditional).'
                )
            else:
                doc.note("Insufficient effective tie draws for competitive comparison.")
    history = data.get("team_history", [])
    if history:
        doc.table(
            ["Settled week", "Highest forecast", "Highest actual", "Lowest forecast", "Lowest actual"],
            [
                [
                    r["week"],
                    r["highest"]["team"],
                    ", ".join(r["highest"]["winners"]),
                    r["lowest"]["team"],
                    ", ".join(r["lowest"]["winners"]),
                ]
                for r in history
            ],
        )
