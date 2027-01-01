"""Sequential recourse on frozen inputs. No historical outcomes enter the policies."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from itertools import product
from types import SimpleNamespace
import numpy as np
from pickem.simulate import BYTE_POPCOUNT
from .a56 import (
    seed,
    current,
    load,
    windows,
    scenarios,
    GOALS,
    clock,
    rss,
    read,
    save,
    cached,
    CACHE,
    parallel,
    measure,
    moments,
    finish,
    delta,
)
from .a6 import future

EAST = ZoneInfo("America/New_York")
SCHEDULES = ("every", "settled", "Sunday", "Monday", "trigger", "nights")


def stages(c, hours=4):
    """The assumed finish time runs from kickoff, measured against the next deadline."""
    stages = []
    for t, group in windows(c.times):
        locked = [j for j, b in enumerate(c.times) if b < t]
        seen = [j for j in locked if c.times[j] + timedelta(minutes=c.league.lock_minutes) <= t]
        done = [j for j in seen if c.times[j] + timedelta(hours=hours, minutes=c.league.lock_minutes) <= t]
        opened = [j for j, b in enumerate(c.times) if b >= t]
        local = t.astimezone(EAST)
        night = (
            ("Sunday" if local.weekday() == 6 else "Monday" if local.weekday() == 0 else "")
            if local.hour >= 18
            else ""
        )
        stages.append(
            SimpleNamespace(
                time=t,
                group=group,
                locked=locked,
                seen=seen,
                done=done,
                opened=opened,
                night=night,
                mask=sum(1 << j for j in locked),
            )
        )
    return stages


def observe(stage, y, p):
    """The policy receives a redacted copy with no access to an outer path's hidden cells."""
    scores = np.full_like(y, -2)
    picks = np.full_like(p, -2)
    scores[stage.done] = y[stage.done]
    picks[stage.seen] = p[stage.seen]
    return scores, picks


def hits(y, masks):
    bits = 1 << np.arange(y.shape[1])
    match = ~(np.array(masks)[:, None] ^ ((y == 1) @ bits)) & ((y != 2) @ bits)
    return BYTE_POPCOUNT[match & 255] + BYTE_POPCOUNT[match >> 8]


class Bank:
    """Conditional counterfactual completions. Hidden outcomes and picks use fresh simulations."""

    def __init__(self, c, n, key, worlds):
        self.c = c
        self.y, self.p = current(c, n, key)
        self.future = future(c, n, key, worlds)
        self.won = self.y[:, :, None] == self.p
        self.base = c.base + self._totals()

    def _totals(self):
        n = len(self.y)
        scores = np.zeros((n, len(self.c.order)), dtype="i2")
        scores[:, 1:] = self.won.sum(axis=1)
        return scores

    def complete(self, observed):
        y, p = observed
        events = self.y.copy()
        events[:, y >= 0] = y[y >= 0]
        weekly = self.base.copy()
        for j in np.flatnonzero(p[:, 0] != -2):
            weekly[:, 1:] -= self.won[:, j]
            weekly[:, 1:] += events[:, j, None] == p[j]
        return events, weekly

    def tables(self, observed):
        events, weekly = self.complete(observed)
        return {
            m: scenarios(self.c, events, weekly, weekly + self.c.before + tail, later)
            for m, (tail, later) in self.future.items()
        }


def pool(stage, prior, shortlist):
    """Every suffix through six games. Otherwise retain the initial finalists and all single flips."""
    if len(stage.opened) <= 6:
        return sorted(
            (prior & stage.mask) | sum(a << j for j, a in zip(stage.opened, act))
            for act in product((0, 1), repeat=len(stage.opened))
        )
    return sorted(
        {
            prior,
            *[prior ^ (1 << j) for j in stage.opened],
            *[(prior & stage.mask) | (m & ~stage.mask) for m in shortlist],
        }
    )


def optimize(sc, g, ids, n):
    ix = hits(sc.outcomes, ids)
    data = sc.objective_table(g)[np.arange(len(sc.outcomes)), ix]
    if len(ids) > 10:
        keep = np.argsort(-data[:, :n].mean(axis=1), kind="stable")[:10]
    else:
        keep = np.arange(len(ids))
    scores = data[keep, n:].mean(axis=1)
    return min(zip(keep, scores), key=lambda pair: (-pair[1], ids[pair[0]]))[0]


