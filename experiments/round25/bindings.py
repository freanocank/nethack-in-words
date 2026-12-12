"""Ask vanilla NetHack's & command about the 21 keys in the Chinese help panel."""

import argparse
import json
import os
from collections import Counter

from experiments.round11.replay import ROLES, check
from test_real import isolated_game

# Independent expectations. Do not use the client command or movement tables.
COMMANDS = {
    "i": "inventory",
    ":": "look",
    "s": "search",
    ".": "wait",
    ",": "pickup",
    "d": "drop",
    "e": "eat",
    "<": "up",
    ">": "down",
    "S": "save",
    "o": "open",
    "c": "close",
    ";": "glance",
}
MOVES = {
    "y": ("northwest", "upper left"),
    "k": ("north", "up"),
    "u": ("northeast", "upper right"),
    "h": ("west", "left"),
    "l": ("east", "right"),
    "b": ("southwest", "lower left"),
    "j": ("south", "down"),
    "n": ("southeast", "lower right"),
}
TIP = "Ask about '&' or '?' to get more info.--More--"


def unchanged(game, start):
    f = game.frame
    check(
        not f.dead
        and f.stats == start.stats
        and f.pets == start.pets
        and f.rows[1:] == start.rows[1:],
        "changed_map_or_status",
    )
    check(game.tty.read().snapshot() == f.snapshot(), "stale_tty")


def query(game, start, key, first):
    """The queried byte can be a command in play. Only send it to this exact prompt."""
    f = game.frame
    check(
        f.mode == "play" and (f.x, f.y) == (start.x, start.y) and not game.pending,
        "not_at_hero",
    )
    unchanged(game, start)
    f = game.press("&")
    if first and f.mode == "more":
        check(f.y == 0 and f.message == f.prompt == TIP, "unexpected_tip")
        unchanged(game, start)
        f = game.press(" ")
    check(
        f.mode == "prompt"
        and f.message == f.prompt == "What command?"
        and (f.x, f.y) == (14, 0),
        "not_whatdoes",
    )
    unchanged(game, start)
    answer = game.press(key)
    check(
        answer.mode == "play" and (answer.x, answer.y) == (start.x, start.y),
        "not_back_in_play",
    )
    unchanged(game, start)
    return answer.message


def trial(game, row):
    start = game.frame
    check(game.adviser is None and "turn" in start.stats, "wrong_setup")
    row.update(turn=start.stats["turn"], cursor=[start.x, start.y])
    game.steps = []
    answers = {}
    for key in (*COMMANDS, *MOVES):
        row["current"] = key
        message = query(game, start, key, not answers)
        row["answer"] = message
        check(message.startswith(key + "  "), "wrong_key")
        if key in MOVES:
            compass, screen = MOVES[key]
            name = "move" + compass
            check(
                message[1:].strip() == f"move {compass} (screen {screen}) (#{name}).",
                "wrong_direction",
            )
        else:
            name = COMMANDS[key]
            check(message.endswith(f"(#{name})."), "wrong_command")
        answers[key] = message
        row["checked"] += 1
    row.pop("current")
    row.pop("answer")
    row["keys"] = "".join(step["key"] for step in game.steps)
    row["end_turn"] = game.frame.stats["turn"]
    return answers


def run(games):
    rows, bindings = [], {}
    for i in range(games):
        role = ROLES[i % len(ROLES)]
        row = {"game": i + 1, "role": role, "checked": 0}
        rows.append(row)
        try:
            with isolated_game(role) as game:
                answers = trial(game, row)
                if not bindings:
                    bindings = answers
                check(bindings == answers, "inconsistent_descriptions")
        except Exception as exc:  # noqa: BLE001 - report every failed start
            row["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    passed = [r for r in rows if "error" not in r]
    return {
        "games": games,
        "verified_by_role": Counter(r["role"] for r in passed),
        "verified_queries": sum(r["checked"] for r in passed),
        "bindings": bindings,
        "failures": [r["game"] for r in rows if "error" in r],
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=4)
    args = parser.parse_args()
    if args.games < 1:
        parser.error("Expected a positive game count")
    os.environ.setdefault("NH_FAST_TTY", "1")
    result = run(args.games)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["failures"]:
        raise SystemExit(1)
