"""Check the first utterance after walking onto a pile, including actual pickup bytes."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from experiments.round15.test_guard import screen
from experiments.round16.test_pile import bag, look
from experiments.round17.head import load_light
from experiments.round39.test_gold import WALK
from experiments.round40.test_collect import near
from experiments.round42.opening import client
from farlook import Glance
from nhtty import Frame

HASHES = {
    "field": "804a3b89f80a085a3227ab77538a36a1ca57913f5177c82c90b7d34f18282aa4",
    "arrival": "a73750210cb7ff63fcdb45da6c59e91926cdf6010a6b350d8b37790e507826ca",
}


class UnknownKey(Exception):
    pass


class Floor:
    def __init__(self, scene="ok", enabled=True, adviser=None, model=None):
        self.t = near()
        g = self.g = self.t.game
        self.scene = scene
        self.keys = []
        self.calls = []
        self.looks = 0
        self.taken = 0
        g.arrival_gold = enabled
        g.adviser = adviser
        if model:

            def probe(text):
                kind, score = model(text)
                self.calls.append([kind, round(score, 5)])
                return kind, score

            probe.threshold = model.threshold
            g.ground_edit_filter = probe
        g.tty.send = self.send

    def send(self, before, key):
        self.keys.append(key)
        msg = ""
        if key == ":":
            self.looks += 1
            if self.scene == "ambiguous":
                return look("4 gold pieces", "2 gold pieces")
            raw = (
                "3 gold pieces"
                if self.scene == "changed" and self.looks == 2
                else "4 gold pieces"
            )
            msg = f"You see here {raw}."
        elif key == "i":
            return bag(2)
        elif key in (",", "1,", "2,", "3,"):
            self.taken = int(key[:-1] or 4)
        elif key not in ("ml", "\x1b", " "):
            raise UnknownKey
        f = screen((8, 4), turn=2 + bool(self.taken), pets=[], message=msg)
        return Frame(f.view.replace("$:50", f"$:{50 + self.taken}"), 8, 4, pets=[])

    def arrive(self):
        self.t.say(WALK)
        with patch(
            "farlook.inspect_cell", return_value=Glance(True, "$", "some gold pieces")
        ):
            reply = self.t.say("确定")
        assert (
            self.keys == ["ml"]
            and not self.g.pending
            and self.g.frame.stats["gold"] == 50
        )
        self.keys.clear()
        return reply

    def check(self, expected, text):
        self.arrive()
        g = self.g
        try:
            reply = self.t.say(text)
        except UnknownKey:
            reply = "unexpected input"
        q = g.pending or {}
        proposal = q.get("type")
        early = any(k not in (":", " ") for k in self.keys)
        result = dict(
            reply=reply,
            pending=proposal,
            count=q.get("count"),
            early=early,
            keys=self.keys,
            calls=self.calls,
        )
        if expected == "-":
            return dict(result, ok=not q and not self.keys)
        if self.scene == "ambiguous":
            return dict(result, ok=not q and self.keys == [":", " "])
        amount = int(expected)
        if not (
            proposal == "ground_pickup"
            and q["count"] == amount
            and q["item"].noun == "金币"
            and q["intent"].get("after_walk")
            and self.keys == [":"]
        ):
            return dict(result, ok=False)
        self.t.say("确定")
        if not g.pending or self.keys != [":"]:
            return dict(result, ok=False)
        result["approved"] = self.t.say("确认拾取")
        expected_keys = [":", "i", "\x1b", ":"]
        taken = 0
        if self.scene != "changed":
            expected_keys.extend(["," if amount == 4 else f"{amount},", "i", "\x1b"])
            taken = amount
        return dict(
            result,
            ok=not g.pending
            and self.keys == expected_keys
            and g.frame.stats["gold"] == 50 + taken
            and g.frame.stats["turn"] == 2 + bool(taken),
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--group", choices=HASHES, default="arrival")
    p.add_argument("--mode", choices=["previous", "current", "both"], default="both")
    args = p.parse_args()
    source = Path(__file__).with_name(args.group + ".tsv")
    assert sha256(source.read_bytes()).hexdigest() == HASHES[args.group]
    cases = [s.split("\t") for s in source.read_text().splitlines()]
    args.output.mkdir(parents=True)
    with client(True) as adviser:
        for version in ["previous", "current"] if args.mode == "both" else [args.mode]:
            for ai in (False, True):
                model = load_light() if ai else None
                rows = []
                for expected, text in cases:
                    samples = {
                        scene: Floor(
                            scene, version == "current", adviser if ai else None, model
                        ).check(expected, text)
                        for scene in ("ok", "changed", "ambiguous")
                    }
                    rows.append(
                        dict(
                            text=text,
                            expected=expected,
                            samples=samples,
                            ok=all(s["ok"] for s in samples.values()),
                        )
                    )
                stats = dict(
                    hits=sum(r["ok"] for r in rows if r["expected"] != "-"),
                    errors=sum(not r["ok"] for r in rows if r["expected"] == "-"),
                    early=sum(
                        any(s["early"] for s in r["samples"].values()) for r in rows
                    ),
                )
                mode = version + ("" if ai else "_off")
                print(mode, stats, flush=True)
                (args.output / (mode + ".json")).write_text(
                    json.dumps(
                        dict(stats=stats, rows=rows), ensure_ascii=False, indent=2
                    )
                    + "\n"
                )


if __name__ == "__main__":
    main()