def plan(c, schedule):
    early = max(range(len(schedule)), key=lambda j: len(schedule[j].group))
    after = next((i for i, s in enumerate(schedule) if set(schedule[early].group) <= set(s.done)), -1)
    return after


def due(name, s, k, after, trigger):
    return (
        name == "every"
        or (name == "settled" and k == after)
        or (name == "nights" and bool(s.night))
        or (name == "trigger" and trigger)
        or name == s.night
    )


def moved(c, stage, view, slate):
    y, p = view
    if not stage.done:
        return False
    j = stage.done
    ours = sum(((slate >> i) & 1) == y[i] for i in j)
    gains = (p[j] == y[j, None]).sum(axis=0) - ours
    return bool(np.any(np.abs(gains[c.relevant]) >= 2))


def proposals(fit, stage, w):
    """Initial action shortlist. Each later stage follows ordinary rolling."""
    base = fit["selected"]["total"][w]
    seen = {base & stage.mask}
    choices = [base]
    for mask in [*map(int, fit["pools"][w]["total"]), *[base ^ (1 << j) for j in stage.locked]]:
        if mask & stage.mask not in seen:
            seen.add(mask & stage.mask)
            choices.append(mask)
        if len(choices) == 4:
            break
    return choices


def policies(fit, worlds, mode, chosen):
    # name -> initial provisional slate, planning law, objective, schedule
    out = {}
    for w in worlds:
        for g in GOALS if mode == "main" and w == "F0" else ("total",):
            m = fit["selected"][g][w]
            out[w + g + "static"] = (m, w, g, "never")
            schedules = SCHEDULES if mode == "main" and (w, g) == ("F0", "total") else ["every"]
            for rule in schedules:
                out[w + g + rule] = (m, w, g, rule)
        for j, proposal in enumerate(chosen.get(w, [])):
            out[w + "adaptive" + str(j)] = (proposal, w, "total", "every")
    return out


def experiment(c, fit, worlds, mode, proposals_by_world, blocks, size, n, hours=4, rep=0):
    """Telescoping paired policy improvements with independent conditional test draws."""
    start = clock()
    schedule = stages(c, hours)
    after = plan(c, schedule)
    rules = policies(fit, worlds, mode, proposals_by_world)
    names = list(rules)
    wsize = len(worlds)
    counts = np.zeros((len(names), len(schedule), 4))
    stats = []
    increments = []
    duration = np.zeros(len(schedule))
    role = {"main": 0, "train": 1, "precision": 2, "slow": 3, "repeat": 4}[mode]
    cache = {}
    for k, s in enumerate(schedule):
        if k:
            cache[k] = Bank(c, 3 * n, seed(c.id, "inner", rep, k, role), worlds)
    for b in range(blocks):
        # Independent clusters of histories and holdout banks. Within a cluster, share continuations.
        outer = current(c, size, seed(c.id, "outer" if mode != "train" else "rollout", rep, b, role))
        slate = np.tile([r[0] for r in rules.values()], (size, 1))
        change = np.zeros((len(schedule), wsize, len(names), 8))
        for k, s in enumerate(schedule):
            t = clock()
            test = Bank(c, 1024, seed(c.id, "check", rep, b, 100 * role + k), worlds)
            if k == 0:
                obs = observe(s, outer[0][0], outer[1][0])
                for j, sc in enumerate(test.tables(obs).values()):
                    change[0, j] = measure(sc, hits(sc.outcomes, slate[0])).mean(axis=1)
                continue
            for path in range(size):
                observed = observe(s, outer[0][path], outer[1][path])
                old = slate[path].copy()
                new = slate[path]
                train = cache[k].tables(observed)
                winners = {}
                for r, (initial, w, g, rule) in enumerate(rules.values()):
                    previous = int(old[r])
                    if not due(rule, s, k, after, rule == "trigger" and moved(c, s, observed, previous)):
                        counts[r, k, 3] += sum(((previous ^ initial) >> j) & 1 for j in s.group)
                        continue
                    key = (previous, w, g)
                    if key not in winners:
                        ids = pool(s, previous, list(map(int, fit["pools"][w][g])))
                        winners[key] = ids[optimize(train[w], g, ids, n)]
                    new[r] = winners[key]
                    counts[r, k, 0] += 1
                    diff = int(new[r] ^ previous)
                    if diff & s.mask:
                        raise ValueError("Changed locked pick")
                    counts[r, k, 1] += bool(diff)
                    counts[r, k, 2] += diff.bit_count()
                    counts[r, k, 3] += sum(((int(new[r]) ^ initial) >> j) & 1 for j in s.group)
                if np.array_equal(old, new):
                    continue
                ids, ix = np.unique(np.concatenate((old, new)), return_inverse=True)
                before, now = np.split(ix, 2)
                for j, sc in enumerate(test.tables(observed).values()):
                    score = measure(sc, hits(sc.outcomes, ids)).mean(axis=1)
                    change[k, j] += (score[now] - score[before]) / size
            duration[k] += clock() - t
        stats.append(change.sum(axis=0))
        increments.append(change)
    out = {}
    for j, w in enumerate(worlds):
        a, b = moments(np.asarray(stats)[:, j])
        out[w] = finish(names, a, b, blocks)
    return dict(
        outer=blocks * size,
        blocks=blocks,
        n=n,
        validation=2 * n,
        holdout=1024,
        rules=rules,
        worlds=out,
        counts=(counts / (blocks * size)).tolist(),
        stage_gain=np.mean(increments, axis=0)[:, :, :, 2].tolist(),
        stage_seconds=duration.tolist(),
        seconds=clock() - start,
        peak=rss(),
    )


