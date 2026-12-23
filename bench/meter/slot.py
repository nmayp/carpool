"""Meter test (results/plan-meter): wait until a time, then, the first time, write six files of random common words.

    python3 bench/meter/slot.py wait 2026-12-23T00:40:00Z CHILD [files]
"""
import os, random, sys, time
from datetime import datetime

WORDS = ("time year people way day man thing woman life child world school state family student group country problem "
         "hand part place case week company system program question work government number night point home water room "
         "mother area money story fact month lot right study book eye job word business issue side kind head house "
         "service friend father power hour game line end member law car city community name president team minute idea "
         "kid body information back parent face others level office door health person art war history party result "
         "change morning reason research girl guy moment air teacher force education foot boy age policy music market "
         "sense nation plan college interest death experience effect class control care field development role effort "
         "rate heart drug show leader light voice wife police mind price report decision son view relationship town road "
         "arm difference value building action model season society tax director position player record paper space "
         "ground form event official matter center couple site project activity star table need court oil situation "
         "cost industry figure street image phone data picture practice piece land product doctor wall patient worker "
         "news test movie north love support technology step baby computer type attention film tree source organization "
         "hair window evidence population site truth river glass stone bridge garden summer winter cloud signal").split()


def main(argv):
    _, _mode, until, child, *rest = argv
    end = datetime.fromisoformat(until.replace("Z", "+00:00")).timestamp()
    while time.time() < end:
        time.sleep(min(30.0, max(0.05, end - time.time())))
    if rest and rest[0] == "files":
        rng = random.Random(f"{child}-{time.time_ns()}-{os.getpid()}")
        out = f"/tmp/meter/{child}"
        os.makedirs(out, exist_ok=True)
        for k in range(1, 7):
            with open(f"{out}/{k}.txt", "w") as f:
                for _ in range(1200):
                    f.write(" ".join(rng.choice(WORDS) for _ in range(13)) + "\n")
    print(f"slot {child}: {until} reached")


if __name__ == "__main__":
    main(sys.argv)
