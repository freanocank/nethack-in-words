"""Check one reviewed door action at a time in isolated, unmodified NetHack games."""

import argparse
import json
import os
import re
from collections import Counter, defaultdict, deque
from functools import partial
from time import perf_counter
from unittest.mock import patch

import nhtty
from adventure import Adventure
from experiments.round3.compare import timing
from experiments.round11.replay import check
from experiments.round14.walk import DIRECTION, obstruction, status
from farlook import inspect_cell
from nhtty import DIR_CN, DIRECTIONS, OFFSET
from test_real import isolated_game

BUTTON = {"closed door": "打开这扇门", "open door": "关上这扇门"}
COMMAND = {"closed door": "o", "open door": "c"}
OUTCOME = {
    "The door opens.": ("opened", "open door", 1),
    "The door closes.": ("closed", "closed door", 1),
    "The door resists!": ("resisted", None, 1),
    "This door is locked.": ("locked", "closed door", 0),
}


def position(frame):
    return frame.x, frame.y


def route(frame, target):
    """Independent expected #glance cursor steps, in tty coordinates."""
    x, y = position(frame)
    a, b = target
    while (x, y) != target:
        dx, dy = (a > x) - (a < x), (b > y) - (b < y)
        x, y = x + dx, y + dy
        yield DIRECTIONS[DIRECTION[dx, dy]], (x, y)


def reference(game, target):
    # The first native inspection also handles the one-time farlook tutorial.
    result = inspect_cell(game, *target)
    check(result.ok, "reference_" + result.reason)
    return result.detail


def action(game, row, stage, text, target=None, detail=None):
    """Reject unexpected bytes before they reach tmux, including a second try."""
    start = game.frame
    path = list(route(start, target)) if target else []
    expected = [";"] + [key for key, _ in path] + [";"] if path else []
    if stage == "confirm":
        check(len(path) == 1, "not_adjacent")
        expected += [COMMAND[detail], path[0][0]]
    if stage == "page":
        expected = [" "]
    channel = game.tty.control()
    send = channel.send
    keys = []
    entry = {"stage": stage, "text": text, "keys": keys}
    row["actions"].append(entry)

    def guard(key):
        frame = game.frame
        i = len(keys)
        entry["attempt"] = key
        check(i < len(expected) and key == expected[i], "unexpected_key")
        if stage == "page":
            check(frame.mode == "more" and "--More--" in frame.prompt, "not_more")
        else:
            check(
                frame.stats == start.stats
                and frame.pets == start.pets
                and frame.rows[1:] == start.rows[1:],
                "map_or_status_changed",
            )
            if i == 0:
                check(frame.mode == "play", "not_ready")
            elif i == 1:
                check(
                    frame.mode == "prompt"
                    and position(frame) == position(start)
                    and frame.message
                    in (
                        "Pick a monster, object or location.",
                        "Move cursor to a monster, object or location:",
                    ),
                    "not_farlook",
                )
            elif i <= len(path) + 1:
                check(position(frame) == path[i - 2][1], "wrong_cursor")
                if key == ";":
                    check(frame.message == detail, "wrong_native_detail")
            elif key in ("o", "c"):
                check(
                    frame.mode == "play"
                    and position(frame) == position(start)
                    and frame.message.endswith(f"({detail})"),
                    "unverified_door",
                )
            else:
                check(
                    frame.mode == "direction"
                    and frame.message == frame.prompt == "In what direction?"
                    and position(frame) == (19, 0),
                    "unexpected_direction_prompt",
                )
        keys.append(key)
        send(key)
        entry.pop("attempt")

    tick = perf_counter()
    try:
        with patch.object(channel, "send", new=guard):
            state = game.act(text, typed=True)
    finally:
        entry["ms"] = round(1000 * (perf_counter() - tick), 3)
        entry["trace"] = [
            [s["key"], f["mode"], f["cursor"], f["message"], f["stats"].get("turn")]
            for s in game.steps
            if (f := s.get("after"))
        ]
    event = state["events"][-1]
    entry.update(
        reply=event["reply"],
        pending=state["pending"],
        button=state["door_action"],
        summary=state["door_summary"],
        turn=game.frame.stats.get("turn"),
    )
    check(keys == expected == [s["key"] for s in game.steps], "incomplete_trace")
    check(not event["model"] and not event["timing"]["model_ms"], "unexpected_model")
    check(game.tty.read().snapshot() == state["frame"], "stale_screen")
    if stage not in ("confirm", "page"):
        f = game.frame
        check(
            f.mode == "play"
            and position(f) == position(start)
            and f.rows[1:] == start.rows[1:]
            and f.stats == start.stats
            and f.pets == start.pets,
            "changed_during_review",
        )
        if not keys:
            check(f.snapshot() == start.snapshot(), "silent_action_changed_frame")
    if stage != "adjacent":
        check(not entry["button"], "unexpected_button")
    if stage not in ("direct", "button"):
        check(not entry["pending"] and not entry["summary"], "unexpected_proposal")
    return entry


