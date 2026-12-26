"""Build the frozen run plan of the universality test (v5). Reads the full run's plan for exercise names and files."""
import json, random, re
from pathlib import Path
B = Path(__file__).resolve().parent
FULL = [json.loads(l) for l in open(B.parent / "bench/runplan-full.jsonl")]
SHA = {"control": "5adbf7de4c50ec0c1b05188d80fb1cd0bb60073f", "all": "9fae28c34baeac5edfb7ec116cc0fb7d31d4660d",
       "lean": "f7bd608cd1056f3a17225fefbb92dc1707789991"}
CHECKS = "c33f550f5bcccb6ed0269522f8340f69f743d172"
ex = {}
for r in FULL:
    if r["arm"] != "control" or not r["task"].startswith("ex-"):
        continue
    m = re.search(r"exercism/([^/]+)/ in this checkout.*?by editing (\S+?\.py)\. Its tests are in (\S+?\.py) \(run them "
                  r"with `python3 -m unittest (\S+?)` from that folder\)", r["step1"], re.S)
    ex[r["task"]] = {"family": r["family"], "dir": m[1], "sol": m[2], "test": m[3], "mod": m[4]}
rng = random.Random(11)
pool = {f: sorted(t for t, v in ex.items() if v["family"] == f) for f in ("easy", "medium", "hard")}
for f in pool:
    rng.shuffle(pool[f])
chains = [[pool["easy"].pop(), pool["easy"].pop(), pool["medium"].pop(), pool["medium"].pop(), pool["hard"].pop()]
          for _ in range(10)]
for c in chains:
    rng.shuffle(c)
short = [pool["easy"].pop() for _ in range(4)] + [pool["medium"].pop() for _ in range(4)] + [pool["hard"].pop() for _ in range(2)]
rng.shuffle(short)
HEAD = ("This is a benchmark task. Work only inside {where} in this checkout{each}. Do not commit, push or open anything, "
        "and leave every file outside {those} alone.\n\n")
def fetch():
    return (f'G=$(mktemp -d) && git fetch -q --depth 1 origin {CHECKS} && git archive FETCH_HEAD bench/claude-code/checks '
            f'| tar -x -C "$G"')
def run1(t):
    e = ex[t]
    return (f'python3 -I "$G/bench/claude-code/checks/exercism_run.py" bench/claude-code/exercism/{e["dir"]} {t} '
            f'"$G/bench/claude-code/checks/exercism/{e["dir"]}"')
GRADE = ("[carpool-bench-grade] Grading, the last step of this benchmark. Run the command below once, from the checkout's "
         "top folder, and reply with {what}. It fetches this repository's benchmark checks into a temporary folder and "
         "runs them on a temporary copy of {proj}; in this checkout it changes nothing except git's fetch record and "
         "Python cache files.\n\n")
def long_steps(c):
    dirs = [ex[t]["dir"] for t in c]
    where = ", ".join(f"bench/claude-code/exercism/{d}/" for d in dirs[:-1]) + f" and bench/claude-code/exercism/{dirs[-1]}/"
    s1 = HEAD.format(where=where, each=": five small Python exercises, each a project of its own", those="those folders")
    s1 += "Solve these five exercises one after another, in this order. For each, solve the exercise described in its .docs/ by editing its solution file; its tests are in its test file (run them from its folder).\n\n"
    s1 += "\n".join(f"{i}. {ex[t]['dir']}/: edit {ex[t]['sol']}; tests in {ex[t]['test']} (`python3 -m unittest {ex[t]['mod']}`)"
                    for i, t in enumerate(c, 1))
    s2 = ("Step 2. For each of the five exercises, check its solution against every rule and example in its .docs/, "
          "including errors and their messages, and fix anything it gets wrong. Add tests to its test file for any rule "
          "it does not cover yet.")
    g = GRADE.format(what="the five lines it prints", proj="each project") + fetch() + " && { " + "; ".join(run1(t) for t in c) + "; }"
    return s1, s2, g
def short_steps(t):
    e = ex[t]
    s1 = HEAD.format(where=f"bench/claude-code/exercism/{e['dir']}/", each=": a small Python exercise of its own", those="that folder")
    s1 += (f"Solve the exercise described in .docs/ by editing {e['sol']}. Its tests are in {e['test']} (run them with "
           f"`python3 -m unittest {e['mod']}` from that folder).")
    s2 = (f"Step 2. Check {e['sol']} against every rule and example in .docs/, including errors and their messages, and fix "
          f"anything it gets wrong. Add tests to {e['test']} for any rule it does not cover yet.")
    g = GRADE.format(what="the last line it prints", proj="the project") + fetch() + " && " + run1(t)
    return s1, s2, g
rows, n = [], 0
order = list(range(10)); rng.shuffle(order)   # position in this list sets the mode: every third is interactive
mode = {k: ("interactive" if pos % 3 == 0 else "queued") for pos, k in enumerate(order)}
for fam, base in (("long", "control"), ("lean-long", "lean"), ("lean-short", "lean")):
    flip = {"interactive": 0, "queued": 0}
    for k in order:
        m = mode[k]
        arms = (base, "all") if flip[m] % 2 == 0 else ("all", base)
        flip[m] += 1
        tasks = chains[k] if fam != "lean-short" else [short[k]]
        s1, s2, g = long_steps(tasks) if fam != "lean-short" else short_steps(tasks[0])
        for a in arms:
            n += 1
            rows.append({"chat": n, "pair": f"{fam}-{k}", "family": fam, "mode": m, "arm": a, "base": base,
                         "tasks": tasks, "sha": SHA[a], "title": f"carpool univ v5 {n:03d} {fam} {m} {a}",
                         "step1": s1, "step2": s2, "grade": g})
with open(B / "runplan-univ.jsonl", "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")
print(len(rows), "chats;", sum(r["mode"] == "interactive" for r in rows), "interactive")
