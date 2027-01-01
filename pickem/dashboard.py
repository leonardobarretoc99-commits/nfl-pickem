"""Offline, script-free dashboard. Render only the stored report contract."""
from html import escape
from pathlib import Path

from .domain import utc
from .update import atomic_write

PALETTE = ("#58e4bc", "#7ebaff", "#ffc579", "#f194af", "#b3a4fb", "#77dce6", "#eca871", "#fafbff")
PAGES = {
    "index": "League outlook",
    "rivals": "Rival intelligence",
    "picks": "Selection map",
    "strategies": "Strategy results",
    "monitor": "Operations",
}
DASH = "—"


def e(value):
    return escape(str(value)) if value is not None else DASH


def date(t):
    return utc(t).strftime("%d %b %Y · %H:%M UTC") if t else DASH


def pct(x):
    return DASH if x is None else f"{x:.1%}"


def cash(x):
    return DASH if x is None else f"${x:,.2f}"


def change(x, previous):
    if previous is None or x is None:
        return ""
    diff = (x - previous) * 100
    return f'<span class="{"up" if diff >= 0 else "down"}">{diff:+.1f} pp</span>'


def table(headings, rows, cls=""):
    head = "".join(f"<th>{h}</th>" for h in headings)
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>" for row in rows)
    return (
        (
            f'<div class="scroll"><table class="{cls}"><thead><tr>{head}</tr></thead><tbody>{body}'
            "</tbody></table></div>"
        )
        if body
        else "<p>No eligible observations at this cutoff.</p>"
    )


def stats(items):
    return (
        '<div class="stats">'
        + "".join(
            f'<article><span class="kicker">{e(label)}</span><div class="number">{e(value)}</div>'
            f"<small>{e(detail)}</small></article>"
            for label, value, detail in items
        )
        + "</div>"
    )


def bar(value, color=0):
    if value is None:
        return DASH
    return (
        f'<div class="bar"><div class="track"><div class="fill" style="width:{value*100:.2f}%;'
        f'background:{PALETTE[color]}"></div></div><b>{pct(value)}</b></div>'
    )


def graph(labels, series, *, percent=False):
    """Inline SVG plus an accessible numeric table, with equally spaced observations."""
    if not labels:
        return "<p>Waiting for the first eligible observation.</p>"
    count = len(labels)
    values = [v for _, a in series for v in a]
    low = 0 if percent else min(values)
    high = max(0.1, max(values) * 1.09) if percent else max(values) + 1
    high = min(1, high) if percent else high
    fmt = lambda n: pct(n) if percent else f"{n:g}"
    x = lambda i: 74 + (844 * i / (count - 1) if count > 1 else 422)
    y = lambda v: 224 - (v - low) * 192 / (high - low)
    parts = ['<div class="legend">']
    for i, (name, _) in enumerate(series):
        parts.append(f'<span><i class="dot" style="background:{PALETTE[i%8]}"></i>{e(name)}</span>')
    parts.append(
        '</div><div class="scroll"><svg class="graph" viewBox="0 0 980 268" aria-label="Trend chart">'
    )
    for i in range(5):
        tick = low + (high - low) * i / 4
        parts.append(
            f'<path d="M74 {y(tick)}H918" stroke="#314055" stroke-dasharray="4 5"/>'
            f'<text x="4" y="{y(tick)+4}" font-size="12" fill="#a2b2ca">{fmt(tick)}</text>'
        )
    for i in sorted({round(j * (count - 1) / min(count, 7)) for j in range(min(count, 7) + 1)}):
        parts.append(
            f'<text x="{x(i)}" y="252" text-anchor="middle" fill="#b7c6dc" font-size="12">'
            f"{e(labels[i])}</text>"
        )
    for k, (label, data) in enumerate(series):
        color = PALETTE[k % 8]
        points = " ".join(f"{x(i)},{y(v)}" for i, v in enumerate(data))
        if k == 0 and count > 1:
            parts.append(f'<polygon points="74,224 {points} 918,224" fill="{color}" opacity=".065"/>')
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="3" stroke-linejoin="round"/>'
        )
        for i, v in enumerate(data):
            parts.append(
                f'<circle cx="{x(i)}" cy="{y(v)}" r="{4 if count<50 else 2}" fill="{color}">'
                f"<title>{e(label)} · {e(labels[i])} · {fmt(v)}</title></circle>"
            )
    parts.append("</svg></div><details><summary>View chart values</summary>")
    parts.append(
        table(
            ["Observation"] + [e(label) for label, _ in series],
            [[e(label)] + [fmt(a[i]) for _, a in series] for i, label in enumerate(labels)],
        )
    )
    return "".join(parts) + "</details>"


