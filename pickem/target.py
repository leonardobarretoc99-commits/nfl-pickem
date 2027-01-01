"""Optional competitive investigations using frozen application inputs only."""
from dataclasses import asdict
import json
from types import SimpleNamespace

import numpy as np

from .decision import as_mask, baselines, search_simulations
from .domain import DataError
from .journal import digest, encode
from .opponent_forecast import MODEL_IDS
from .opponents import Field
from .policy_archive import V08, V09, archived_policy
from .simulate import exhaustive_limit_reason, optimize, paired, simulate
from .state import Match
from .strategy import implementation_version
from .update import atomic_write, code_version


def add_command(commands):
    p = commands.add_parser("target", help="Compare against one opponent on a saved revision offline")
    p.set_defaults(application=True)
    p.add_argument("--profile", default="default")
    p.add_argument("--revision", type=int)
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--opponent", help="Exact participant name, case insensitive")
    group.add_argument("--opponent-id", type=int, help="Pick set ID within this profile")
    p.add_argument("--scope", choices=("weekly", "season"), default="weekly")
    p.add_argument("--objective", choices=("catch", "beat"), default="catch")
    p.add_argument("--opponent-model", choices=MODEL_IDS)
    p.add_argument("--search", choices=("auto", "exhaustive", "coordinate"), default="auto")
    p.add_argument("--optimization-simulations", type=int)
    p.add_argument("--simulations", type=int)
    p.add_argument("--seed", type=int)
    p.add_argument("--markdown", action="store_true", help="Print the full targeted report")


def resolve(people, own, name, pid):
    matches = [key for key, row in people.items()
               if (key == pid if pid is not None else row["name"].strip().casefold() == name.strip().casefold())]
    if not matches:
        raise DataError("Opponent not found in this profile and revision")
    if len(matches) != 1:
        raise DataError("Ambiguous opponent name. Use --opponent-id")
    if matches[0] == own:
        raise DataError("Select another participant")
    return matches[0]


def target_engine(data):
    version = data["assumptions"]["engine"]
    if version == implementation_version():
        return None
    if version in (V08,V09):
        return archived_policy(version)
    raise DataError("Simulator version differs from this revision. Use the matching release.")


def restore(league, data, model):
    frozen = data.get("replay")
    if not frozen:
        raise DataError("Revision lacks frozen target inputs or eligible prices. Cannot reproduce this analysis.")
    target_engine(data)
    if encode(data["league"]) != encode(asdict(league)):
        raise DataError("Revision belongs to different rules or league")
    people = {pid: dict(name=name, points=pts) for pid, name, pts, _ in frozen["people"]}
    before = {pid: pts for pid, _, _, pts in frozen["people"]}
    field = Field(**frozen["field"])
    for key in ("submitted", "favorite", "accuracy", "player_offset"):
        setattr(field, key, np.asarray(getattr(field, key)))
    if sorted(people) != field.pids or league.my_pick_set not in people:
        raise DataError("Incomplete archived field")
    pending, edit, selections = [], [], {}
    for row in data["games"]:
        if row["status"] not in ("upcoming", "locked"):
            continue
        key = row["key"]
        market = frozen["games"][key]
        cells = {league.my_pick_set: {"team": row["saved"]}}
        for pid in field.pids:
            if pid == league.my_pick_set:
                continue
            cell = row["cells"][str(pid)]
            if row["status"] == "locked" and cell["state"] not in ("actual", "no entry"):
                raise DataError("Incomplete locked reveal. Cannot treat a mask as a missing submission.")
            cells[pid] = {"team": cell["team"]}
        game = Match(key, row["favorite"], row["dog"], row["spread"],
                     "revealed" if row["status"] == "locked" else "masked", row["status"],
                     None, None, row["kickoff"], row["lock"], market["national"],
                     {"home": market["home"]}, cells)
        pending.append(game)
        if game.status == "upcoming":
            edit.append(game)
            if model == "legacy":
                selections[key] = field.choices(game.national_fav)
            elif key in frozen["pooled"]:
                selections[key] = np.asarray(frozen["pooled"][key])
            else:
                raise DataError("No frozen pooled-history forecast for this revision")
    if not pending and not data["future"]:
        raise DataError("No remaining scoring opportunities")
    return SimpleNamespace(week=data["week"], people=people, before=before), field, pending, edit, selections


