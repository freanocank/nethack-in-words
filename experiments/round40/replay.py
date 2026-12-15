"""Two separate approvals, with byte checks and an independent gold balance."""

import re
from functools import partial
from unittest.mock import patch

from experiments.round11.replay import check
from experiments.round15.replay import act, quiet
from experiments.round35.replay import confirm
from experiments.round36 import replay
from experiments.round39.replay import CLIENT as WALKER
from experiments.round39.replay import prepare

CLIENT = partial(
    WALKER,
    collect_gold=True,
    ground_followups=True,
    ground_roles=True,
    reuse_floor=True,
)


def pickup(g, row):
    f = g.frame
    count = g.pending["count"]
    total = g.pending["item"].count
    sent = []
    row["pickup_keys"] = sent
    channel = g.tty.control()
    send = channel.send
    command = (str(count) if count < total else "") + ","

    def guard(value):
        current = g.frame
        if value == "i":
            check(
                current.mode == "play" and (not sent or command in sent),
                "unexpected_inventory",
            )
        elif value in ("\x1b", " "):
            check(current.mode in ("menu", "more"), "unexpected_page")
        elif value == ":":
            check(
                sent and sent[0] == "i" and ":" not in sent and current.mode == "play",
                "unexpected_look",
            )
        else:
            check(
                value == command and sent[-1:] == [":"] and command not in sent,
                "unexpected_key",
            )
            check(
                current.message == f.message
                and current.stats == f.stats
                and current.pets == f.pets
                and current.rows[1:] == f.rows[1:]
                and current.mode == "play"
                and current.snapshot() == g.tty.read().snapshot(),
                "changed",
            )
        sent.append(value)
        send(value)

    with patch.object(channel, "send", guard):
        state, event = act(g, row, "pickup", "确认拾取")
    row["pickup"] = event["reply"]
    row["taken"] = count
    row["after"] = g.frame.stats["gold"]
    check(
        sent.count(command) == 1
        and not state["pending"]
        and row["after"] == row["money"] + count
        and g.frame.stats["turn"] == f.stats["turn"] + 1,
        "wrong_delta",
    )
    if g.frame.mode != "play":
        return "message_after_pickup"
    check(not quiet(g, row, "again", "确认拾取")[0]["pending"], "duplicate")
    if count < total:
        row["remaining"] = g.press(":").message
        remaining = total - count
        check(
            ("a gold piece." if remaining == 1 else f"{remaining} gold pieces.")
            in row["remaining"],
            "wrong_remainder",
        )
        return "partial"
    return "all"


def trial(g, row):
    if reason := prepare(g, row):
        return reason
    text = row["text"].replace("走到", "去捡")
    row["text"] = text
    state, event = quiet(g, row, "request", text)
    if not state["pending"]:
        return "refused"
    path = event["path"]
    check(
        path["goal"] == row["goal"]
        and state["pending"] == "route_walk"
        and "另行确认" in event["reply"],
        "bad_offer",
    )
    row["preview"] = event["reply"]
    result = confirm(g, row, path, 20, gold=True, collect=True)
    if result != "arrived":
        return result
    check(g.frame.stats["gold"] == row["money"], "early_pickup")
    if not g.pending:
        return "no_pickup_offer"
    f = g.frame
    row["floor"] = f.message
    m = re.fullmatch(
        r"You see here (a gold piece|([1-9][0-9]*) gold pieces)\.", f.message
    )
    check(
        m
        and g.pending["count"] == int(m[2] or 1)
        and g.pending["intent"].get("after_walk"),
        "unverified_amount",
    )
    if row["index"] % 5 == 0:
        check(not quiet(g, row, "cancel", "取消")[0]["pending"], "cancel")
        check(not quiet(g, row, "stale", "确认拾取")[0]["pending"], "stale")
        return "cancelled"
    if row["index"] % 2 and g.pending["count"] > 1:
        state, event = quiet(g, row, "edit", "只拿一枚")
        check(state["arrival_pickup"] and state["ground_count"] == 1, "edit")
    return pickup(g, row)


if __name__ == "__main__":
    with patch.object(replay, "CLIENT", CLIENT):
        replay.main(trial)
