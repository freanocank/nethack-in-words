"""Fit and benchmark single-door request classifiers entirely offline."""

import argparse

from experiments.binary_train import Trainer
from experiments.round24 import data
from experiments.round24.head import HEAD, OUT

SEED = 24011


def splits():
    return tuple(
        [
            dict(text=text, label=label, group="request" if label else "other")
            for text, label in data.generate(name)
        ]
        for name in ("train", "dev")
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latency", action="store_true")
    trainer = Trainer(HEAD, SEED)
    if parser.parse_args().latency:
        trainer.benchmark(OUT)
    else:
        trainer.train(OUT, splits)