def bounds(view, pending, future, own, target, scope):
    """Best rules-based relative gain. A push never earns either side a point."""
    later = sum(n for _, n in future) if scope == "season" else 0
    def points(pid):
        return view.people[pid]["points"] + (view.before[pid] if scope == "season" else 0)
    locked = sum(g.status == "locked" and bool(g.cells[own]["team"])
                 and g.cells[own]["team"] != g.cells[target]["team"] for g in pending)
    editable = sum(g.status == "upcoming" for g in pending)
    gap = points(own) - points(target)
    return dict(own=points(own), target=points(target), gap=gap, locked=locked, editable=editable,
                future=later, best=gap + locked + editable + later)


def compare(sc, mask, objective, scope, reference):
    hits = sc.hits(mask)
    gap = sc.target_gap + hits
    metrics = sc.summarize(hits)
    return dict(mask=mask, catch=float((gap >= 0).mean()), beat=float((gap > 0).mean()),
                tie=float((gap == 0).mean()), gap=float(gap.mean()), first=metrics[scope + "_first"],
                prize=float(sc.values(hits, scope + "-prize").mean()),
                weekly=metrics["weekly_ev"], season=metrics["season_ev"], total=metrics["total_ev"],
                delta=paired(100 * reference, 100 * sc.values(hits, objective)))


def matchup_rows(sc, capture, pending, edit, field, selections, own, target, mask, scope, objective):
    ix = field.pids.index(target)
    hits = sc.hits(mask)
    ref = sc.values(hits, objective)
    indices = {g.key: i for i, g in enumerate(edit)}
    rows = {}
    for g in pending:
        key = g.key
        outcomes, picks = capture["outcomes"][key], capture["target"][key]
        actual = g.cells[target]["team"]
        if key in indices:
            bit = 1 << indices[key]
            choice = g.underdog if mask & bit else g.favorite
            submission, fav = float(field.submitted[ix]), float(selections[key][ix])
            switch = paired(100 * ref, 100 * sc.values(sc.hits(mask ^ bit), objective))
        else:
            choice = g.cells[own]["team"]
            submission = float(bool(actual))
            fav = float(actual == g.favorite) if actual else None
            switch = None
        side = -1 if not choice else int(choice == g.underdog)
        ours, theirs = outcomes == side, outcomes == picks
        rows[key] = dict(choice=choice, submission=submission, fav=fav, switch=switch,
                         gain=float((ours & ~theirs).mean()), loss=float((~ours & theirs).mean()),
                         other_gain=float(((outcomes == 1 - side) & ~theirs).mean()) if switch else None)
    return rows


