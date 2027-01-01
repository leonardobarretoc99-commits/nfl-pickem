"""Freeze point-in-time A7 inputs with the matching local engine."""
import io
import subprocess
import sys
import tempfile
import zipfile
from time import perf_counter


def freeze(release):
    import json
    from pickem.decision import as_mask
    from pickem.strategy import implementation_version
    from .a56 import ROOT, inputs, inventory, load, save

    root = ROOT / ".a7-v1"
    root.mkdir(mode=0o700, exist_ok=True)
    with inputs("default") as (_, s, journal):
        rows, excluded = inventory(s)
        versions = {}
        for i in rows:
            versions[i] = next(
                (
                    d["assumptions"]["engine"]
                    for raw, in journal.execute(
                        "SELECT data FROM reports WHERE run_id=? ORDER BY id DESC", (i,)
                    )
                    if (d := json.loads(raw)).get("replay")
                ),
                None,
            )
    if release:
        save(root / "archive.json", dict(excluded=excluded, runs=list(rows), engines=versions))
    for i in rows:
        path = root / f"input-{i}.json"
        if path.exists() or (release and versions[i] != implementation_version()):
            continue
        t = perf_counter()
        c = load(i)
        if any(g.status not in ("graded", "push", "upcoming") for g in c.view.games):
            raise ValueError("A7 requires an all-editable unresolved set")
        data = dict(
            run=i,
            week=c.view.week,
            at=c.at,
            revision=c.revision,
            engine=versions[i],
            timing=c.timing,
            prices=c.prices.tolist(),
            national=[g.national_fav for g in c.games],
            teams=[[g.favorite, g.underdog] for g in c.games],
            locks=[g.closes for g in c.games],
            settled=sum(g.status == "graded" for g in c.view.games),
            pushes=sum(g.status == "push" for g in c.view.games),
            locked=0,
            weekly=c.base.tolist(),
            season=(c.base + c.before).tolist(),
            saved=int(as_mask([c.market[g.key]["chosen"] == g.underdog for g in c.games])),
            models={m: c.models[m].tolist() for m in ("M1", "M2")},
            accuracy=c.field.accuracy[c.order].tolist(),
            submitted=c.field.submitted[c.order].tolist(),
            future=c.future,
            prizes=c.league.weekly,
            final=c.league.final,
            regular=c.league.regular_weeks,
            playoffs=c.league.playoff_games,
            seconds=perf_counter() - t,
        )
        save(path, data)
        print(i, c.view.week, len(c.games), data["settled"], round(data["seconds"], 1), flush=True)


if __name__ == "__main__":
    if "--release" in sys.argv:
        with tempfile.TemporaryDirectory() as directory:
            archive = subprocess.check_output(["git", "archive", "--format=zip", "v0.9.0", "pickem"])
            with zipfile.ZipFile(io.BytesIO(archive)) as z:
                z.extractall(directory)
            sys.path.insert(0, directory)
            freeze(True)
    else:
        subprocess.run([sys.executable, "-m", "research.a7_inputs", "--release"], check=True)
        freeze(False)
