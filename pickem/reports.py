"""Readable Markdown exports with enough context to reproduce each estimate."""
from datetime import datetime
from zoneinfo import ZoneInfo


def money(x):
    return f"{x:,.1f}"


def pct(x):
    return f"{x:.1%}" if x is not None else "—"


def local(timestamp):
    if timestamp is None:
        return "Unknown"
    return datetime.fromisoformat(timestamp).astimezone(ZoneInfo("America/Mexico_City")).strftime("%b %d %H:%M")


def decision_warnings(overall, games):
    units = overall.get("diagnostic_units", "picks" if overall["objective"] == "accuracy" else "payout units")
    optimization = overall.get("optimization")
    if optimization and optimization["comparison"]["difference"] < 0:
        lead = -optimization["comparison"]["difference"]
        yield (f"The original optimization winner leads by {lead:,.4f} {units} in final evaluation. "
               "The recommendation follows independent validation.")
    for name, metrics in overall["baselines"].items():
        comparison = metrics.get("difference", {})
        if comparison.get("benchmark_ahead"):
            status = ("unadjusted 95% interval excludes zero" if comparison["excludes_zero"]
                      else "inconclusive at unadjusted 95%")
            yield (f"{name.title()} leads by {comparison['absolute_difference']:,.4f} {units} "
                   f"in independent evaluation ({status}).")
    for game, row in games.items():
        if row.get("negative_increment"):
            yield (f"{game}: switching {row['chosen']} to {row['alternative']} improves the evaluation "
                   f"estimate by {-row['delta']['difference']:,.4f} {units}.")


def optimization_report(details, objective, *, html=False):
    """Use the same saved estimates for the decision export and League outlook."""
    from .target_report import Report

    d = details
    doc = Report(html)
    doc.title("Optimization diagnostics")
    doc.note(f"Requested {d['requested_mode']} · {d['requested_search']} search. "
             f"Effective {d['effective_mode']} · {d['effective_search']} search. "
             f"Evaluated {d['evaluated']:,} of {d['possible']:,} possible slates. "
             f"Retained {d['retained']:,} distinct candidates.")
    if d["fallback"]:
        doc.note(f"Automatic search used coordinate because {d['fallback']}.")
    doc.table(("Stage", "Draws", "Seed", "Seconds"), [
        (label, f"{d[key + '_draws']:,}", d[key + "_seed"] if d[key + "_seed"] is not None else "—",
         f"{d[key + '_seconds']:.3f}")
        for label, key in (("Optimization", "optimization"), ("Validation", "validation"),
                           ("Independent final evaluation", "evaluation"))
    ])
    rows = d["candidates"]
    original = rows[0]
    chosen = rows[d["selected_rank"] - 1]
    consolidated = d["effective_mode"] == "consolidated"
    label = "Original optimization winner" if d["optimization_draws"] else "Direct marginal solution"
    doc.note(f"{label} · {' '.join(original['slate'])}. Independent {objective} estimate {original['final']:,.4f}.")
    if consolidated:
        doc.note(f"Validation winner · original rank {chosen['rank']} · {' '.join(chosen['slate'])}. "
                 f"Independent total EV {chosen['final']:,.4f}.")
        switches = ", ".join(f"{r['original']} → {r['selected']}" for r in d["changes"])
        doc.note("Changed games · " + (switches or "None"))
        pair = d["comparison"]
        lo, hi = pair["mc_95"]
        doc.note(f"Final EV difference, validation winner minus original · {pair['difference']:+,.4f} "
                 f"· paired 95% Monte Carlo interval [{lo:+,.4f}, {hi:+,.4f}].")
        if pair["difference"] < 0:
            doc.note("The original winner scored higher in final evaluation. The validation choice stands.")
        doc.table(("Rank", "Slate", "Sampled EV", "Validation EV", "Final EV", "Decision"), [
            (r["rank"], " ".join(r["slate"]), f"{r['optimization']:,.4f}", f"{r['validation']:,.4f}",
             f"{r['final']:,.4f}", "Selected" if r["selected"] else "—") for r in rows
        ])
        doc.note("Optimization ranks the shortlist. Validation selects the slate. Final evaluation is for reporting.")
    elif original["optimization"] is not None:
        factor = 100 if objective.endswith(("-prize", "-first")) else 1
        doc.note(f"Sampled objective {factor * original['optimization']:,.4f}. "
                 "The optimization winner went directly to independent evaluation.")
    if objective.endswith(("-prize", "-first")):
        doc.note("Objective values are in percentage points.")
    doc.note("Monte Carlo intervals measure simulation uncertainty conditional on the NFL and opponent forecasts. "
             "Forecast uncertainty lies outside these intervals.")
    if objective.startswith("weighted:"):
        doc.note("Optimization uses preference points. Unweighted monetary payouts appear separately.")
        return doc.render().replace("total EV","preference score").replace(" EV"," score")
    return doc.render()