def look(game, row, target, detail, stage):
    x, y = target
    adjacent = len(list(route(game.frame, target))) == 1
    entry = action(game, row, stage, f"远看坐标{x},{y}", target, detail)
    check(
        game.events[-1].get("glance")
        == {"x": x, "y": y, "glyph": game.frame.cell(x, y), "detail": detail},
        "wrong_glance",
    )
    button = BUTTON.get(detail) if adjacent else None
    check((entry["button"] or None) == button, "wrong_button")
    return entry["button"]


def direct_text(direction, verb):
    suffix = "边" if direction in ("w", "e") else "方"
    return f"{verb}{DIR_CN[direction]}{suffix}的门"


def propose(game, row, target, detail, direct):
    x, y = target
    d = DIRECTION[x - game.frame.x, y - game.frame.y]
    verb = BUTTON[detail][:2]
    if direct:
        entry = action(game, row, "direct", direct_text(d, verb), target, detail)
    else:
        button = look(game, row, target, detail, "adjacent")
        entry = action(game, row, "button", button)
    summary = entry["summary"]
    check(entry["pending"] == "door", "missing_door_review")
    check(
        re.search(
            rf"{verb}{DIR_CN[d]}(?:边|方|侧)?的门", summary.replace("关闭", "关上")
        )
        and re.search(rf"(?<!\d){x}\s*[,，]\s*{y}(?!\d)", summary),
        "wrong_door_summary",
    )


def exercise(game, row, target, detail, direct):
    # Cancellation and compound text must each invalidate the first approval.
    for stage, text, by_direction in (
        ("cancel", "取消", False),
        ("compound", "确定，再走一步", True),
    ):
        propose(game, row, target, detail, by_direction)
        action(game, row, stage, text)
        action(game, row, "duplicate", "确定")

    propose(game, row, target, detail, direct)
    start = game.frame
    event = action(game, row, "confirm", "确定", target, detail)
    event.update(before=detail, via="direct" if direct else "button")
    message = game.frame.message
    for _ in range(5):
        if game.frame.mode != "more":
            break
        action(game, row, "page", "继续")
    f = game.frame
    check(f.mode == "play" and position(f) == position(start), "moved_or_prompted")
    action(game, row, "duplicate", "确定")
    # Parse just the primary stock sentence. Other creatures can act on the same turn.
    first = message.partition("  ")[0].removesuffix("--More--")
    check(first in OUTCOME, "unknown_native_result")
    outcome, after, elapsed = OUTCOME[first]
    check(outcome != "opened" or detail == "closed door", "opened_open_door")
    check(outcome != "closed" or detail == "open door", "closed_closed_door")
    check(outcome != "locked" or detail == "closed door", "locked_open_door")
    event.update(
        outcome=outcome,
        glyph=f.cell(*target),
        elapsed=f.stats["turn"] - start.stats["turn"],
    )
    check(event["elapsed"] == elapsed, "wrong_elapsed_time")
    if event["trace"][-1][1] == "play":
        verb = BUTTON[detail][:2]
        if outcome == "resisted":
            check(f"没{verb}" in event["reply"], "wrong_resistance_receipt")
        elif outcome == "locked":
            check("门锁着" in event["reply"], "wrong_lock_receipt")
        elif f.cell(*target) in ("+", "-", "|"):
            check(f"已{verb}" in event["reply"], "wrong_success_receipt")
    if f.stats["effects"] or f.stats["hp"] != start.stats["hp"]:
        event["stop"] = "condition_changed"
        return None
    # A pet can cover the open door after the direction key. Never retry.
    if f.cell(*target) not in ("+", "-", "|"):
        event["stop"] = "target_covered"
        return None
    event["after"] = reference(game, target)
    check(event["after"] == (after or detail), "door_state_mismatch")
    return after if outcome in ("opened", "closed") else None


