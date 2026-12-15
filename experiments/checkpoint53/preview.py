"""Run from a project's root via PYTHONPATH=. on either R48 or R53."""

import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from experiments.round42.opening import client
from experiments.round45.contrast import MORE
from experiments.round48.head import guarded
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
DIGEST = "73fe987799764bf0f87dd95ea45c6a5be69147810cda2c99ef6094be3881aae3"


def options(version, enabled):
    features = dict(
        door_walk=True,
        approach_filter=guarded(),
        stock_counts=True,
        stock_take=True,
        recount=True,
        stock_filter=MORE.load_light(),
    )
    if version == 53:
        features.update(
            arrival_gold=True,
            spoken_targets=True,
            resume_walk=True,
            avoid_retrace=True,
            pet_wait=True,
        )
    if not enabled:
        features.update(approach_filter=None, stock_filter=None)
    return features


def run(version):
    source = HERE / "mixed.tsv"
    assert hashlib.sha256(source.read_bytes()).hexdigest() == DIGEST
    cases = [line.split("\t") for line in source.read_text().splitlines()]
    features = options(version, True)
    rows = []
    with client(True, **features) as adviser, isolated_game("archeologist") as g:
        assert g.frame.mode == "play"
        frame = g.frame.snapshot()
        filters = {k: v for k, v in vars(g).items() if k.endswith("_filter")}
        with patch.object(
            g.tty, "send", side_effect=AssertionError("unexpected input")
        ) as send:
            for enabled in (False, True):
                g.adviser = adviser if enabled else None
                for key, value in filters.items():
                    setattr(g, key, value if enabled else None)
                for warm in ("观察周围", "我想瞧瞧自己随身带着啥"):
                    g.preview(warm)
                for task, *phrases in cases:
                    for kind, text in zip(
                        ("direct", "casual", "negative"), phrases, strict=True
                    ):
                        begin = perf_counter()
                        preview = g.preview(text)
                        ms = round((perf_counter() - begin) * 1000, 3)
                        plan = g.preview_cache["intent"]
                        rows.append(
                            dict(
                                model=enabled,
                                task=task,
                                kind=kind,
                                text=text,
                                source=preview["source"],
                                intent=plan,
                                ms=ms,
                            )
                        )
                assert not g.pending and g.frame.snapshot() == frame
                send.assert_not_called()
    return rows


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("version", type=int, choices=[48, 53])
    p.add_argument("output", type=Path)
    args = p.parse_args()
    rows = run(args.version)
    with args.output.open("x") as out:
        json.dump(rows, out, indent=2, ensure_ascii=False)
        out.write("\n")
