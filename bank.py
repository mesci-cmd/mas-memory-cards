"""Local, single-dataset snapshot. Python 3.11+. Use only reviewed public fields."""
import hashlib
import json
import re
from collections import Counter
from math import log
from pathlib import Path


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def key(x):
    return hashlib.sha256(dump(x).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def terms(s):
    return re.findall(r"[a-z0-9_]+|[\u4e00-\u9fff]", s.lower())


def extract(ep):
    if ep["valid"] is not True or ep["success"] is not True:
        return []
    src, goal = ep["id"], ep["goal"]
    steps, flow, cards = ep["decisions"], [], []

    def add(kind, ids, body):
        record = dict(kind=kind, source=src, goal=goal, indices=ids,
                      evidence=key([steps[i] for i in ids]), body=body)
        cards.append(dict(record, id=key(["v3.1", record])))

    for i, d in enumerate(steps):
        if d["operation"] == "finish_task" or d.get("protocol_error") or d.get("execution_error"):
            continue
        if d.get("rejected") is not False or d.get("executed") is False or d.get("valid") is False:
            continue
        fields = ["operation", "action", "receipt"]
        if any(not d.get(k,"").strip() or d[k].endswith(" …") or
               "<sensitive value omitted>" in d[k] for k in fields):
            continue
        if d["receipt"] == "Code completed without printed output":
            continue
        body = {k:d.get(k,"") for k in fields+["before","subgoal"]}
        add("step", [i], body)
        flow.append((i,d["action"]))
        j = d.get("retry_of")
        if (type(j) is int and 0 <= j < i and d.get("confirmed") is True
                and steps[j].get("rejected") is True and steps[j].get("receipt")
                and steps[j].get("action") and d.get("subgoal") == steps[j].get("subgoal")
                and steps[j]["operation"] == d["operation"]):
            add("repair", [j,i], dict(body, failed=steps[j]["action"], error=steps[j]["receipt"]))
    if len(flow) >= 2:
        add("flow", [i for i,_ in flow], dict(actions=[a for _,a in flow]))
    return cards


def render(c):
    return ("Historical example only. Recheck all values and current state. "
            "Some actions may be omitted. Task passed, individual actions may be wrong.\n"
            + dump([c["kind"],c["goal"],c["body"]]) + "\nCurrent request:\n")


class Bank:
    def __init__(self, dataset, episodes):
        self.cards, sources = {}, set()
        for ep in episodes:
            if ep["id"] in sources:
                raise ValueError("duplicate task")
            sources.add(ep["id"])
            for c in extract(ep):
                self.cards[c["id"]] = c
        self.snapshot = key(["v3.1",dataset,sorted(sources),sorted(self.cards)])
        self.docs = {i:Counter(terms(c["goal"]+" "+" ".join(
            str(v) for v in c["body"].values()))) for i,c in self.cards.items()}
        self.df = Counter(w for doc in self.docs.values() for w in doc)
        self.avg = sum(map(Counter.total,self.docs.values())) / max(1,len(self.docs))

    def recall(self, task_id, query, k=12):
        if k < 1:
            raise ValueError("positive k required")
        words = sorted(set(terms(query)))
        n = len(self.docs)
        weights = {w:log((n+1)/(self.df[w]+.5)) for w in words}
        scores = {}
        for i,doc in self.docs.items():
            if self.cards[i]["source"] == task_id:
                continue
            norm = 1.2*(.25+.75*doc.total()/self.avg)
            score = sum(weights[w]*2.2*doc[w]/(doc[w]+norm) for w in words if w in doc)
            if score:
                scores[i] = score
        hits, seen = [], set()
        for i in sorted(scores,key=lambda i:(-scores[i],i)):
            c = self.cards[i]
            signature = key(render(c))
            if signature in seen:
                continue
            hits.append(dict(card=c,score=scores[i]))
            seen.add(signature)
            if len(hits) == k:
                break
        pid = key([self.snapshot, task_id, query, k, "bm25-1.2-.75", [h["card"]["id"] for h in hits]])
        return dict(snapshot=self.snapshot,pool_id=pid,hits=hits)


def deliver(messages, pool, selected, count, fits, remaining, reserve):
    """External policy chooses one ID or None. count includes tools + template."""
    base = count(messages)
    if not fits(messages) or base + reserve > remaining:
        raise ValueError("stop: base request exceeds budget")
    if selected is None:
        return messages,"hold",0
    c = next((h["card"] for h in pool["hits"] if h["card"]["id"] == selected),None)
    if c is None:
        raise ValueError("outside pool")
    wire = list(messages)
    i = next(i for i,m in enumerate(wire) if m["role"]=="user")
    wire[i] = dict(wire[i],content=render(c)+wire[i]["content"])
    size = count(wire)
    if size+reserve > remaining or not fits(wire):
        return messages,"no_room",0
    return wire,"send",size-base


def committed(root, limit):
    """Read a closed prefix of ljs11111 current runs."""
    root = Path(root)
    index = {}
    for p in root.glob("tasks/*/episode.json"):
        uid = read(p)["id"]
        if uid in index:
            raise ValueError("ambiguous episode")
        index[uid] = p
    for n in range(1,limit+1):
        row = read(root/"commits"/f"{n:06d}.json")
        ep = read(index[row["id"]])
        if any(ep[k]!=row[k] for k in ("goal","valid","success")):
            raise ValueError("commit mismatch")
        yield ep
