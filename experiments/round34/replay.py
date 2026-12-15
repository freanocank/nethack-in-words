"""Run spoken requests against injured heroes and verify every turn."""

import argparse
import json
import os

from experiments.round33.replay import run

REQUESTS = (
    "先别动，缓到血条满了",
    "原地喘口气，把血养满吧",
    "我想静养到满血",
    "在这里等血条恢复满就好",
    "就在这里站着等到满血",
    "就地休息一下让血回满",
)
NEGATIVES = (
    "我记得站着休息直到满血",
    "先别动，满血了",
    "在这里等到满血需要多长时间",
    "原地等到满血了",
    "待会儿等血条回满",
    "感谢你帮我在这里等到满血",
)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--games", type=int, default=48)
    os.environ["NH_FAST_TTY"] = "1"
    data = run(p.parse_args().games, requests=REQUESTS, negatives=NEGATIVES)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if not data["sent"] or any(r["result"] == "failure" for r in data["trials"]):
        raise SystemExit(1)
