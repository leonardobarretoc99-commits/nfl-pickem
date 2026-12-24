"""Dedicated private local reports for opponent evaluation and decision diagnostics."""
from .opponent_forecast import CHALLENGER, LEGACY
from .opponent_relevance import THRESHOLDS


def number(value, digits=3, scale=1):
    return f"{value * scale:,.{digits}f}" if value is not None else "—"


def percentage(value):
    return number(value, 1, 100) + "%" if value is not None else "—"


def table(lines, header, rows):
    lines.extend(["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"])
    lines.extend("| " + " | ".join(map(str, row)) + " |" for row in rows)
    lines.append("")


def calibration(lines, scores):
    rows = [(model, marker["n"], percentage(marker["predicted"]), percentage(marker["actual"]))
            for model, summary in scores.items() for marker in summary.get("calibration", [])]
    if rows:
        table(lines, ("Model", "Observations", "Mean forecast", "Observed"), rows)


def evaluation_markdown(data, target):
    lines = [f"# {target.title()} opponent evaluation", ""]
    if "mode" in data:
        mode = data["mode"]
        note = {
            "strict": "Features use captures observed and ingested before the replay cutoff.",
            "retrospective": "Archived national percentages and lines may reflect information captured after lock.",
            "closing": "This sensitivity run also substitutes explicitly untimed indicative sportsbook prices.",
            "prospective": "Scores use the latest durable forecast before every applicable reconciled lock.",
        }[mode]
        lines.extend([note, ""])
    if "feature_games" in data:
        lines.extend([f"{data['feature_games']} of {data['eligible_revealed_games']} revealed matchups "
                      f"had eligible examples. {data['public_games']} had national percentages and "
                      f"{data['priced_games']} had market features. Tuning selected "
                      f"`{data['training_spec_selected_on_tuning_only'] or 'none'}`.", ""])
    if "coverage" in data:
        c = data["coverage"]
        lines.extend([f"{c['scored_games']} scored / {c['revealed_games']} reconciled reveals / "
                      f"{c['forecast_games']} tracked games.", ""])
    for name in ("tuning", "holdout", "all_scored"):
        if name not in data:
            continue
        segment = data[name]
        lines.extend([f"## {name.replace('_', ' ').title()}", "",
                      f"{segment['games']} games across {segment['weeks']} scoring periods.", ""])
        if not segment["games"]:
            lines.extend(["**Unavailable.** No scored games for this evaluation.", ""])
            continue
        scores = segment[target]
        if target == "aggregate":
            table(lines, ("Model", "MAE pp", "RMSE pp", "Bias pp", "Count log loss",
                          "Conditional count LL", "90% coverage", "Width pp", "95% count LL Δ vs legacy"), [
                (model, number(row["mae_pp"], 2), number(row["rmse_pp"], 2), number(row["bias_pp"], 2),
                 number(row["count_log_loss"]), number(row["conditional_count_log_loss"]),
                 percentage(row["coverage_90"]), number(row["width_90_pp"], 1),
                 " to ".join(number(v, 4) for v in row["count_log_loss_difference_95_by_week"][0])
                 if row.get("count_log_loss_difference_95_by_week") else "—") for model, row in scores.items()
            ])
            lines.extend(["Popularity is the expected favorite share among submissions. The count score "
                          "uses the chance of submission for each opponent. The conditional count score "
                          "conditions on the actual submitters.", ""])
            if d := segment.get("dependence"):
                lines.extend([f"Independent and shared-effect conditional count losses were "
                              f"{number(d['conditional_count_log_loss'][0])} and "
                              f"{number(d['conditional_count_log_loss'][1])}. Independence won "
                              f"{d['weeks_independence_better']} of {d['weeks']} weeks.", ""])
                if d.get("relevant_pair_disagreement"):
                    actual, independent, shared = d["relevant_pair_disagreement"]
                    lines.extend([f"Among pairs involving at least one relevant or at/above entrant, "
                                  f"observed disagreement was {percentage(actual)}, compared with "
                                  f"{percentage(independent)} independent and {percentage(shared)} shared-effect.", ""])
            recent = [(model, row["week"], number(row["expected"], 1), row["actual"], row["submitted"],
                       "–".join(map(str, row["interval"])))
                      for model, score in scores.items() if model in ("national", LEGACY, CHALLENGER)
                      for row in score["recent_counts"]]
            if recent:
                lines.extend(["### Recent favorite pick counts", ""])
                table(lines, ("Model", "Week", "Predicted count", "Observed", "Submissions", "90% interval"), recent)
        else:
            table(lines, ("Model", "Picks", "Log loss", "Brier", "Accuracy", "95% paired LL interval vs legacy"), [
                (model, row["n"], number(row.get("log_loss")), number(row.get("brier")),
                 percentage(row.get("accuracy")), " to ".join(number(v, 4) for v in row["log_loss_difference_95_by_week"][0])
                 if row.get("log_loss_difference_95_by_week") else "—") for model, row in scores.items()
            ])
            submission = segment["submission"]
            lines.extend([f"Submission across {submission['n']} opportunities had log loss "
                          f"{number(submission.get('log_loss'))} and Brier {number(submission.get('brier'))}. "
                          "Intervals resample whole weeks and are descriptive with few weeks.", ""])
            if name != "tuning":
                for group, values in segment.get("breakouts", {}).items():
                    lines.extend([f"### {group.title()}", ""])
                    table(lines, ("Group", "Picks", "National LL", "Legacy LL", "Challenger LL"), [
                        (label, next(iter(record.values()))["n"],
                         *(number(record.get(model, {}).get("log_loss")) for model in ("national", LEGACY, CHALLENGER)))
                        for label, record in values.items()
                    ])
        calibration(lines, {name: score for name, score in scores.items() if name in ("national", LEGACY, CHALLENGER)})
    return "\n".join(lines) + "\n"