def matchup(g):
    line = "Off" if g["spread"] is None else f'−{g["spread"]:g}'
    return f'<b>{e(g["favorite"])} {e(line)}</b> · {e(g["dog"])}'


def objective_value(metrics, objective):
    if objective.startswith("weighted:"):
        return f'{float(objective.split(":")[1])*metrics["weekly_ev"]+metrics["season_ev"]:.2f} preference points'
    if objective == "accuracy":
        return f'{metrics["accuracy"]:.2f} pts'
    if objective.endswith(("-first", "-prize")):
        return pct(metrics.get(objective.replace("-prize", "-any").replace("-", "_")))
    return cash(metrics[objective + "_ev"])


def overview(d):
    p, m = d["position"], d["metrics"]
    out = stats(
        [
            ("Season rank", f'#{p["rank"]} / {p["entries"]}', "Shared points rank"),
            ("Points", p["points"], f'{p["gap"]:+} to leader'),
            ("This week", f'#{p["weekly_rank"]}', f'{p["weekly_points"]} pts'),
            ("Remaining", p["remaining"], "Including locked games"),
        ]
    )
    out += f'<p class="note">Yahoo Weekly Performance · #{p["official"]} with {p["official_points"]} points. Current totals use Group Picks plus prior periods.</p>'
    if m:
        out += '<div class="grid">'
        for scope, title in (("season", "Season"), ("weekly", "Week")):
            prev = d.get("previous") or {}
            prior = prev.get("metrics") or {} if scope == "season" or prev.get("week") == d["week"] else {}
            key = scope + "_any"
            out += (
                f'<article><div class="spread"><h2>{title} prize</h2><span class="tag">Any positive payout</span></div>'
                f'<div class="top"><span class="hero mint">{pct(m[key])}</span>{change(m[key],prior.get(key))}</div>'
            )
            for i, rank in enumerate(("first", "second"), 1):
                key = scope + "_" + rank
                out += f'<div class="line"><span>{rank.title()} place</span>{bar(m[key],i)} {change(m[key],prior.get(key))}</div>'
            out += f'<small>Expected payout · {cash(m[scope+"_ev"])}</small></article>'
        out += (
            '</div><p class="note">First and second divide tied ranks equally. Any prize counts draws with a positive split, '
            "including ties across the payout boundary. Changes use the preceding comparable projection. Weekly changes stay within this week.</p>"
        )
        out += stats(
            [
                ("Week + season", cash(m["combined_ev"]), "Excludes later weeks"),
                ("Later weeks", cash(m["future_weekly_ev"]), "Future weekly prizes"),
                ("Total EV", cash(m["total_ev"]), "All simulated prizes"),
                (
                    "Objective",
                    objective_value(m, d["assumptions"]["objective"]),
                    e(d["assumptions"]["objective"]),
                ),
            ]
        )
    else:
        out += '<p class="note">Projection unavailable. No substitute prices were used.</p>'
    history = d.get("history", [])
    if history:
        out += "<section><h2>Season trajectory</h2><p>Successive projections · equal spacing by observation · same model, rules and objective</p>"
        out += graph(
            [f'W{x["week"]} · {x["at"][5:10]}' for x in history],
            [
                (name, [x["values"]["season_" + key] for x in history])
                for key, name in zip(("any", "first", "second"), ("Any prize", "First", "Second"))
            ],
            percent=True,
        )
        recent = [x for x in history if x["week"] == d["week"]]
        if recent:
            out += (
                "<details><summary>Weekly prize trajectory</summary>"
                + graph(
                    [x["at"][5:16].replace("T", " ") for x in recent],
                    [("Weekly prize", [x["values"]["weekly_any"] for x in recent])],
                    percent=True,
                )
                + "</details>"
            )
        out += "</section>"
    if d.get("optimization"):
        from .reports import optimization_report
        out += "<section>" + optimization_report(d["optimization"], d["assumptions"]["objective"], html=True) + "</section>"
    out += "<section><h2>Slate at cutoff</h2><p>Historical snapshot. Check the deadline and current Yahoo status before acting.</p>"
    out += table(
        ["Favorite · dog", "Lock UTC", "State", "Model at cutoff", "Saved", "ATS result"],
        [
            [
                matchup(g),
                date(g["lock"]),
                e(g["status"]),
                e(g["chosen"]),
                e(g["saved"] or g["saved_state"]),
                e(g["winner"]),
            ]
            for g in d["games"]
        ],
    )
    return out + "</section>"


