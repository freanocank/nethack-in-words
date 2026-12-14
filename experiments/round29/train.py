"""Choose the operating point on held-out synthetic data after live filters."""

import argparse
import json

import howto
from experiments.round28.train import train
from experiments.round29 import data, model


def calibrate():
    scores, _ = model.old.read(model.WEIGHTS)
    cases = []
    for text, y in data.splits()[1]:
        if howto.live_candidate(text) and not model.blocked(text):
            t = model.focus(text)
            label, p, s = scores(t)
            rule = howto.rules(t)[0]
            if rule not in (label, "none") or model.old.reject_topic(
                model.old.normalize(t), label
            ):
                continue
            cases.append((label == y, p, s, rule == "none"))
    best = None
    for scope in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
        for topic in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99):
            for novel in (0.95, 0.97, 0.99, 0.999):
                if novel < topic:
                    continue
                hits = wrong = 0
                for correct, p, s, new in cases:
                    if s >= scope and p >= (novel if new else topic):
                        hits += correct
                        wrong += not correct
                rank = hits - 25 * wrong, -wrong, scope, topic, novel
                if best is None or rank > best:
                    best = rank
                    cuts = dict(scope=scope, topic=topic, novel=novel)
                    result = dict(hits=hits, wrong=wrong)
    with model.LIMITS.open("x") as f:
        f.write(json.dumps(cuts, indent=2) + "\n")
    print(cuts, result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy-only", action="store_true")
    if not parser.parse_args().policy_only:
        train(model.OUT, splits=data.splits, min_count=15)
    calibrate()