def decision_markdown(overall, games):
    o = overall
    m = o["selected_metrics"]
    title = f"# Week {o['week']} decision report"
    preview = ("**Exploratory estimate. Preview mode permits unknown Yahoo capture times and "
               "indicative, untimed nflverse prices.**" if o["preview"] else
               "Projections reflect the captured league state and available pregame markets.")
    search_detail = f"{o['search']} over {o['candidate_count']:,} candidates"
    if o.get("optimization"):
        search_detail = f"{o['optimization']['effective_mode']} · {o['search']}"
    elif "possible_combinations" in o:
        search_detail = (f"{o['search']} · {o['candidate_count']:,} of {o['possible_combinations']:,} slates evaluated "
                         f"· {o['search_simulations']:,} optimization simulations "
                         f"· {o['optimization_seconds']:.2f}s optimization")
    lines = [title, "", preview, "",
             f"Simulated on {local(o['decision_at'])} Mexico City time. "
             f"You have {o['weekly_points']} weekly and {o['cumulative_points']} cumulative points. "
             f"Yahoo lists cumulative rank {o['cumulative_yahoo_rank']} in the imported standings.",
             "",
             f"Objective **{o['objective']}** · {search_detail} · "
             f"{o['simulations']:,} evaluation simulations · "
             f"{o['historical_opponent_games']} completed league games for opponent training.",
             ""]
    if "objective_probability" in o:
        lines.extend([f"Selected objective probability **{pct(o['objective_probability'])}**. "
                      "First divides tied ranks uniformly. Any prize includes a positive split across the payout boundary. "
                      "Benchmark, switch and stress differences are in percentage points.", ""])
    warnings = list(decision_warnings(o, games))
    if warnings:
        lines.extend(["**Independent evaluation warnings**", "", *(f"- {warning}" for warning in warnings), ""])
    if o.get("optimization"):
        lines.extend([optimization_report(o["optimization"], o["objective"]).rstrip(), ""])
    if o.get("optimization"):
        lines.extend(["## Projected outcomes", ""])
    lines.extend([
             "| Plan | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])

    def summary(label, row):
        values = [pct(row[k]) for k in ("weekly_first", "weekly_second", "season_first", "season_second")]
        values += [money(row[k]) for k in ("weekly_ev", "season_ev", "future_weekly_ev", "total_ev")]
        return "| " + " | ".join((label, *values)) + " |"

    lines.append(summary("Selected slate", m))
    for name, row in o["baselines"].items():
        lines.append(summary(name.title(), row))
    if any("benchmark_value" in row.get("difference", {}) for row in o["baselines"].values()):
        units = o.get("diagnostic_units", "expected correct picks" if o["objective"] == "accuracy" else "expected payout")
        lines.extend(["", "## Paired benchmark diagnostics", "",
                      f"Active objective in {units}. Deltas are selected minus benchmark. "
                      "Intervals are individual, unadjusted 95% Monte Carlo diagnostics conditional on the model. "
                      "They measure simulation error only and were used for reporting.",
                      "",
                      "| Benchmark | Selected | Benchmark value | Absolute difference | Paired 95% interval | Interval excludes zero | Result |",
                      "|---|---:|---:|---:|---:|---|---|"])
        for name, metrics in o["baselines"].items():
            row = metrics["difference"]
            low, high = row["mc_95"]
            excludes_zero = "Yes" if row["excludes_zero"] else "No"
            lines.append(f"| {name.title()} | {row['selected_value']:,.4f} | {row['benchmark_value']:,.4f} | "
                         f"{row['absolute_difference']:,.4f} | [{low:+,.4f}, {high:+,.4f}] | "
                         f"{excludes_zero} | {row['classification']} |")
    lines.extend(["", "## Game decisions", "",
                  "The alternatives change one pick while holding all other current choices fixed. "
                  "Intervals measure paired Monte Carlo error. The two stress scenarios also change "
                  "cover probabilities, field dependence, your future skill, and the season tie approximation.",
                  "", "| Pick | Yahoo ATS | Market ATS | Cover | Loss | Push | National | League estimate | "
                  "Cover range · books | Δ objective vs other side (95% MC interval) | Stress range | Assessment | Lock (Mexico City) |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---|---|"])

    def selection(name, row, is_chosen):
        favorite = name == row["favorite"]
        sign = -1 if favorite else 1
        yahoo = f"{sign * row['spread']:+g}" if row["spread"] is not None else "Off"
        book = f"{(-1 if row['home'] == name else 1) * row['market_home_threshold']:+g}"
        probabilities = row["probabilities"]
        cover, loss = probabilities[:2] if favorite else probabilities[1::-1]
        public = row["national_favorite"]
        field = row["estimated_league_favorite"]
        if not favorite:
            public = 1 - public if public is not None else None
            field = 1 - field
        d = row["delta"]
        ci = d["mc_95"]
        delta = (f"{money(d['difference'])} [{money(ci[0])}, {money(ci[1])}]"
                 if is_chosen else f"{money(-d['difference'])} [{money(-ci[1])}, {money(-ci[0])}]")
        low, high = sorted(row["stress_deltas"])
        stress = (f"[{money(low)}, {money(high)}]" if is_chosen else f"[{money(-high)}, {money(-low)}]")
        low_cover, high_cover = row["favorite_cover_range"]
        if not favorite:
            low_cover, high_cover = row["underdog_cover_range"]
        book_estimates = f"{pct(low_cover)}–{pct(high_cover)} · {row['books']}"
        if not is_chosen:
            robust = "alternative"
        elif row.get("negative_increment"):
            robust = "switch leads in evaluation"
        else:
            robust = "robust under tested scenarios" if row["robust"] else "marginal"
        label = f"**{name}**" if is_chosen else name
        return ("| " + " | ".join((label, yahoo, book, pct(cover), pct(loss), pct(probabilities[2]),
                                    pct(public), pct(field), book_estimates, delta, stress, robust, local(row["closes"]))) + " |")

    for row in games.values():
        lines.extend((selection(row["chosen"], row, True), selection(row["alternative"], row, False)))
    lines.extend(["", "## Result if one pick changes", "",
                  "| Single switch | Weekly 1st | Weekly 2nd | Season 1st | Season 2nd | Weekly EV | Season EV | Later weekly EV | Total EV |",
                  "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for row in games.values():
        label = f"{row['chosen']} → {row['alternative']}"
        lines.append(summary(label, row["alternative_metrics"]))

    lines.extend(["", "## Full rank distribution for the selected slate", "",
                  "| Rank | Weekly | Season |", "|---:|---:|---:|"])
    ranks = o["rank_distributions"]
    for i in range(max(len(ranks["weekly"]), len(ranks["season"]))):
        results = [pct(ranks[k][i]) if i < len(ranks[k]) else "0.0%" for k in ("weekly", "season")]
        lines.append(f"| {i+1} | {' | '.join(results)} |")
    lines.extend(["", "The baseline splits a simulated tie equally across the tied positions. "
                  "Future weekly payouts use a fixed policy for all slates and therefore cancel from the current-pick comparison. "
                  "Later periods use abstract games and shared outcomes without specifying future matchups.",
                  "", "| Yahoo or NFL data used | Capture time (Mexico City) |", "|---|---|"])
    lines.extend(f"| {key.title()} | {local(value)} |" for key, value in o["observed_at"].items())
    modes = sorted({row["source"] + ", " + row["method"] for row in games.values()})
    lines.extend(["", "Market sources and methods used", "", *[f"- {mode}" for mode in modes]])
    lines.extend(f"- {note}" for note in o["data_notes"])
    return "\n".join(lines) + "\n"


def research_markdown(result):
    lines = ["# Initial evaluation", "", "## NFL market-to-Yahoo spread translation", "",
             "Rolling evaluation on the 2023–2025 NFL regular seasons with only earlier years used to fit margin distributions. "
             "The target line is deliberately shifted from the recorded market line by zero or one point. "
             "This tests model calibration with nflverse’s archived lines and prices. Their predecision timestamps are unavailable.",
             "", "| Threshold shift | Sample | Games | Observed push | Discrete forecast | Normal forecast | "
             "Discrete log loss | Normal log loss | Balanced price log loss | Discrete Brier | Normal Brier | Balanced Brier | "
             "Discrete minus normal log loss, 95% week-block interval |",
             "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for row in result["market"]:
        scores = row["scores"]
        ci = row["discrete_minus_normal_95"]
        interval = f"[{ci[0][0]:+.4f}, {ci[0][1]:+.4f}]" if ci else "—"
        parts = [f"{row['target_shift']:+g}", row["subset"], str(row["n"]), pct(row["actual_push"]),
                 pct(row["discrete_push"]), pct(row["normal_push"])]
        parts.extend(f"{pair[0]:.4f}" for pair in scores)
        parts.extend(f"{pair[1]:.4f}" for pair in scores)
        lines.append("| " + " | ".join((*parts, interval)) + " |")
    lines.extend(["", "## Opponent side choices", "",
                  "Training uses completed earlier pool weeks. The test labels come from games whose picks were revealed "
                  "in the test week. Public percentages may reflect the final locked population. "
                  "The game count determines how much independent variation the exercise observes.", "",
                  "| Test week | Training games | Test games | Submitted opponent picks | Model | Log loss | Brier |",
                  "|---:|---:|---:|---:|---|---:|---:|"])
    for row in result["opponents"]:
        test = row["common_public"] or row["all"]
        if test:
            for label, scores in test["models"].items():
                lines.append(f"| {row['week']} | {row['train_games']} | {test['games']} | {test['picks']} | "
                             f"{label} | {scores[0]:.4f} | {scores[1]:.4f} |")
    lines.extend(["", "### Dependence in opponent picks", "",
                  "| Week | Games | Independent count log loss | Shared-effect count log loss | Game count RMSE |",
                  "|---:|---:|---:|---:|---:|"])
    for row in result["opponents"]:
        test = row["common_public"] or row["all"]
        if test:
            solo, shared = test["count_log_loss"]
            lines.append(f"| {row['week']} | {test['games']} | {solo:.3f} | {shared:.3f} | {test['field_count_rmse']:.2f} |")
    lines.extend(["", "Each score compares the predicted distribution of the number of favorite picks with "
                  "the observed count among submitters. The shared-effect model keeps marginal probabilities fixed. "
                  "The small number of independent games limits the conclusion."])
    lines.extend(["", "## Realized weekly strategy comparison", "",
                  "Yahoo’s original row order gives actual recipients. Counterfactual amounts apply uniform tie allocation "
                  "to the standings induced by replacement picks. The exercise uses archived market lines and the available "
                  "historical public figures. It has no verified pre-decision odds history and one observed completed week in the starter data.",
                  "", "| Week | Strategy | Correct picks | Counterfactual payout |",
                  "|---:|---|---:|---:|"])
    for row in result["strategies"]:
        for i, (_, recipient, payout) in enumerate(row["prizes"], 1):
            lines.append(f"| {row['week']} | Yahoo actual place {i} · {recipient} | — | {money(payout)} |")
        for label, scores in row["counterfactual"].items():
            lines.append(f"| {row['week']} | {label} | {scores[0]:.2f} | {money(scores[1])} |")
    if not result["strategies"]:
        lines.append("| — | No completed Yahoo week with paired archived market prices | — | — |")
    lines.extend(["", "All scores and intervals are diagnostic. Lower log loss and Brier scores are better. "
                  "Prize-money advantage requires prospective league tests."])
    return "\n".join(lines) + "\n"
