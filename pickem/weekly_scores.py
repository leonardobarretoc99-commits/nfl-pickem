"""Weekly extremes on the existing evaluation bank."""
from datetime import timedelta
from hashlib import sha256
import json
import re
from lxml import html
import numpy as np
from .domain import stamp, utc, team
from .tiebreak import distribution, MIN_ESS


def explicit(raw, games):
    """Accept only numbered, unambiguous Yahoo matchup labels."""
    doc = html.fromstring(raw)
    found = {}
    for node in doc.xpath("//tr|//label|//li|//legend|//div[not(div)]"):
        text = " ".join(node.text_content().split())
        m = re.fullmatch(
            r"Tie[ -]?break(?:er)?(?: Game)?\s*#?([12])\s*[:.-]?\s*(.+?)\s+(?:at|@)\s+(.+)", text, re.I
        )
        if m:
            away, home = team(m[2]), team(m[3])
            (key,) = [g.key for g in games if g.nfl and (g.nfl["home"], g.nfl["away"]) == (home, away)]
            if found.setdefault(int(m[1]), key) != key:
                raise ValueError
    if found and (1 not in found or len(set(found.values())) != len(found)):
        raise ValueError
    return [found[i] for i in sorted(found)]


def identify(games, labels=()):
    if labels:
        return [next(g for g in games if g.key == key) for key in labels]
    if any(
        not g.nfl or not g.kickoff or not g.nfl["kickoff"] or utc(g.kickoff) != utc(g.nfl["kickoff"])
        for g in games
    ):
        return []
    ordered = sorted(games, key=lambda g: utc(g.kickoff), reverse=True)
    if any(utc(a.kickoff) == utc(b.kickoff) for a, b in zip(ordered[:2], ordered[1:3])):
        return []
    return ordered[:2]


def designations(store, view, locks, override):
    if override:
        return override, "Private override"
    try:
        labels = []
        for snap in (view.group, view.distribution):
            if snap and snap.get("archive_path"):
                path = store.path.parent / "raw" / (snap["sha256"] + ".html")
                if path.is_file():
                    raw = path.read_bytes()
                    if sha256(raw).hexdigest() != snap["sha256"]:
                        raise ValueError
                    matches = explicit(raw, view.games)
                    if labels and matches and labels != matches:
                        raise ValueError
                    labels = matches or labels
        ordered = identify(view.games, labels)
        if ordered and all(locks.values()):
            freeze = min(locks.values())
            return (
                {g.key: dict(home=g.nfl["home"], away=g.nfl["away"], lock=freeze) for g in ordered},
                ("Yahoo labels" if labels else "League convention · latest kickoff first"),
            )
    except (ValueError, KeyError, OSError, StopIteration):
        pass
    return {}, "Ambiguous schedule or labels · supply a private override"


def sample(model, outcomes, rng):
    h, a, strata, p = model
    draws = np.empty((len(outcomes), 2), dtype=np.int16)
    for i in range(3):
        mask = outcomes == i
        if mask.any():
            ix = np.flatnonzero(strata == i)
            indices = rng.choice(ix, mask.sum(), p=p[ix] / p[ix].sum())
            draws[mask, 0] = h[indices]
            draws[mask, 1] = a[indices]
    return draws


def rank(scores, weights=None):
    teams = sorted(scores)
    points = np.column_stack([scores[t] for t in teams])
    result = {}
    for label, fn in [("highest", np.max), ("lowest", np.min)]:
        win = points == fn(points, axis=1, keepdims=True)
        solo = win & (win.sum(axis=1, keepdims=True) == 1)
        rows = []
        for i, t in enumerate(teams):
            p = float(win[:, i].mean())
            rows.append(
                dict(
                    team=t,
                    p=p,
                    solo=float(solo[:, i].mean()),
                    mean=float(points[:, i].mean()),
                    se=float(np.sqrt(p * (1 - p) / len(points))),
                    conditional=float(np.average(win[:, i], weights=weights))
                    if weights is not None
                    else None,
                )
            )
        result[label] = sorted(rows, key=lambda r: -r["p"])
    return result


def weekly(store, view, data, cfg, training, freeze, quote):
    info = dict(freeze=freeze, keys=sorted(g.key for g in view.games), quotes={}, completed={}, missing=[])
    if not freeze or freeze <= max(data["cutoff"], stamp()):
        return dict(info, error="Local forecast window closed or unknown")
    rng = np.random.default_rng([cfg.seed, 110])
    scores = {}
    for g in sorted(view.games, key=lambda g: g.key):
        try:
            nfl = g.nfl
            home, away = nfl["home"], nfl["away"]
            if home in scores or away in scores:
                raise ValueError
            if g.status in ("graded", "push", "awaiting_yahoo"):
                pair = nfl["home_score"], nfl["away_score"]
                if None in pair:
                    raise ValueError
                info["completed"][g.key] = pair
                scores[home], scores[away] = [np.full(cfg.simulations, v) for v in pair]
                continue
            cutoff = (
                data["cutoff"] if g.status == "upcoming" else stamp(utc(g.closes) - timedelta(microseconds=1))
            )
            q = quote(store, g.key, cutoff, cfg.odds_max_age_minutes)
            market = data["replay"]["games"][g.key]
            ats = np.array(market["probabilities"])
            outcomes = cfg.tie_outcomes[g.key]
            if home != g.favorite:
                ats = ats[[1, 0, 2]]
                outcomes = np.where(outcomes == 2, 2, 1 - outcomes)
            model = distribution(
                training,
                market["market_home_threshold"],
                q["total"],
                q["under"] / (q["under"] + q["over"]),
                g.home_threshold or 0,
                ats,
            )
            scores[home], scores[away] = sample(model, outcomes, rng).T
            info["quotes"][g.key] = q
        except (KeyError, ValueError, TypeError, AttributeError):
            info["missing"].append(g.key)
    if info["missing"] or not scores:
        return dict(info, error="Incomplete score coverage")
    weights = cfg.tie_weights if cfg.tie_context["ess"] >= MIN_ESS else None
    return dict(info, draws=cfg.simulations, **rank(scores, weights))


def settle(db, store, sid, cutoff):
    frozen = {}
    for week, at, blob in db.execute(
        "SELECT week,recorded,json_extract(data,'$.tiebreakers.teams') FROM reports ORDER BY id"
    ):
        if blob:
            item = json.loads(blob)
            if "highest" in item and at < item["freeze"] <= cutoff:
                frozen[week] = item
    results = []
    for week, item in frozen.items():
        actual = {}
        for key in item["keys"]:
            rows = store.query(
                "SELECT home,away,home_score,away_score FROM schedule WHERE snapshot_id=? AND game_key=?",
                (sid, key),
            )
            if not rows or None in tuple(rows[0]):
                break
            h, a, u, v = rows[0]
            actual.update({h: u, a: v})
        else:
            result = dict(week=week)
            for label, fn in [("highest", max), ("lowest", min)]:
                winners = [t for t, v in actual.items() if v == fn(actual.values())]
                pick = item[label][0]["team"]
                result[label] = dict(team=pick, winners=winners, hit=pick in winners)
            results.append(result)
    return results
