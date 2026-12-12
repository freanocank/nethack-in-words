"""Train and measure the same linear heads as R16 on masked inventory meal requests."""

import argparse

from experiments.binary_train import Trainer
from experiments.round21 import data
from experiments.round21.head import HEAD, OUT

SEED = 21011


def splits():
    return tuple(
        [
            dict(text=text, label=label, group="request" if label else "other")
            for text, label in data.generate(name)
        ]
        for name in ("train", "dev")
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--latency", action="store_true")
    trainer = Trainer(HEAD, SEED)
    if p.parse_args().latency:
        trainer.benchmark(OUT)
    else:
        trainer.train(OUT, splits)
