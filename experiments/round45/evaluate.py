"""Compare fixed scorers on the same original game, with no approval or in-game movement."""

import argparse
import hashlib
import json
from pathlib import Path

import stock_count
from experiments.round3.compare import timing
from experiments.round15.head import normalize
from experiments.round42.opening import client
from experiments.round43.evaluate import ask, setup
from experiments.round45.contrast import MORE, augmented
from experiments.round45.data import HEAD, OUT
from test_real import isolated_game

HERE = Path(__file__).resolve().parent
HASHES = {
    "client": "c1603fe0e968ccdeba838e378ce9b01034a835640223cb56e361ebc880be6d55",
    "fresh": "92a7167c2347d2e829841dfe7fe60e3d512fc02e3a98ea27d5217f841a227837",
    "field": "bd61fc62bbe1c01a0b42d8ce383297fc9748b93fda6548a50040ff2b04a1ed56",
    "open": "2672a02c912ff5b7ca33445952f3769efff304d5394b2ef6a6183bfae90a6fa9",
}


def cases(group):
    path = HERE / (group + ".tsv")
    if hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[group]:
        raise ValueError("Test changed")
    rows = [line.split("\t") for line in path.read_text().splitlines()]
    reserved = {normalize(r["text"]) for split in augmented() for r in split}
    for noun, _, text in rows:
        key = normalize(text)
        if key in reserved:
            raise ValueError(text)
        reserved.add(key)
    return rows


def cues_only(text):
    return float(not any(HEAD.cues(text)))


cues_only.threshold = 0.5


def scorers(out):
    import torch

    from experiments.encoder.model import BASE, load_model
    from experiments.round5.data import LEGACY
    from experiments.round45.train import load_tuned

    torch.set_num_threads(1)
    return {
        "rules": None,
        "previous": None,
        "cues": cues_only,
        "char": HEAD.load_light(out / "char.json"),
        "char_cues": HEAD.load_light(out / "char_cues.json"),
        "frozen": HEAD.load(load_model(LEGACY, BASE).eval(), out / HEAD.weights.name),
        "tuned": load_tuned(out),
        "contrast": MORE.load_light(out / MORE.light.name),
    }


def measure(g, prompts, truth, drafts=False):
    rows = []
    for case in prompts:
        row = ask(g, case, truth)
        event = g.events[-1]
        if row["pending"]:
            event = g.events[-2]
        info = event.get("stock")
        if info:
            row["stock"] = info
            if info["target"] != case[0]:
                row["ok"] = False
            elif case[1] == "P" and info["counts"] == {"P": truth[case[0]]["P"]}:
                n = truth[case[0]]["P"]
                # A pack-only answer can come via the legacy inventory listing.
                if (f"背包里有 {n} 件匹配物品。" if n else "背包里没找到符合") in row[
                    "reply"
                ]:
                    row["ok"] = not row["pending"]
        row["ms_model"] = event["timing"]["model_ms"]
        if drafts and not row["ok"] and case[1] != "-" and g.intent.get("stock_draft"):
            panel = stock_count.panel(g)
            (draft,) = panel["examples"]
            if row["keys"] or row["pending"]:
                raise RuntimeError("Draft should be read-free")
            reply = ask(g, (*case[:2], draft), truth)
            answer = g.events[-1].get("stock")
            expected = {place: truth[case[0]][place] for place in case[1]}
            reply["ok"] = (
                answer == dict(target=case[0], counts=expected)
                and not reply["pending"]
                and (
                    reply["ok"]
                    or (
                        case[1] == "P"
                        and (
                            "件匹配物品" in reply["reply"]
                            or "没找到符合" in reply["reply"]
                        )
                    )
                )
            )
            row["draft"] = reply
        rows.append(row)
    pos = [r for r in rows if r["scope"] != "-"]
    neg = [r for r in rows if r["scope"] == "-"]
    return dict(
        rows=rows,
        stats=dict(
            positive=len(pos),
            recovered=sum(bool(r.get("draft", {}).get("ok")) for r in pos),
            hits=sum(r["ok"] for r in pos),
            negative=len(neg),
            errors=sum(not r["ok"] for r in neg),
            wrong_scope=sum(bool(r.get("stock")) and not r["ok"] for r in pos),
            pending=sum(bool(r["pending"]) for r in rows),
            queries_ms=timing([r["ms"] for r in pos if r["ok"]]),
        ),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=HASHES, default="open")
    parser.add_argument("--model", type=Path, default=OUT)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--drafts",
        action="store_true",
        help="Replay only v2 and submit suggested questions on missed positives",
    )
    args = parser.parse_args()
    prompts = cases(args.group)
    args.output.mkdir(exist_ok=False, parents=True)
    models = (
        {"contrast": MORE.load_light(args.model / MORE.light.name)}
        if args.drafts
        else scorers(args.model)
    )
    with client(True, stock_counts=True, stock_take=True) as adviser:
        for i in range(16):
            with isolated_game("archeologist") as g:
                truth = setup(g)
                if not truth:
                    continue
                report = dict(truth=truth, turn=g.frame.stats["turn"], skipped=i)
                filters = {
                    k: getattr(g, k)
                    for k in (
                        "step_filter",
                        "ground_edit_filter",
                        "ground_slot_filter",
                        "meal_filter",
                        "door_filter",
                    )
                }
                for mode, scorer in models.items():
                    enabled = mode != "rules"
                    g.adviser = adviser if enabled else None
                    g.fast_meals = enabled
                    for k, v in filters.items():
                        setattr(g, k, v if enabled else None)
                    g.stock_filter = scorer
                    result = measure(g, prompts, truth, drafts=args.drafts)
                    report[mode] = result
                    print(mode, result["stats"], flush=True)
                    (args.output / "runs.json").write_text(
                        json.dumps(report, ensure_ascii=False, indent=2) + "\n"
                    )
                g.adviser = None
                return
    raise RuntimeError("No verified setup")


if __name__ == "__main__":
    main()
