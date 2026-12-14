"""Verify ordered contrasts before and after each correction using Git archives."""

import json
from pathlib import Path

from experiments.round24.snapshots import INPUTS
from experiments.round26.evaluate import MODES, SUITES
from experiments.verify_trials import Trials

HERE = Path(__file__).resolve().parent
RUNS = {
    "before": ("9b7fa3c", ["crossing"]),
    "first": ("ccfad88", ["crossing"]),
    "middle": ("5f6fb2f", ["turn"]),
    "after": ("05e1cb4", ["turn"]),
    "final": ("d87fe89", ["crossing", "turn"]),
    "exit": ("27060ec", ["exit"]),
    "revised": ("0220e8e", ["crossing", "turn", "exit"]),
}


def verify():
    reports = json.loads((HERE / "scores.json").read_text())
    for folder, (rev, groups) in RUNS.items():
        check = Trials(
            "round26",
            dict.fromkeys(groups, rev),
            MODES,
            INPUTS,
            {name: 3 * SUITES[name][0] for name in groups},
        )
        check.verify(reports[folder])


if __name__ == "__main__":
    verify()
