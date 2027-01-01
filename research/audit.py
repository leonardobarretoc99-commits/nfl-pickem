"""Specification and feature lineage of the audited v0.8.0 production engine."""
from pickem.monitor_metrics import score
from pickem.monitor_views import pct, num
from pickem.monitoring import load, MODELS, LABELS
from pickem.opponent_features import archived_views, deadlines


def specification(book):
    book.heading("A · Production model audit", major=True)
    book.note(
        "For each editable game let Y=1 denote choosing the Yahoo favorite conditional on submitting. "
        "A verified blank contributes only to submission history. A mask, incomplete grid or contradictory "
        "reveal supplies no label. If s=P(submit) and p=P(Y=1 | submit), the three masses are sp, s(1−p), 1−s. "
        "These are selection probabilities. Sportsbook-implied cover probabilities model the common game outcome."
    )
    book.heading("Legacy · pickem/opponents.py · train and Field.choices")
    book.note(
        "Use earlier completed reconciled scoring periods from state.historical_views, with equal weight per "
        "observed opportunity and the operator included. Let F, N and T count favorites, submitted picks and "
        "present cells, with i indexing entrants. L=(F+12)/(N+20), Rᵢ=(Fᵢ+24L)/(Nᵢ+24). "
        "S=(N+19)/(T+20), sᵢ=(Nᵢ+24S)/(Tᵢ+24). These are count-based prior adjustments with no iterative fit. "
        "For G games with public favorite share q and at least one pick, "
        "A=Σg[logit((Fɡ+0.5)/(Nɡ+1))−logit(qɡ)]/(G+16). "
        "Each logit clips its argument to [0.01,0.99]. "
        "pᵢ=σ(logit(q)+A+logit(Rᵢ)−logit(L)), where σ(z)=1/(1+exp(−z)). "
        "Missing q gives Rᵢ. Individual offsets shrink toward zero and the league adjustment adds 16 zero games. "
        "No direct team, spread, home, market, position or recency terms enter the choice equation."
    )
    book.heading("Pooled-history · pickem/opponent_forecast.py · build_forecast")
    book.note(
        "opponent_features.dataset builds expanding earlier-period training rows from what was acquired and "
        "observed by the decision cutoff. Its retrospective training mode permits earlier games’ eventual Yahoo "
        "shares. Earlier partial periods can supply revealed targets. No current-period picks train the fit. "
        "Live histories use earlier completed periods. Under two earlier training periods all recorded challenger "
        "probabilities fall back to Legacy. Missing public information in the simple national helper can fall back "
        "to league frequency. Research M0 always requires the actual eligible Yahoo share."
    )
    book.note(
        "opponent_models.SPECS, Logistic.design, fit and predict give zᵢɡ = β₀ + β·xɡ + γ·hᵢɡ + "
        "uᵢ₀ + uᵢq Qɡ + uᵢh Hɡ + uᵢs Dɡ. pᵢɡ=σ(clip(zᵢɡ,−40,40)). "
        "Q=logit(q clipped to [0.005,0.995]), D=(spread−4)/4, H=+1 for home favorite, −1 for road "
        "favorite and zero for neutral or unknown. Missing Q or D becomes zero with a separate indicator. "
        "x also includes division, kickoff at or after 19:00 Eastern, and (week−9)/8. "
        "Unknown participants have zero personal slopes and intercept. The population effects still apply."
    )
    book.note(
        "Training minimizes Σ[log(1+exp z)−Yz] + ½Σλⱼ(θⱼ−cⱼ)² over submitted, revealed opponent choices "
        "excluding the operator, via limited-memory BFGS with Armijo backtracking, up to 100 iterations. "
        "Centers are zero except shared Q at one. λ is 1 for shared intercept, 12 for shared predictors "
        "including histories, 24 for personal intercepts and 45 for personal slopes. All rows receive equal "
        "likelihood weight. The separate pooled-team model uses penalties 50 and 100 for shared and individual "
        "team effects. Pooled-history has no fitted franchise coefficients."
    )
    book.note(
        "opponent_features.History.add/profile and history_at form h before the period. Favorite is "
        "R=(Fᵢ+12)/(Nᵢ+24) minus 0.5. Agreement with a strict public majority, chosen-team public popularity "
        "and home choice are centered at 0.5, summed and divided by their respective available counts + 24 "
        "(popularity shares the consensus denominator). Home history uses the schedule designation even when "
        "the current neutral-game regressor is zero. Large-spread tendency is the favorite rate at ≥6 with "
        "12/24 prior minus R. Recent tendency uses counts decayed by 0.965 per prior revealed game in lock/key "
        "order, (recent F+6)/(recent N+12)−R. Team history subtracts the dog team's (selected+12)/(chances+24) "
        "from the favorite team's analogous rate. Submission history=(Nᵢ+23)/(Tᵢ+24). "
        "The fitted coefficient γ multiplies each of these eight terms. build_forecast uses Legacy s for both models."
    )
    book.heading("Feature inventory")
    book.note(
        "Availability codes P = genuine archived forecast, L = revealed historical label, T = verifiable "
        "pre-lock feature on a subset, U = eventual or uncertain timing, X = unavailable as a recorded series. "
        "A calculated feature can be absent from the fitted design."
    )
    book.grid(
        ("Feature", "Available", "Calculated", "Legacy p", "Pooled p", "Other role"),
        [
            (
                "National favorite share",
                "P T U",
                "normalized orientation",
                "logit offset",
                "Q, flag, slope",
                "national benchmark",
            ),
            ("Majority strength", "T U", "max(q,1−q)", "indirect", "indirect", "diagnostic segments"),
            ("Favorite tendency", "L P", "two priors", "Rᵢ", "history, intercept", "league popularity"),
            ("Home preference", "L P", "centered", "—", "history, H, slope", "venue diagnostics"),
            (
                "Absolute Yahoo spread",
                "P T U",
                "magnitude",
                "—",
                "D, slope, large history",
                "grading and prices",
            ),
            ("Signed home spread", "T U", "orientation", "—", "H and D separately", "home threshold, ATS"),
            ("Team selection history", "L P", "smoothed contrast", "—", "shared γ", "team-neutral monitor"),
            ("Adjusted team preference", "L", "pooled-team", "—", "—", "alternative fit and report"),
            ("Market spread", "T P", "median home threshold", "—", "—", "line benchmark and pricing"),
            (
                "Market − Yahoo discrepancy",
                "T",
                "oriented, clipped ±7 / 3",
                "—",
                "—",
                "market variants, benchmark",
            ),
            ("Cover probabilities", "T P", "fav, dog, push", "—", "—", "shared NFL outcome"),
            ("Recent favorites", "L P", "0.965 decay", "—", "recent history", "—"),
            ("Recent home choices", "L", "weekly research", "—", "—", "no production feature"),
            ("Season and weekly rank", "T U", "points rank", "—", "—", "standings and reports"),
            (
                "Relative points, leader gap",
                "T U",
                "cutoff and opening",
                "—",
                "—",
                "position experiment, ranks",
            ),
            ("Remaining games", "T P", "schedule and state", "—", "—", "tail and relevance"),
            ("Prize relevance", "P T", "removal pilot", "—", "—", "rival displays, subgrouping"),
            ("Submission history", "P L", "smoothed", "separate s", "history plus s", "choice gate"),
            ("Opponent ATS record", "L", "shrunk", "—", "—", "existing tail only, outside study"),
            ("Division, evening, week", "T U", "flags, scaled week", "—", "shared", "schedule"),
            ("Popularity and alignment histories", "L U", "centered", "—", "shared", "rival profiles"),
            (
                "Interactions",
                "T U",
                "participant × Q,H,D",
                "—",
                "varying slopes",
                "other specs use position × Q",
            ),
            (
                "True within-game line movement",
                "X",
                "no paired series in design",
                "—",
                "—",
                "discrepancy only",
            ),
            ("Actual submission instant", "X", "unobserved", "—", "—", "lock is an upper bound"),
        ],
    )
    book.note(
        "Pooled-history selects PUBLIC + GAMES, TENDENCIES and histories=True. Neither MARKET nor "
        "position=True is selected. Adding an ablation for either would remove zero active coefficients. "
        "The same feature builder also serves other models, which explains the additional stored columns."
    )
    book.heading("Dependence and payout tails")
    book.note(
        "simulate.simulate takes a supplied conditional selection vector for each open game or calls "
        "Field.choices. Independent uniforms draw choice and participation across entrants and games in the "
        "base current period. Locked verified choices are fixed. The operator's open picks are candidate bits. "
        "One shared favorite, dog or push outcome applies to everyone. Pushes award no points. "
        "Opponents picking the same side therefore have correlated scores even with independent choices. "
        "monitor_metrics.distribution and opponent_evaluation.independent_count use the same conditional "
        "Poisson-binomial favorite counts. No fitted residual correlation or parameter draws enter these counts."
    )
    book.note(
        "The stress scenario adds a shared Normal(0,0.45²) game logit shock and changes market, tail and "
        "tie assumptions. Future games instead share a binary outcome, 2.5% push chance and a 55%-accurate "
        "signal followed with probability 38% (57% under stress). Independent private choices complete the "
        "existing tail. Season scores accumulate current weekly points, prior points and future periods. "
        "lookup and rank_prob allocate equal shares across tied ranks. Total adds current weekly, future "
        "weekly and final payouts. Unmodeled agreement could widen count tails and move extreme rank or "
        "prize probabilities in either direction. The stress scenario cannot isolate a correlation effect."
    )


