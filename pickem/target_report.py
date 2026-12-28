"""Private, side-by-side competitive diagnostics from saved summaries."""
from pathlib import Path

from html import escape
from .journal import encode


class Report:
    """Render plain cells to Markdown and script-free dashboard HTML."""
    def __init__(self, html=False):
        self.html = html
        self.parts = []

    def title(self, text, level=2):
        self.parts.append(f"<h{level}>{escape(text)}</h{level}>" if self.html else "#" * level + " " + text)

    def note(self, text):
        self.parts.append(f"<p>{escape(text)}</p>" if self.html else text)

    def table(self, headings, rows):
        if self.html:
            from .dashboard import table
            self.parts.append(table([escape(x) for x in headings],
                                    [[escape(str(x)) for x in row] for row in rows]))
        else:
            from .opponent_reports import table
            lines = []
            table(lines, headings, rows)
            self.parts.append("\n".join(lines))

    def render(self):
        return "\n\n".join(self.parts) + "\n"


def pct(x):
    return "—" if x is None else f"{x:.2%}"


def interval(d):
    if not d:
        return "Locked"
    lo, hi = d["mc_95"]
    return f"{d['difference']:+.2f} [{lo:+.2f}, {hi:+.2f}]"


def feasibility(b):
    lines = []
    for goal, threshold in (("Catch", 0), ("Beat", 1)):
        needed = threshold - b["gap"]
        if b["best"] < threshold:
            lines.append(f"{goal} is mathematically impossible. Best possible final gap {b['best']:+}.")
        elif needed > 0:
            lines.append(f"{goal} requires at least {needed} net points gained.")
        else:
            lines.append(f"{goal} allows at most {-needed} net points lost.")
    return " ".join(lines)


