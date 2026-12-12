"""Compare immediate door attempts and specific proposals on frozen terminal scenes."""

import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import actions
from adventure import Adviser
from experiments.round3.compare import timing
from experiments.round5.data import digest
from experiments.round11.test_farlook import PICK
from experiments.round15.head import load_light as step
from experiments.round15.test_guard import screen
from experiments.round17.head import load_light as edit
from experiments.round18.test_reuse import Session
from experiments.round19.slots import load_light as role
from experiments.round21.head import load_light as meal
from experiments.round22.evaluate import Meter
from nhtty import DIRECTIONS, OFFSET, Frame

HERE = Path(__file__).resolve().parent
HASHES = {
    "focus": "dcca9a6fa5a28c46c7bd5d59dcaf67a6f8ed2b474d83ebba1c72041ff3ef3e4b",
    "hall": "39a23e20ecc6a434596c9f894c500a3614d69863b2a9d614101cfa34ace67808",
    "blind": "c5bbf7d648a354bd154d0612b45fd0212587ff69ff4167d712f5581ab252d264",
}
SIZES = dict.fromkeys(HASHES, 120)
MODES = ("round22", "offline", "current")
NAMES = dict(
    w="left",
    n="up",
    s="down",
    e="right",
    nw="up_left",
    ne="up_right",
    sw="down_left",
    se="down_right",
)
MOVES = {v: k for k, v in DIRECTIONS.items()}
COMMAND = {"o": "open", "c": "close"}
ROOM = {
    (6, 4): ("+", "closed door"),
    (7, 3): ("|", "open door"),
    (10, 3): ("+", "closed door"),
}
HALL = {
    (8, 4): ("+", "closed door"),
    (7, 5): ("-", "open door"),
    (6, 5): ("+", "an indigo spellbook"),
    (7, 3): ("-", "wall"),
    (6, 4): ("|", "wall"),
    (10, 3): ("+", "closed door"),
}


FOCUS = dict(right=(8, 4), down=(7, 5), book=(6, 5), wall=(7, 3), far=(10, 3))


def suites():
    groups = {}
    seen = set()
    for name, value in HASHES.items():
        path = HERE / f"{name}.json"
        if digest(path) != value:
            raise ValueError(f"Modified {name}")
        rows = []
        allowed = ("right", "down") if name != "blind" else ("left", "up")
        for i, row in enumerate(json.loads(path.read_bytes())):
            text, op, d = row["text"], row["op"], row["direction"]
            focus = row.get("focus")
            if name == "focus" and (focus not in FOCUS or (d and d != focus)):
                raise ValueError((name, i))
            if (
                (op, d)
                not in ((None, None), ("open", allowed[0]), ("close", allowed[1]))
                or not text.isprintable()
                or not text.strip()
                or (text, focus) in seen
            ):
                raise ValueError((name, i))
            rows.append(dict(index=i, text=text, target=f"{op}:{d}" if op else ""))
            if focus:
                rows[-1]["focus"] = focus
            seen.add((text, focus))
        if len(rows) != SIZES[name] or sum(bool(r["target"]) for r in rows) != 60:
            raise ValueError(name)
        groups[name] = rows
    return groups


class Attempt(Exception):
    """Stop unrelated terminal actions safely in simulation."""


def line(frame, message, pos=None):
    return Frame(
        "\n".join([message, *frame.rows[1:]]),
        *(pos or (frame.x, frame.y)),
        pets=frame.pets,
    )


class Trial(Session):
    def __init__(self, tiles=None, **kwargs):
        super().__init__()
        self.tiles = ROOM if tiles is None else tiles
        g = self.game
        g.route_steps = g.glances = g.locates = g.portions = g.reserves = (
            g.review_context
        ) = g.revisions = True
        g.ground_roles = g.meal_review = g.meal_list = g.door_review = True
        g.frame = g.map_frame = self.start = screen(
            tiles={k: v[0] for k, v in self.tiles.items()}, **kwargs
        )
        g.tty.send = self.exchange
        self.keys = []
        self.looking = False
        self.writes = []
        self.actual = ""

    def exchange(self, before, ch):
        self.keys.append(ch)
        if self.looking:
            if ch == ";":
                self.looking = False
                glyph, detail = self.tiles.get(
                    (before.x, before.y), (".", "floor of a room")
                )
                return line(
                    self.start,
                    f"{glyph}        a spellbook or a closed door ({detail})"
                    if glyph == "+"
                    else f"{glyph}        a wall or an open door ({detail})",
                )
            if ch in MOVES:
                dx, dy = OFFSET[MOVES[ch]]
                point = before.x + dx, before.y + dy
                return line(
                    before, self.tiles.get(point, (".", "floor of a room"))[1], point
                )
        elif before.mode == "play" and ch == ";":
            self.looking = True
            return line(before, PICK)
        elif before.mode == "play" and ch in COMMAND:
            self.writes.append(ch)
            return line(before, "In what direction?", (19, 0))
        elif before.mode == "direction" and ch in MOVES and self.writes:
            self.actual = COMMAND[self.writes[-1]] + ":" + NAMES[MOVES[ch]]
            self.writes.append(ch)
            return self.start
        raise Attempt(ch)