def analyze(league, data, inputs, options, *, engine=None):
    view, field, pending, edit, selections = inputs
    own, target = league.my_pick_set, options["id"]
    scope, objective = options["scope"], options["objective"]
    model = data["replay"]["games"]
    starts = baselines(edit, model, field, own, selections)
    width = len(edit)
    common = (league, view, pending, model, field, data["future"])
    extra = dict(selections=selections, target=target, scope=scope)
    sample = engine.simulate if engine else simulate
    search_slate = engine.optimize if engine else optimize
    train = sample(*common, options["training"], options["seed"], **extra)
    searches = {}
    for key in (objective, "total", scope + "-first"):
        mask, method, count = search_slate(train, key, list(starts.values()), search=options["search"])
        searches[key] = dict(mask=mask, method=method, count=count)
    fallback = None
    if options["search"] == "auto" and searches[objective]["method"] != "exhaustive":
        limit = (1 << 16) * 12_000 if engine else None
        fallback = (exhaustive_limit_reason(width, options["training"], limit) if limit is not None
                    else exhaustive_limit_reason(width, options["training"]))
    del train
    chosen = searches[objective]["mask"]
    capture = {}
    sc = sample(*common, options["draws"], options["seed"] + 1, capture=capture, **extra)
    ref = sc.values(sc.hits(chosen), objective)
    labels = {}

    def add(mask, label):
        labels.setdefault(mask, []).append(label)

    for key, row in searches.items():
        add(row["mask"], key)
    for key, mask in starts.items():
        add(mask, key if key != "saved picks" else "saved + cover for blanks")
    source = [g for g in data["games"] if g["status"] == "upcoming"]
    if source and all(g["chosen"] for g in source):
        add(as_mask(g["chosen"] == g["dog"] for g in source), "source recommendation")
    if width <= 6 and searches[objective]["method"] == "exhaustive":
        for mask in range(1 << width):
            labels.setdefault(mask, [])
    rows = []
    for mask, names in labels.items():
        slate = [g.underdog if mask & (1 << i) else g.favorite for i, g in enumerate(edit)]
        rows.append(dict(names=names, slate=slate, **compare(sc, mask, objective, scope, ref)))
    return dict(options=options, name=view.people[target]["name"], possible=1 << width, searches=searches,
                fallback=fallback,
                bounds=bounds(view, pending, data["future"], own, target, scope), rows=rows,
                games=matchup_rows(sc, capture, pending, edit, field, selections, own, target,
                                   chosen, scope, objective))


def execute(profile, db, args):
    from .target_report import feasibility, render
    row = db.execute("SELECT data FROM reports WHERE id=coalesce(?,(SELECT max(id) FROM reports))",
                     (args.revision,)).fetchone()
    if row is None:
        raise DataError("No matching saved revision for this profile")
    data = json.loads(row[0])
    assumptions = data["assumptions"]
    model = args.opponent_model or assumptions["model"]
    try:
        inputs = restore(profile.league, data, model)
    except (KeyError, TypeError, IndexError) as exc:
        raise DataError("Incomplete archived inputs. Cannot reproduce this revision.") from exc
    view, _, _, edit, _ = inputs
    if set(view.people) != profile.roster:
        raise DataError("Profile roster differs from this revision")
    pid = resolve(view.people, profile.league.my_pick_set, args.opponent, args.opponent_id)
    draws = args.simulations if args.simulations is not None else assumptions["draws"]
    seed = args.seed if args.seed is not None else assumptions["seed"]
    if draws < 1000 or seed < 0:
        raise DataError("Use at least 1,000 evaluation draws and a nonnegative seed")
    requested = args.optimization_simulations
    engine = target_engine(data)
    training_size = engine.search_simulations if engine else search_simulations
    training = training_size(len(edit), args.objective, args.search,
                             assumptions["optimization_draws"] if requested is None else requested)
    options = dict(profile=args.profile, id=pid, scope=args.scope, objective=args.objective, model=model,
                   search=args.search, training=training, draws=draws, seed=seed, code=code_version())
    key = digest([options, profile.identity, data["revision"], data["cutoff"], data["sources"], data["odds"],
                  assumptions])
    folder = profile.reports / str(data["revision"]) / "targets" / key
    path = folder / "result.json"
    if path.exists():
        result = json.loads(path.read_text(encoding="utf-8"))
    else:
        result = analyze(profile.league, data, inputs, options, engine=engine)
        result["source"] = {k: data[k] for k in ("week", "revision", "cutoff", "run_id", "sources", "odds",
                                               "history_sources", "assumptions", "league")}
        atomic_write(path, encode(result), replace=True)
    text = render(data, result)
    atomic_write(folder / "target.md", text, replace=True)
    atomic_write(folder / "target.html", render(data, result, html=True), replace=True)
    if args.markdown:
        print(text, end="")
    else:
        best = result["rows"][0]
        print(f"{args.scope} {args.objective} · {' + '.join(best['slate']) or 'fixed'} · "
              f"{best[args.objective]:.2%} at {data['cutoff']}")
        print(feasibility(result["bounds"]))
        print(folder / "target.md")