def render(data, result, html=False):
    doc = Report(html)
    opt, b, best = result["options"], result["bounds"], result["rows"][0]
    scope, objective = opt["scope"], opt["objective"]
    doc.title(f"Week {data['week']} · {scope} {objective} · {result['name']} (ID {opt['id']})", 1)
    if data.get("synthetic"):
        doc.note("Synthetic example. All inputs are fictional.")
    doc.note(f"Profile {opt['profile']} · {data['league']['season']} season · revision {data['revision']} · "
             f"model run {data['run_id']} · cutoff {data['cutoff']}. Offline simulation replay. "
             "Locks and recommendations reflect that cutoff and may have expired.")
    doc.title("Targeted slate · " + (" + ".join(best["slate"]) or "No editable picks"))
    doc.note(f"Catch {pct(best['catch'])} · strictly beat {pct(best['beat'])} · tie {pct(best['tie'])} · "
             f"full-field first {pct(best['first'])} · total EV {best['total']:,.2f}.")
    doc.note(f"Your points {b['own']} · opponent {b['target']} · gap {b['gap']:+}. "
             f"Maximum gains from locked games {b['locked']}, editable games {b['editable']}, "
             f"future games {b['future']}. " + feasibility(b))
    doc.note("Gain one when only you score, lose one when only the rival scores. Pushes and same-side "
             "picks add no relative points. A simulated zero alone does not establish impossibility.")
    if b["best"] < int(objective == "beat"):
        doc.note("Every slate fails the selected goal. The displayed search tie has no target advantage. "
                 "Review the total EV benchmark instead.")
    doc.title("Independent evaluation")
    doc.note("Catch includes ties. Beat requires strictly more points. Neither predicts a head-to-head "
             "tiebreak. First divides tied ranks uniformly across the full field. Any prize counts a positive "
             "split in the selected scope. Total EV includes later weekly prizes. The targeted slate may cost EV.")
    doc.note("Δ is targeted minus row for the selected points objective, in percentage points. "
             "Brackets show unadjusted paired 95% Monte Carlo intervals, conditional on the model. "
             "They exclude model and selection uncertainty. Rare events can yield zero-width intervals.")
    doc.table(["Editable picks", "Strategy", "Catch", "Beat", "Tie", "First", "Any prize",
               "Weekly EV", "Season EV", "Total EV", "Mean gap", "Δ pp [95%]"], [
        [" + ".join(row["slate"]) or "Fixed", ", ".join(row["names"]) or "Candidate",
         *[pct(row[k]) for k in ("catch", "beat", "tie", "first", "prize")],
         *[f"{row[k]:,.2f}" for k in ("weekly", "season", "total")], f"{row['gap']:+.3f}",
         interval(row["delta"])] for row in result["rows"]
    ])
    doc.title("Game matchups")
    doc.note("F and D denote favorite and underdog. The first two rival percentages condition on submission. "
             "The next three include non-submission. Locked picks are observed. Gain and loss use joint "
             "draws. Switch Δ is recommended minus flipped, holding all other choices fixed.")
    for g in data["games"]:
        if g["key"] not in result["games"]:
            continue
        row = result["games"][g["key"]]
        labels = [g["favorite"], g["dog"], "Push"]
        p = data["replay"]["games"][g["key"]]["probabilities"]
        fav, sub = row["fav"], row["submission"]
        line = "Off" if g["spread"] is None else f"{-g['spread']:+g}"
        doc.title(f"{labels[0]} vs {labels[1]} · Yahoo favorite {line} · "
                  f"{g['status']} · {row['choice'] or 'no entry'}", 3)
        doc.note(f"Cover F / D / push {' / '.join(map(pct, p))}. "
                 f"Rival {'forecast' if row['switch'] else 'revealed'} F / D given entry "
                 f"{pct(fav)} / {pct(1-fav if fav is not None else None)}. "
                 f"Unconditional F / D / blank {pct(sub * (fav or 0))} / {pct(sub * (1-(fav or 0)))} / "
                 f"{pct(1-sub)}.")
        doc.note(f"Gain {pct(row['gain'])} · loss {pct(row['loss'])} · switch Δ pp {interval(row['switch'])}.")
        if row["switch"]:
            other = g["dog"] if row["choice"] == g["favorite"] else g["favorite"]
            doc.note(f"Taking {other} instead gives {pct(row['other_gain'])} chance to gain a point. "
                     "A cover only gains ground when the rival does not also score.")
    doc.title("Search and evidence")
    if result.get("fallback"):
        doc.note(f"Automatic search used coordinate because {result['fallback']}.")
    doc.note(f"Requested {opt['search']} · {result['possible']:,} possible slates · "
             f"{opt['training']:,} optimization draws (seed {opt['seed']}) · "
             f"{opt['draws']:,} evaluation draws (seed {opt['seed'] + 1}). "
             "Exhaustive covers every mask on the search sample. Coordinate is local. "
             "All exhaustive candidates are displayed up to six editable games, otherwise only recommendations and benchmarks.")
    doc.table(["Objective", "Effective search", "Scored", "Exhaustive"], [
        [k, v["method"], v["count"], "Yes" if v["method"] == "exhaustive" else "No"]
        for k, v in sorted(result["searches"].items())
    ])
    doc.note(f"Opponent model {opt['model']} · engine {data['assumptions']['engine']} · "
             f"opponent digest {data['assumptions'].get('opponent')} · analysis {opt['code']}. "
             "Season projections use the existing shared abstract games and full future user participation.")
    if opt["model"] == "pooled-history":
        doc.note("Pooled training and fallback " + encode(data["replay"]["metadata"]))
    for key in ("sources", "odds", "history_sources", "future", "issues"):
        doc.note(key.replace("_", " ").title() + " " + encode(data[key]))
    if not html:
        return doc.render()
    css = Path(__file__).with_name("dashboard.css").read_text()
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
            'content="width=device-width,initial-scale=1"><title>Targeted analysis</title>'
            f'<style>{css}main{{overflow-wrap:anywhere}}</style><body><main>{doc.render()}</main></body></html>')
