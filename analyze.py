"""Check the published table or summarize five local arms. Standard library only."""
import csv
import json
import sys
from math import comb
from pathlib import Path

ARMS = ("none", "flow", "step", "repair", "joint")


def read_runs(root):
    for task in range(1, 135):
        for arm in ARMS:
            path = root / arm / "commits" / f"{task:06d}.json"
            row = json.loads(path.read_text(encoding="utf-8"))
            decision = row["decision"]
            identity = (row["id"], row["pool_id"], row["snapshot"],
                        row["manifest"], decision["base_hash"])
            if arm == "none":
                baseline = identity
            if identity != baseline or not row["valid"] or row["arm"] != arm or row["n"] != task:
                raise ValueError(f"Invalid or mismatched record: {path}")
            yield dict(task=task, arm=arm, passed=int(row["success"]), tokens=row["tokens"])


def summarize(rows):
    groups = {arm: {} for arm in ARMS}
    for row in rows:
        arm = groups[row["arm"]]
        task = int(row["task"])
        passed, tokens = int(row["passed"]), int(row["tokens"])
        if task in arm or passed not in (0, 1) or tokens <= 0:
            raise ValueError(row)
        arm[task] = (passed, tokens)
    solved = {}
    print("arm     passed    rate   total_tokens  mean_tokens  gain loss  exact_p")
    for name, arm in groups.items():
        if set(arm) != set(range(1, 135)):
            raise ValueError(f"Incomplete arm: {name}")
        solved[name] = {i for i, (y, _) in arm.items() if y}
        gain = len(solved[name] - solved["none"])
        loss = len(solved["none"] - solved[name])
        n = gain + loss
        p = min(1., 2 * sum(comb(n, i) for i in range(min(gain, loss)+1)) / 2**n)
        cost = sum(t for _, t in arm.values())
        wins = len(solved[name])
        print(f"{name:7} {wins}/134 {wins/134:7.2%} {cost:12} {cost/134:12,.0f} {gain:5} {loss:4} {p:8.3f}")
    print("Observed union:", len(set.union(*solved.values())), "/ 134")


if __name__ == "__main__":
    if len(sys.argv) == 2:
        summarize(read_runs(Path(sys.argv[1])))
    else:
        with Path(__file__).with_name("results.csv").open(encoding="utf-8", newline="") as f:
            summarize(csv.DictReader(f))