def relevant(d, scope):
    return sorted(
        [r for r in d["rivals"] if r[scope]["show"]], key=lambda r: (-r[scope]["relevance"], r[scope]["rank"])
    )


def rivals(d):
    out = (
        '<p class="note">Relevance is the fraction of Highest Cover pilot draws in which removing this rival '
        "improves your split payout. All opponents remain in the optimizer. Season includes everyone level or ahead.</p>"
    )
    for scope in ("season", "weekly"):
        people = relevant(d, scope)
        out += f'<section><h2>{scope.title()} rivals · {len(people)}</h2><p>Strictly ahead means you finish with more points. Relevance threshold {pct(d["assumptions"]["threshold"])}.</p>'
        rows = []
        for r in people:
            s = r[scope]
            rows.append(
                [
                    f'<b>{e(r["name"])}</b><small>#{s["rank"]} · {s["points"]} pts ({s["gap"]:+})</small>',
                    bar(s["beat"]),
                    pct(s["tie"]),
                    pct(r["season"]["relevance"]),
                    pct(r["weekly"]["relevance"]),
                    *[pct(r[k]) for k in ("favorite", "consensus", "home", "ats")],
                    r["n"],
                    r["graded"],
                ]
            )
        out += table(
            [
                "Rival",
                "You ahead",
                "Tie",
                "Season rel.",
                "Week rel.",
                "Fav.",
                "Consensus",
                "Home",
                "ATS",
                "Picks",
                "Graded",
            ],
            rows,
        )
        out += "</section>"
    return (
        out
        + '<p class="note">Profiles use earlier revealed selections. ATS excludes pushes. Consensus omits absent or evenly split national shares.</p>'
    )


def heat(d):
    people = [r for r in d["rivals"] if r["season"]["show"] or r["weekly"]["show"]]
    out = (
        '<p class="note">Probability of selecting the Yahoo favorite given submission. These are opponent choices, '
        "not cover odds. Outlined cells show revealed picks with their pre-lock forecast underneath.</p>"
        '<section><h2>Field preferences</h2><div class="legend"><span class="down">Underdog</span> · 50% neutral · '
        '<span class="mint">Favorite</span></div>'
    )
    rows = []
    for g in d["games"]:
        row = [matchup(g) + f'<small>{e(g["status"])}</small>', e(g["chosen"] or g["saved"])]
        for rival in people:
            c = g["cells"].get(rival["id"], {})
            p = c.get(d["assumptions"]["model"])
            state = c.get("state", "unknown")
            if state in ("actual", "no entry"):
                row.append(
                    f'<div class="actual"><b>{e(c.get("team") or state)}</b><small>Pre {pct(p)}</small></div>'
                )
            else:
                rgb = "27,174,141" if (p or 0) >= 0.5 else "218,87,123"
                alpha = 0 if p is None else min(0.82, abs(p - 0.5) * 1.9)
                row.append(
                    f'<div style="padding:9px;background:rgba({rgb},{alpha:.3f});border-radius:6px">'
                    f'<b>{pct(p)}</b><small>{e(state)}</small></div>'
                )
        rows.append(row)
    return (
        out
        + table(["Matchup", "Your side"] + [e(r["name"]) for r in people], rows, "heat")
        + (
            "<p>Hidden = masked. Unknown = unconfirmed cell. No entry = blank after reveal. "
            "A dash means no eligible forecast. Your side shows the recommendation while open and the saved side after lock.</p></section>"
        )
    )


