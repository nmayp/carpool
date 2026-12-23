"""Recompute this folder's published keep-warm figures with the frozen analyzer, and check the frozen files' hashes.

    python3 results/keep-warm/analyze.py

No network, no model calls, standard library only, a few seconds. frozen/ holds four of the six files hashed before
the first chat (frozen/SHA256SUMS lists all six): the design, the plan, the plan's build script and the analyzer.
The other two, the helpers' brief and the recorder, name private paths and an environment, so only their hashes are
published. results-v7.jsonl holds the 20 chats as recorded, session ids removed. The frozen analyzer runs unchanged
on it; its output and every figure on this folder's README are then compared. Exits 1 on any difference.
"""
import hashlib
import json
import sys
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLISHED = {  # README: family -> (pairs, lean $, warm $, saving %, lower bound %, refreshes $, passes lean, warm)
    "lean-long": (5, 2.21, 2.62, -18.8, -28.6, 0.083, 25, 25),
    "lean-short": (5, 1.57, 1.81, -15.7, -30.2, 0.067, 5, 5),
    "overall": (10, 3.78, 4.44, -17.5, -25.7, 0.149, 30, 30),
}


def main():
    bad = []
    sums = [line.split() for line in (HERE / "frozen" / "SHA256SUMS").read_text().splitlines() if line.strip()]
    for want, name in sums:
        f = HERE / "frozen" / name
        if not f.exists():
            print(f"{name}: withheld (private paths), hash {want[:16]}")
            continue
        got = hashlib.sha256(f.read_bytes()).hexdigest()
        print(f"{name}: {'ok' if got == want else 'MISMATCH'}")
        bad += [] if got == want else [f"hash of {name}"]

    # the frozen analyzer reads results-v7.jsonl beside its own file: run it as if it sat in this folder
    code = (HERE / "frozen" / "analyze_v7.py").read_text()
    buf, run = StringIO(), {"__file__": str(HERE / "analyze_v7.py"), "__name__": "__main__"}
    with redirect_stdout(buf):
        exec(compile(code, str(HERE / "frozen" / "analyze_v7.py"), "exec"), run)
    out = json.loads(buf.getvalue())
    # the analyzer rounds refreshes to 4 places; the README gives 3, so take them unrounded from its own functions
    full, refresh_cost = run["full"], run["refresh_cost"]
    exact = {fam: sum(refresh_cost(full[k]["all"]) for k in full if fam in ("overall", full[k]["base"]["family"]))
             for fam in PUBLISHED}
    print(f"{out['rows']} chats, {out['pairs']} pairs; token check failed for {out['token_check_failed'] or 'none'}; "
          f"pause not held for {out['hold_failed'] or 'none'}")
    bad += [f"token check {out['token_check_failed']}"] if out["token_check_failed"] else []

    saved = json.loads((HERE / "v7-pairs.json").read_text())
    for fam, pub in PUBLISHED.items():
        v = out["overall"] if fam == "overall" else out["families"][fam]
        got = (v["pairs"], v["base_usd"], v["all_usd"], round(100 * v["saving"], 1), round(100 * v["low95"], 1),
               round(exact[fam], 3), v["passes_base"], v["passes_all"])
        same = got == pub and (v["cpp"], v["cpp_low95"]) == (v["saving"], v["low95"]) and not v["lost"]
        # v7-pairs.json was written from the same analyzer: its result must match too
        old = saved["result"][fam]
        same = same and all(old[k] == (len(v[k]) if isinstance(v[k], list) else v[k]) for k in old)
        bad += [] if same else [f"{fam}: {got}, published {pub}"]
        print(f"{fam}: {got[0]} pairs, ${got[1]:.2f} -> ${got[2]:.2f}, saving {got[3]}% (lower bound {got[4]}%), "
              f"refreshes ${got[5]:.3f}, passes {got[6]} / {got[7]}" + ("" if same else "  MISMATCH"))
    n = out["exercise_pairs"]
    pooled = 1 - 0.05 ** (1 / (n + 155 + 110 + 60))
    checks = [("exercise pairs", n, 30), ("lost-pass bound alone, %", round(100 * out["lost_bound_alone"], 1), 9.5),
              ("frozen analyzer's pooled bound (v4 to v6 counted as 320), %", round(100 * out["lost_bound_pooled_v4_v6"], 2), 0.85),
              ("pooled bound with v4 to v6's real 325, %", round(100 * pooled, 2), 0.84),
              ("frozen rule met", out["meets_rule"], False)]
    for what, val, pub in checks:
        bad += [] if val == pub else [f"{what}: {val}, published {pub}"]
        print(f"{what}: {val}" + ("" if val == pub else f"  MISMATCH, published {pub}"))
    if bad:
        print("\nNOT REPRODUCED:\n  " + "\n  ".join(bad))
        sys.exit(1)
    print("\nevery published figure reproduced")


if __name__ == "__main__":
    main()