def candidates(frame):
    """A short walk on visible floor, ending one square away, diagonals included."""
    start = position(frame)
    queue = deque([(start, [])])
    seen, inspected = {start}, set()
    while queue:
        (x, y), path = queue.popleft()
        for dx, dy in OFFSET.values():
            point = a, b = x + dx, y + dy
            glyph = frame.cell(a, b)
            # A perpendicular line in a wall is worth inspecting. Never assume
            # it is an open door. A plus can be a spellbook anywhere.
            if point not in inspected and (
                glyph == "+"
                or (
                    glyph == "-" and frame.cell(a, b - 1) == frame.cell(a, b + 1) == "|"
                )
                or (
                    glyph == "|" and frame.cell(a - 1, b) == frame.cell(a + 1, b) == "-"
                )
            ):
                inspected.add(point)
                yield point, path
            if not dx * dy and glyph == "." and point not in seen and len(path) < 8:
                seen.add(point)
                queue.append((point, path + [point]))


def step(game, row, point):
    f = game.frame
    if reason := obstruction(f, point):
        return reason
    if reference(game, point) != "floor of a room":
        return "not_room_floor"
    key = DIRECTIONS[DIRECTION[point[0] - f.x, point[1] - f.y]]
    row["setup"].append(key)
    after = game.press(key)
    if after.mode != "play" or position(after) != point:
        return "interrupted_walk"
    if after.stats["hp"] != f.stats["hp"] or after.stats["effects"]:
        return "condition_changed"


def doors(game, row):
    start = game.frame
    for target, path in candidates(start):
        detail = reference(game, target)
        if detail not in BUTTON:
            look(game, row, target, detail, "not_door")
            continue
        row.update(target=target, initial=detail, path=path)
        if path:
            look(game, row, target, detail, "distant")
        for point in path:
            if reason := status(game, start) or step(game, row, point):
                return reason
        if reason := status(game, start):
            return reason
        if game.frame.cell(*target) != start.cell(*target):
            return "target_changed"
        check(reference(game, target) == detail, "target_mismatch")
        x, y = target
        row.update(
            direction=DIRECTION[x - game.frame.x, y - game.frame.y],
            hero=position(game.frame),
        )
        for d, (dx, dy) in OFFSET.items():
            point = game.frame.x + dx, game.frame.y + dy
            if game.frame.cell(*point) not in ("-", "|") or point == target:
                continue
            if reference(game, point) == "wall":
                look(game, row, point, "wall", "wall")
                action(game, row, "wall_direct", direct_text(d, "关上"), point, "wall")
                break
        direct = row["game"] % 2 == 0
        other = exercise(game, row, target, detail, direct)
        if other and not status(game, start):
            # A new explicit request to reverse a verified change, never a retry.
            exercise(game, row, target, other, not direct)
        return "door"
    return "no_reachable_door"