def span(pair, money=False):
    if not pair:
        return DASH
    values = list(dict.fromkeys(cash(x) if money else str(x) for x in pair))
    return "–".join(values)


def leaders(group):
    by_policy = {}
    for row in group["rows"]:
        by_policy.setdefault(row["policy"], []).append(row)
    return sorted(by_policy.items(), key=lambda x: -x[1][-1]["total"])


def strategies(d):
    out = '<p class="note">Separate inception balances and evaluation boundaries by cohort. Actual uses observed choices. Prize ranges are hypothetical and do not confirm payments.</p>'
    if not d["cohorts"]:
        return (
            out
            + "<section><h2>No active cohort</h2><p>Enrollment takes effect prospectively at a complete pre-lock boundary.</p></section>"
        )
    for group in d["cohorts"]:
        ordered = leaders(group)
        out += (
            f'<section><h2>Cohort {group["id"]} · from week {group["start"]}</h2>'
            f'<p>Opening balance {group["opening"]} · policy {e(group["version"][:12])}</p>'
        )
        if group["warnings"]:
            out += '<p class="note">Provisional · ' + " · ".join(e(w) for w in group["warnings"]) + "</p>"
        labels = ["Opening"] + [f'W{r["week"]}' for r in ordered[0][1]]
        out += graph(
            labels, [(name, [group["opening"]] + [r["total"] for r in rows]) for name, rows in ordered]
        )
        board = []
        for name, rows in ordered:
            last = rows[-1]
            hits = sum(x["points"] for x in rows)
            graded = hits + sum(x["incorrect"] for x in rows)
            prizes = [x["weekly_prize"] for x in rows if x["weekly_prize"]]
            total = [sum(pair[i] for pair in prizes) for i in (0, 1)] if prizes else None
            board.append(
                [
                    e(name)
                    + ("<small>Observed</small>" if name == "actual" else "<small>Hypothetical</small>"),
                    last["total"],
                    pct(hits / graded if graded else None),
                    graded,
                    sum(x["missing"] for x in rows),
                    f'{last["archived"]}/{last["slate_size"]}' if last.get("archived") is not None else DASH,
                    span(last["total_rank"]),
                    span(total, True),
                    span(last["season_prize"], True),
                ]
            )
        out += table(
            [
                "Strategy",
                "Points",
                "ATS",
                "Graded",
                "Missing",
                "Archived now",
                "Rank",
                "Settled weeks",
                "Season prize",
            ],
            board,
        )
        out += "<p>Missing counts processed locks. Archived now includes eligible selections in the current period. Unresolved prizes are excluded.</p></section>"
    return out