def pilot():
    c = load(4)
    fit = read("4/M1-fit0.json")
    a = experiment(c, fit, ["F0"], "main", {}, 2, 8, 2048, rep=99)
    print(a["seconds"], a["peak"], flush=True)
    save(CACHE / "seq-pilot.json", a)


def run(i):
    folder = CACHE / str(i)
    c = load(i)
    fit = read(f"{i}/M1-fit0.json")
    seq = stages(c)
    combined = i in (4, 6, 17, 1000, 1005)
    laws = ["F0", "F1"] if combined else ["F0"]
    out = {}
    if combined:
        actions = {w: proposals(fit, seq[1], w) for w in laws}
        train = cached(
            folder / "train.json", lambda: experiment(c, fit, laws, "train", actions, 12, 6, 1536)
        )
        chosen = {}
        for w in laws:
            row = train["worlds"][w]
            vals = [delta(row, w + "adaptive" + str(j), w + "totalevery") for j in range(len(actions[w]))]
            chosen[w] = [actions[w][max(range(len(vals)), key=lambda j: vals[j][0])]]
        out["train"] = train
        print(i, "rollout", chosen, round(train["seconds"], 1), flush=True)
    else:
        chosen = {}
    for mode, blocks, size, n, hours, rep in [
        ("main", 20, 8, 2048, 4, 0),
        *(
            [("precision", 12, 8, 8192, 4, 0), ("slow", 12, 8, 2048, 5, 0), ("repeat", 12, 8, 2048, 4, 1)]
            if i in (4, 17)
            else []
        ),
    ]:
        initial = fit if not rep else read(f"{i}/M1-fit1.json")
        worlds = laws if mode == "main" else ["F0"]
        out[mode] = cached(
            folder / f"{mode}.json",
            lambda: experiment(c, initial, worlds, mode, chosen, blocks, size, n, hours, rep),
        )
        print(i, mode, round(out[mode]["seconds"], 1), rss(), flush=True)
    # Outcome foresight is deliberately isolated after all legitimate decisions.
    from .a6 import draw

    oracle = []
    for block in range(10):
        _, sc, _ = next(draw(c, 10000, seed(i, "oracle", block=block), ["F0"]))
        base = fit["selected"]["total"]["F0"]
        oracle.append(measure(sc, (sc.outcomes != 2).sum(axis=1)) - measure(sc, sc.hits(base)))
    oracle = np.concatenate(oracle)
    save(
        folder / "a5.json",
        dict(
            runs=out,
            stages=[
                dict(
                    time=s.time.isoformat(),
                    group=s.group,
                    seen=s.seen,
                    done=s.done,
                    opened=s.opened,
                    night=s.night,
                )
                for s in seq
            ],
            clairvoyance=oracle.mean(axis=0).tolist(),
            clairvoyance_se=float(oracle[:, 2].std(ddof=1) / np.sqrt(len(oracle))),
        ),
    )


def main():
    start = clock()
    ids = read("index.json")["ids"]
    parallel(run, ids)
    save(CACHE / "sequential.json", dict(seconds=clock() - start, pilot=read("seq-pilot.json")))


if __name__ == "__main__":
    main()