def audit(book, store, profile, through, replay):
    obs, _, _ = load(store, through, profile.roster)
    genuine = [r for r in obs if r.actual and r.matched]
    book.heading("Temporal integrity and populations", major=True)
    table = []
    for v in archived_views(store, through + 1, retrospective=True):
        locks = deadlines(store, v)
        before = 0
        for game in v.games:
            deadline = locks.get(game.key)
            if deadline and store.latest("distribution", v.week, as_of=deadline, available_by=deadline):
                before += 1
        full = [r for r in obs if r.week == v.week and r.actual]
        strict = [r for r in replay if r.week == v.week]
        prospective = [r for r in genuine if r.week == v.week]
        table.append(
            (
                v.week,
                len(v.games),
                len(full),
                len({r.pid for r in full}),
                before,
                len({r.key for r in strict}),
                sum(bool(r.actual) for r in strict),
                len({r.key for r in strict if r.evidence["cover"]}),
                len({r.key for r in prospective}),
                len(prospective),
            )
        )
    book.grid(
        (
            "W",
            "Games",
            "Opp picks",
            "Opponents",
            "Early Yahoo page",
            "Strict games",
            " strict picks",
            "Priced",
            "Ledger games",
            "Ledger picks",
        ),
        table,
    )
    book.note(
        "Early Yahoo page counts games having a week distribution capture by the verified deadline. "
        "Strict additionally requires the game in an upcoming group grid, a reconciled schedule, timing "
        "and observed/acquired eligibility before lock. Priced requires a paired eligible quote in the last "
        "18 hours at lock minus one second. Decision replay instead uses prices at the earlier saved run. "
        "No closing lines, inferred timestamps or sportsbook requests fill gaps."
    )
    book.heading("Genuine recorded forecasts · separate from replay")
    for label, sample in (
        ("All", genuine),
        ("Season pilot", [r for r in genuine if r.pid in r.evidence.get("pilot", {}).get("season", [])]),
    ):
        book.grid(
            (label, "Weeks", "Games", "People", "Picks", "Accuracy", "Balanced", "Brier", "Log loss"),
            [
                (
                    name,
                    len({r.week for r in sample}),
                    len({r.key for r in sample}),
                    len({r.pid for r in sample}),
                    s["n"],
                    pct(s.get("accuracy")),
                    pct(s["balanced"]),
                    num(s.get("brier")),
                    num(s.get("log_loss")),
                )
                for name, m in zip(LABELS, MODELS)
                for s in [score(sample, m)]
            ],
        )
    book.note(
        "The pilot here uses the recorded 5% ledger group. Hidden choices have no outcome. The "
        "historical replay can differ from this ledger because of capture time, training freeze and "
        "late revisions. The same games appear in both views. Never add their sample counts."
    )
    return genuine
