"""Two independent refits, plus one-at-a-time stresses on shared streams."""
from .a7 import tasks, label
from .a56 import delta, save
from .a7_design import CACHE, read


def plan():
    jobs = []
    for task in tasks():
        name = task[0]
        if name in ("H4", "H17", "H18") or not name.startswith("H"):
            main = read("eval-" + label(task))
            _, target, source = max(
                (delta(r["eval"], r["picks"]["total"], m)[0], r["name"], s)
                for r in main["rows"]
                for s, m in main["source"].items()
            )
            focus = {target, source}
            if name in ("B", "B18"):
                focus.update(
                    ["rank2", "rank11", "gap10", "cluster", "spread", "consensus", "contrary", "mixed"]
                )
            elif name.startswith("H"):
                focus.update(["actual", "S+1", "S-5"])
            elif name.startswith("grid"):
                focus.update(["+2/+1", "-1/+1", "-3/-1", "-3/-4", "+2/-4", "+0/+1"])
            if name in ("final", "semi", "pair"):
                focus.update(main["source"])
            for rep in (1, 2):
                jobs.append([name, "legacy", rep, sorted(focus)])
            stresses = {
                "H17": ["pooled", "equal", "plus", "minus"],
                "H18": ["pooled", "shared", "minus", "plus"],
                "grid5": ["shared", "equal", "plus", "minus"],
                "grid2": ["plus", "minus"],
            }
            for setting in stresses.get(name, []):
                jobs.append([name, setting, 1, sorted(focus)])
    save(CACHE / "plan.json", jobs)


if __name__ == "__main__":
    plan()