def rival_markdown(store, view, prices, forecast, relevances, threshold, reliability=None):
    reliability = reliability or {}
    relevant = {pid for item in relevances.values() for pid in item["thresholds"][threshold]["relevant"]}
    people = sorted(relevant, key=lambda pid: -(view.before[pid] + view.people[pid]["points"]))
    scope_names = [scope for scope in ("season", "weekly") if scope in relevances]
    lines = [f"# Rival intelligence · week {view.week}", "",
             f"Forecast cutoff {forecast.metadata['cutoff']}. Prize relevance threshold {threshold:.0%}. "
             "Entries at or above our season points are included automatically.", "",
             "Relevance is the fraction of fixed Highest Cover pilot draws in which removing that entry alone "
             "would increase our expected tie-split payout. Weekly and cumulative awards are evaluated separately.", ""]
    if not forecast.examples:
        return "\n".join([*lines, "There are no editable games."])
    first = forecast.examples[0]
    rows = []
    for pid in people:
        p = first.people[pid]
        rows.append((view.people[pid]["name"].replace("|", "&#124;"), p.get("rank", "—"),
                     f"{p.get('relative', 0):+}", *(percentage(relevances[s]["probabilities"][pid]) for s in scope_names),
                     p["made"], percentage(0.5 + p["favorite_history"]), percentage(0.5 + p["consensus_history"]),
                     percentage(0.5 + p["home_history"]), percentage(p["submission_history"]),
                     percentage(0.5 + p["ats_history"]), p["graded"], reliability.get(pid, {}).get("n", 0),
                     number(reliability.get(pid, {}).get("log_loss"))))
    table(lines, ("Rival", "Season rank", "Points vs us", *scope_names, "Picks", "Favorite", "Consensus", "Home",
                  "Submit", "ATS", "ATS sample", "Scored forecasts", "Forecast LL"), rows)
    lines.extend(["### Behavioral evidence", "",
                  "Rates are shrunk toward their stated prior. ATS uses 90 prior decisions at 50%. "
                  "Team terms measure residual log odds after controlling for shared game and general participant "
                  "effects, including market controls where observed. Market terms adjust for spread and popularity "
                  "in a separate model. Treat both as exploratory.", ""])
    rows = []
    for pid in people:
        profile = first.people[pid]
        team_model = forecast.models.get("pooled-team-market")
        effects = team_model.team_effects(pid) if team_model else {}
        strongest = sorted(effects, key=lambda team: abs(effects[team]), reverse=True)[:2]
        teams = ", ".join(f"{team} {effects[team]:+.2f} ({int(forecast.history.teams[pid, team][1])} opportunities)"
                          for team in strongest) or "—"
        market_model = forecast.models.get("pooled-market")
        response = []
        if market_model and pid in market_model.pids:
            shared = market_model.shared
            individual = market_model.spec.individual
            i = market_model.person_start + market_model.pids[pid] * len(individual)
            for term in ("market", "move", "value"):
                response.append(number(market_model.beta[shared.index(term)] + market_model.beta[i + individual.index(term)], 2))
        rows.append((view.people[pid]["name"].replace("|", "&#124;"), teams,
                     " / ".join(response) if response else "—", profile["priced"],
                     f"{profile['market_residual_history'] * 100:+.1f}",
                     f"{profile['spread_history'] * 100:+.1f}", f"{profile['recent_history'] * 100:+.1f}"))
    table(lines, ("Rival", "Largest team effects", "Cover / line / value", "Priced grades",
                  "Points residual pp", "Large-spread favorite Δ pp", "Recent favorite Δ pp"), rows)
    lines.extend(["### Editable games", "",
                  "Rival entries show favorite-selection probability given submission, followed by submission probability. "
                  "League estimates weight each conditional forecast by its submission probability.", ""])
    table(lines, ("Game", "Cover favorite / dog", "National", "League legacy", "League challenger",
                  *(view.people[pid]["name"].replace("|", "&#124;") for pid in people)), [
        (f"{ex.game.favorite} vs {ex.game.underdog}", " / ".join(percentage(x) for x in prices[ex.game.key]["probabilities"][:2]),
         percentage(ex.public), *(percentage(sum(p[name] * p["submission"] for p in block.values())
                                              / sum(p["submission"] for p in block.values()))
                                   for name in (LEGACY, CHALLENGER)),
         *(f"{percentage(block[pid][CHALLENGER])} / {percentage(block[pid]['submission'])}" for pid in people))
        for ex, block in zip(forecast.examples, forecast.blocks, strict=True)
    ])
    for scope, data in relevances.items():
        lines.extend([f"### {scope.title()} threshold sensitivity", ""])
        if data["cannot_catch_up"] is not None:
            lines.extend([f"{data['cannot_catch_up']} opponents trail by more points than there are remaining games.", ""])
        table(lines, ("Cutoff", "Rivals included", "Largest omitted", "Sum omitted", "Any omitted",
                      "All omitted together", "Removal EV"), [
            (percentage(cutoff), len(row["relevant"]), percentage(row["max_omitted"]), percentage(row["sum_omitted"]),
             percentage(row["any_omitted"]), percentage(row["collective"]), number(row["collective_ev"], 2))
            for cutoff, row in data["thresholds"].items()
        ])
    return "\n".join(lines) + "\n"