def monitor(d):
    h, q = d["health"], d["quality"]
    out = stats(
        [
            ("Run duration", h["duration"], date(h["started"])),
            ("Yahoo exports", h["accepted"], f'{h["rejected"]} rejected · lifetime'),
            ("Odds coverage", h["odds"], "Pending games"),
            ("API credits", h["quota"], "Last reported balance"),
        ]
    )
    out += (
        "<section><h2>Pipeline health</h2>"
        + table(
            ["Checkpoint", "Observation"],
            [
                ["Last success", date(h["success"])],
                ["Latest job", e(h.get("recent", "Synthetic run"))],
                ["Reconciliation", e(h["checks"])],
                ["Missing history", e(h["missing"])],
                ["Ledger tracking", e(h["tracking"])],
                ["Publication", e(h["publication"])],
                ["Email ledger", e(h["mail"])],
                *[[e(name), date(value)] for name, value in d["observed"].items()],
            ],
        )
        + "</section>"
    )
    out += (
        "<section><h2>Prospective model quality</h2>"
        f'<p>{q["weeks"]} periods. '
        "Earlier retrospective research is excluded. Small samples give weak evidence.</p>"
    )
    rows = [
        [
            e(name),
            m["n"],
            *[f"{m[k]:.4f}" if k in m else DASH for k in ("log_loss", "brier")],
            pct(m.get("accuracy")),
            pct(m.get("predicted")),
            pct(m.get("actual")),
        ]
        for name, m in q["models"].items()
    ]
    out += (
        table(
            ["Choice model", "Picks", "Log loss", "Brier", "Accuracy", "Mean favorite forecast", "Observed"],
            rows,
        )
        + "</section>"
    )
    for name, result in [*q["models"].items(), *((f"Cover · cohort {k}", v) for k, v in q["cover"].items())]:
        out += f'<section><h2>{e(name)} calibration · {result["n"]} observations</h2>'
        if result["n"] >= 30:
            out += table(
                ["Bin size", "Forecast", "Observed"],
                [[b["n"], bar(b["predicted"]), bar(b["actual"], 1)] for b in result["calibration"]],
            )
        else:
            out += "<p>At least 30 observations required for the grouped chart.</p>"
        out += "</section>"
    return out


RENDER = dict(
    index=overview, rivals=rivals, picks=heat, strategies=strategies, monitor=monitor
)


def render(d, page):
    from .competitive import render as comparison
    from .tie_report import render as scores
    css = Path(__file__).with_name("dashboard.css").read_text()
    nav = "".join(
        f'<a href="{key}.html" {"aria-current=page" if page==key else ""}>{label}</a>'
        for key, label in PAGES.items()
    )
    a = d["assumptions"]
    badge = "Synthetic demo" if d["synthetic"] else "Archived projection"
    status = "Final scores" if d["status"] == "final" and not d["issues"] else "Provisional"
    info = e(" · ".join(d["issues"]))
    name = e(d["league"]["name"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{PAGES[page]} · {name}</title><style>{css}</style></head><body><main>
<header><div class="brand"><svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="11" fill="#58e4bc"/>
<path d="M9 28V19M16 28V12M23 28V19M30 28V8" stroke="#0a1725" stroke-width="4"/></svg> PICK’EM / NFL</div>
<div class="top"><b>{name}</b><span class="tag gold">{badge}</span></div></header>
<nav>{nav}</nav><div class="spread"><span class="kicker">{d['league']['season']} season &nbsp; / &nbsp; Week {d['week']:02}</span>
<span class="tag">{status} · {e(d['status'])}</span></div><h1>{PAGES[page]}</h1>
<p>Data cutoff {date(d['cutoff'])} &nbsp; · &nbsp; Generated {date(d['generated'])} &nbsp; · &nbsp; {e(a['model'])} / {e(a['engine'][:10])}</p>
{f'<p class="note">{info}</p>' if info else ''}
{RENDER[page](d)}
{scores(d.get("tiebreakers"), True) if page=="index" else ""}
{comparison(d.get("competition"), True) if page=="index" else ""}
<footer>Revision {e(d.get('revision'))} · Previous comparable revision {e(d.get('prior'))} · Decision run {e(d['run_id'])} · {a['draws']:,} evaluation draws · {e(a['objective'])} objective · All payout figures are estimates in configured currency.
<br>Sources {e(d['sources'])} · Model {e(a.get('opponent','')[:12])} · {e(a.get('fallback') or "No model fallback")}</footer>
</main></body></html>"""


def publish(d, directory):
    for key in PAGES:
        atomic_write(directory / (key + ".html"), render(d, key), replace=True)
    return directory / "index.html"
