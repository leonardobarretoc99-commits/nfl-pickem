"""Opt-in, descriptive review prompts. Reuse the durable notification ledger."""
import os

from .journal import digest
from .monitor_metrics import group, mean, score
from .monitoring import load
from .notifications import Alert


def settings():
    def number(key, default, minimum):
        try:
            value = int(os.getenv("PICKEM_DIAGNOSTIC_" + key, default))
        except ValueError:
            return default
        return max(value, minimum)

    return number("PICKS", 100, 30), number("BIAS_PP", 10, 1) / 100, number("LOSS_PCT", 10, 1) / 100


def alerts(obs, rivals, threshold):
    minimum, bias, loss = settings()

    def prompt(key, title, items):
        return Alert("diagnostic", digest([key, items]), "Preliminary · " + title, items)

    issues = {(r.week, r.key) for r in obs if r.status in ("unresolved", "missing forecast")}
    if len(issues) >= 3:
        yield prompt(
            sorted(issues),
            "Opponent evidence needs review",
            [
                ("Evidence", f"{len(issues)} games with unresolved or missing evidence"),
                ("Check", "Review source captures and lock discrepancies before interpreting results."),
            ],
        )
    rows = [r for r in obs if r.actual and r.matched]
    weeks = sorted({r.week for r in rows})
    if len(weeks) < 4:
        return
    recent = [r for r in rows if r.week in weeks[-4:]]
    if len(recent) >= minimum:
        pooled = score(recent)["log_loss"]
        for model in ("national", "legacy"):
            base = score(recent, model)["log_loss"]
            if base and abs(1 - pooled / base) >= loss:
                direction = "lower" if pooled < base else "higher"
                yield prompt(
                    model,
                    f"Pooled-history log loss {direction} than {model}",
                    [
                        ("Last four observed weeks", f"{len(recent)} picks · {pooled:.4f} vs {base:.4f}"),
                        ("Check", "Compare spread and consensus segments. This is descriptive evidence."),
                    ],
                )
        for name, error in (
            ("favorite", lambda r: r.p - r.y),
            ("home", lambda r: r.orient(r.p) - r.orient(r.y)),
            ("confidence", lambda r: r.confidence - r.hit),
        ):
            sample = [r for r in recent if name != "home" or r.home]
            errors = [mean(map(error, v)) for v in group(sample, lambda r: r.week).values()]
            if len(sample) >= minimum and len(errors) == 4 and (min(errors) >= bias or max(errors) <= -bias):
                yield prompt(
                    name,
                    f"Persistent {name} bias",
                    [
                        (
                            "Forecast minus actual",
                            f"{mean(map(error,sample)):+.1%} across {len(sample)} picks",
                        ),
                        ("Check", "Inspect calibration and the behavior spectrum for each of four weeks."),
                    ],
                )
    for rival in rivals:
        if rival.get("season", {}).get("relevance", 0) < threshold:
            continue
        sample = [r for r in recent if r.pid == int(rival["id"])]
        periods = [[r for r in sample if r.week in window] for window in (weeks[-4:-2], weeks[-2:])]
        if any(len(s) < 20 or len({r.week for r in s}) < 2 for s in periods):
            continue
        old, current = [score(s)["log_loss"] for s in periods]
        base = score(periods[1], "national")["log_loss"]
        if current > base and current - old >= loss * old and current > old:
            yield prompt(
                rival["id"],
                "Rival performance deteriorated",
                [
                    (
                        rival["name"],
                        f"Pooled-history log loss {old:.4f} (n={len(periods[0])}) to "
                        f"{current:.4f} (n={len(periods[1])}) · current national {base:.4f}",
                    ),
                    ("Check", "Review recent high-confidence misses and team preferences."),
                ],
            )


def for_run(store, roster, data):
    obs, _, _ = load(store, data["week"], roster)
    return list(alerts(obs, data["rivals"], data["assumptions"]["threshold"]))