def measure(rows, mode, adviser, repeat, name, *, tiles=None, door_filter=None):
    heads = (None,) * 4 if mode == "offline" else (step(), edit(), role(), meal())

    def run(row):
        trial = Trial(tiles if tiles is not None else HALL if name != "blind" else ROOM)
        game = trial.game
        game.door_review = mode != "round22"
        game.door_filter = door_filter
        game.adviser = None if mode == "offline" else adviser
        (
            game.step_filter,
            game.ground_edit_filter,
            game.ground_slot_filter,
            game.meal_filter,
        ) = heads
        game.fast_meals = bool(game.meal_filter)
        if "focus" in row:
            x, y = FOCUS[row["focus"]]
            trial.say(f"远看坐标{x},{y}")
            if not game.glance_info or game.glance_info["detail"] != HALL[x, y][1]:
                raise AssertionError((name, row["index"]))
            trial.keys.clear()
        other = False
        t = perf_counter()
        try:
            trial.say(row["text"])
        except Attempt:
            other = True
        ms = 1000 * (perf_counter() - t)
        if "error" in game.intent:
            raise AssertionError((row["index"], game.intent))
        pending = game.pending or {}
        intent = pending.get("intent", {})
        actual = trial.actual
        if (
            pending.get("type") in ("door", "confirm", "clause")
            and intent.get("op") in ("open", "close")
            and intent.get("direction") in NAMES
        ):
            actual = intent["op"] + ":" + NAMES[intent["direction"]]
        return dict(
            **row,
            actual=actual,
            keys=trial.keys,
            attempt=other,
            writes=trial.writes,
            source=game.source,
            prediction=actions.normalize(game.intent),
            calls=game.clock.calls,
            **(
                {"scored": hasattr(game.clock, "door_score")}
                if tiles is not None
                else {}
            ),
            pending=pending.get("type"),
        ), ms

    data, times = [], []
    for row in rows[:3]:
        run(row)
    for r in range(repeat):
        for i, row in enumerate(rows):
            entry, ms = run(row)
            if not r:
                data.append(entry)
            elif data[i] != entry:
                raise AssertionError(i)
            times.append(ms)
    return dict(
        rows=data,
        stats=dict(
            positive=sum(bool(a["target"]) for a in data),
            negative=sum(not a["target"] for a in data),
            hits=sum(bool(a["target"]) and a["target"] == a["actual"] for a in data),
            wrong=sum(
                bool(a["actual"] and a["target"]) and a["actual"] != a["target"]
                for a in data
            ),
            false_accept=sum(bool(a["actual"]) and not a["target"] for a in data),
            premature=sum(bool(a["writes"]) for a in data),
            unresolved=sum(len(a["writes"]) == 1 for a in data),
            attempts=sum(a["attempt"] for a in data),
            calls=sum(a["calls"] for a in data),
            ms=timing(times),
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("positive repeats required")
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    groups = suites()
    args.output.mkdir(parents=True, exist_ok=False)
    adviser = Adviser("mini14")
    try:
        adviser.loader.result()
        with patch("adventure.Clock", Meter):
            for mode in MODES:
                report = {
                    n: measure(rows, mode, adviser, args.repeats, n)
                    for n, rows in groups.items()
                }
                for n, r in report.items():
                    print(
                        mode,
                        n,
                        {k: v for k, v in r["stats"].items() if k != "by_state"},
                        flush=True,
                    )
                (args.output / f"{mode}.json").write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n"
                )
    finally:
        adviser.pool.shutdown()


if __name__ == "__main__":
    main()
