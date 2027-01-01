"""Paired contrasts, policy captures, descriptive risk and grouped summaries."""
from math import sqrt
import numpy as np
from .a56 import delta
from .a7_eval import METRICS


def value(r, m):
    a = r["eval"]
    return dict(zip(METRICS, a["means"][a["names"].index(m)]), **r["style"][str(m)])


def diff(r, a, b, k=2):
    d, se = delta(r["eval"], a, b, k)
    return [d, se]


def interval(pair, scale=1):
    d, se = pair
    return f"{scale*d:.2f} [{scale*(d-1.96*se):.2f}, {scale*(d+1.96*se):.2f}]"


def ratio(num, den):
    d, e = den
    flags = []
    if d == 0:
        flags.append("zero")
    if d < 0:
        flags.append("negative")
    if abs(d) < 1:
        flags.append("small")
    if abs(d) <= 1.96 * e:
        flags.append("uncertain")
    x = num[0] / d if d else None
    if x is not None and not 0 <= x <= 1:
        flags.append("outside")
    return x, flags


def trade(r):
    w, s, t = [r["picks"][k] for k in ("weekly", "season", "total")]
    result = {}
    for k, (name, a, b) in enumerate([("W", w, s), ("S", s, w)]):
        den = diff(r, a, b, k)
        num = diff(r, t, b, k)
        x, flags = ratio(num, den)
        result.update(
            {
                name + "den": den,
                name + "gain": num,
                name + "lost": diff(r, a, t, k),
                name + "cost": diff(r, t, a),
                name + "capture": x,
                name + "flags": flags,
            }
        )
    return result


def risk(r, key):
    x, p = zip(*[(int(k), n) for k, n in r[key + "dist"].items()])
    x = np.array(x)
    p = np.array(p) / sum(p)
    return [float(p @ v) for v in (x > 0, x >= 2, x < 0, np.maximum(-x, 0), (x - p @ x) ** 2)]


def summary(pairs):
    x = np.array([v for v, se in pairs])
    # Within-family paths are dependent. Triangle inequality bounds the MCSE.
    se = sum(e for _, e in pairs) / len(x)
    return [
        interval((x.mean(), se)),
        float(np.median(x)),
        float(np.quantile(x, 0.9)),
        float(x.max()),
        int(sum(x < 0)),
        *[int(sum(x > v)) for v in (1, 5, 20, 50)],
    ]


def transfers(r, source):
    t = r["picks"]["total"]
    return [(m, (m ^ t).bit_count(), diff(r, t, m)) for name, m in source.items() if name != r["name"]]


def report_stats(data):
    for family, case in data.items():
        for r in case["rows"]:
            r["trade"] = trade(r)
            r["risk"] = {k: risk(r, k) for k in ("w", "s")}
            r["regret"] = {str(m): diff(r, r["picks"]["total"], m) for m in r["eval"]["names"]}


def captures(rows):
    out = []
    for name in "WS":
        x = [
            r["trade"][name + "capture"] for r in rows if not set(r["trade"][name + "flags"]) - {"outside"}
        ]
        out.extend(
            [len(x), round(100 * np.mean(x), 1) if x else None, round(100 * np.median(x), 1) if x else None]
        )
    conflict = [r for r in rows if min(r["trade"][k + "den"][0] for k in "WS") > 5]
    clear = [
        r for r in conflict if all(d - 1.96 * se > 5 for d, se in [r["trade"][k + "den"] for k in "WS"])
    ]
    return [len(rows), *out, len(conflict), len(clear)]