def impact_markdown(result, people=None):
    people = people or {}
    grade = result["results"]
    lines = ["# Opponent model decision impact", "",
             f"{result['objective'].title()} objective · {result['search']} search · "
             f"{result['search_draws']:,} search draws and {result['evaluation_draws']:,} independent evaluation draws per seed.", "",
             f"The full-field recommendation changed in {sum(bool(row['differences']) for row in grade)} "
             f"of {len(grade)} runs. Common NFL paths and opponent uniforms are reused across models. "
             "Estimated differences are conditional on each evaluation model.", ""]
    for row in grade:
        seed = row["seed"]
        lines.extend([f"## Seed {seed}", ""])
        table(lines, ("Evaluation model", "Selection policy", "Weekly EV", "Season EV", "Total EV", "Expected points",
                      "Objective Δ vs legacy", "Paired 95% interval", "Simplified rivals", "Switches vs challenger"), [
            (evaluator, label, number(stats["weekly_ev"], 2), number(stats["season_ev"], 2),
             number(stats["total_ev"], 2), number(stats["accuracy"], 2),
             number(stats["delta_vs_legacy"]["difference"], 2),
             " to ".join(number(v, 2) for v in stats["delta_vs_legacy"]["mc_95"]),
             row["simplified_counts"].get(label, "—"), (row["masks"][label] ^ row["masks"][CHALLENGER]).bit_count())
            for evaluator, summaries in row["evaluations"].items() for label, stats in summaries.items()
        ])
        if row["differences"]:
            table(lines, ("Game", "Old pick", "New pick", "Aggregate-only agrees"), [
                (change["game"], change["legacy"], change["challenger"], "yes" if change["aggregate_ablation_agrees"] else "no")
                for change in row["differences"]
            ])
        for change in row["differences"]:
            for rival in change["rivals"]:
                who = people.get(rival["pid"], "A relevant rival")
                lines.append(f"- {change['game']} · {who} changed favorite probability by "
                             f"{percentage(rival['conditional_probability_change'])} beyond the aggregate adjustment. "
                             f"Isolating that change moved the new pick's advantage by "
                             f"{number(rival['marginal_value_effect']['difference'], 2)}.")
        rows = [(model, scope, people.get(pid, f"Rival {i}"), percentage(p[0]), percentage(p[1]))
                for (model, scope), by_pid in row["beat_probabilities"].items()
                for i, (pid, p) in enumerate(by_pid.items(), 1)]
        if rows:
            lines.extend(["", "### Probability of finishing strictly above each relevant rival", ""])
            table(lines, ("Evaluation model", "Prize scope", "Rival", "Legacy slate", "Challenger slate"), rows)
    lines.extend(["## Relevance across seeds", ""])
    table(lines, ("Scope", "Threshold", "Always included", "Included at least once", "Jaccard"), [
        (scope, percentage(cutoff), row["intersection"], row["union"], number(row["jaccard"], 2))
        for scope, rows in result["stability"].items() for cutoff, row in rows.items()
    ])
    return "\n".join(lines) + "\n"