def book(game, row):
    """Produce a genuine adjacent '+' by dropping a non-combat book on the stairs."""
    item = next(
        (
            i
            for i in game.items
            if "spellbook of " in i["raw"] and "force bolt" not in i["raw"]
        ),
        None,
    )
    if not item:
        return "no_book"
    start = game.frame
    target = position(start)
    row.update(target=target, item=item["raw"])
    if reason := status(game, start):
        return reason
    prompt = game.press("d")
    check(
        prompt.mode == "item" and prompt.prompt.startswith("What do you want to drop?"),
        "drop_prompt",
    )
    row["setup"] += ["d", item["letter"]]
    dropped = game.press(item["letter"])
    if dropped.mode != "play" or position(dropped) != target:
        return "interrupted_drop"
    check("spellbook" in dropped.message, "wrong_drop")
    for d in ("w", "e", "n", "s"):
        dx, dy = OFFSET[d]
        point = start.x + dx, start.y + dy
        if obstruction(dropped, point):
            continue
        if reason := status(game, start) or step(game, row, point):
            return reason
        if game.frame.cell(*target) != "+":
            return "book_covered"
        detail = reference(game, target)
        check(
            "spellbook" in detail and "closed door" in game.frame.message,
            "not_ambiguous_book",
        )
        look(game, row, target, detail, "book")
        direction = DIRECTION[-dx, -dy]
        action(game, row, "book_direct", direct_text(direction, "打开"), target, detail)
        return "book"
    return "no_open_floor"


def run(games, books=0):
    rows, times = [], defaultdict(list)
    factory = partial(Adventure, glances=True, door_review=True)
    for i in range(games + books):
        role = "wizard" if i >= games else "valkyrie"
        row = {"game": i + 1, "role": role, "setup": [], "actions": []}
        rows.append(row)
        try:
            with (
                patch.dict(nhtty.ROLES, {"wizard": "-wiz-hum-fem-neu"}),
                patch("test_real.Adventure", factory),
                isolated_game(role) as game,
            ):
                try:
                    check(
                        game.tty.persistent
                        and game.adviser is None
                        and game.glances
                        and game.door_review,
                        "wrong_setup",
                    )
                    check(game.frame.mode == "play" and game.items, "missing_start")
                    row["outcome"] = (book if role == "wizard" else doors)(game, row)
                except Exception:
                    row["last"] = game.frame.snapshot()
                    raise
        except Exception as exc:  # noqa: BLE001 - keep all failed starts
            row.update(outcome="error", error=f"{type(exc).__name__}: {str(exc)[:240]}")
    attempted = [a for r in rows for a in r["actions"]]
    passed = [r for r in rows if r["outcome"] in ("door", "book")]
    entries = [a for r in passed for a in r["actions"]]
    for a in entries:
        times[a["stage"]].append(a["ms"])
    confirmed = [a for a in entries if a["stage"] == "confirm"]
    return {
        "games": len(rows),
        "verified": len(passed),
        "cases": Counter(r["outcome"] for r in passed),
        "unavailable": Counter(
            r["outcome"] for r in rows if r["outcome"] not in ("door", "book", "error")
        ),
        "failures": [r["game"] for r in rows if r["outcome"] == "error"],
        "attempted_stages": Counter(a["stage"] for a in attempted),
        "observed_outcomes": Counter(a["outcome"] for a in attempted if "outcome" in a),
        "stages": Counter(a["stage"] for a in entries),
        "zero_key": Counter(a["stage"] for a in entries if not a["keys"]),
        "directions": Counter(r["direction"] for r in passed if "direction" in r),
        "directions_requested": Counter(
            a["text"] for a in entries if a["stage"] == "direct"
        ),
        "outcomes": Counter(a["outcome"] for a in confirmed),
        "confirmed_by": Counter(a["via"] for a in confirmed),
        "stopped": Counter(a["stop"] for a in confirmed if "stop" in a),
        "timing_ms": {stage: timing(ms) for stage, ms in times.items()},
        "trials": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--games", type=int, default=36)
    parser.add_argument(
        "--books",
        type=int,
        default=0,
        help="Additional wizard games with real spellbooks",
    )
    args = parser.parse_args()
    if min(args.games, args.books) < 0 or args.games + args.books == 0:
        parser.error("Specify at least one game")
    os.environ["NH_FAST_TTY"] = "1"
    result = run(args.games, args.books)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if (
        result["failures"]
        or (args.games and not result["cases"]["door"])
        or (args.books and not result["cases"]["book"])
    ):
        raise SystemExit(1)
