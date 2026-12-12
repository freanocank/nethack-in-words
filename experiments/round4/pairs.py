"""Split one current review export or an idle labels.sqlite3 into private MiniLM rows.

Run from the repository root with python -m experiments.round4.pairs REVIEWS --out NEW_DIR.
Use a fresh snapshot after withdrawals. Old exports cannot reflect later deletions.
The text filter is a precaution, not anonymization. Keep all three files local.
"""

import argparse
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

import actions
from experiments.merge import eligible, read
from experiments.pilot import HERE, key
from experiments.round2.score import LOCKED
from experiments.round2.train_candidate import CANDIDATE, development
from experiments.round3.compare import SETS
from experiments.round3.gate_data import generate

BASE = CANDIDATE / "fluent/train.jsonl"
PUBLIC = HERE / "round4/public.json"


def exclusions():
    blocked = {key(r["text"]) for group in development() for r in group}
    for name in ("cases", "fallback"):
        path = HERE.parent / "eval" / (name + ".json")
        blocked.update(key(r[1]) for r in json.loads(path.read_bytes()))
    for folder, suites in [("round2", LOCKED), ("round3", SETS)]:
        for name in suites:
            path = HERE / folder / (name + ".json")
            blocked.update(key(r["text"]) for r in json.loads(path.read_bytes()))
    for dev in (False, True):
        blocked.update(key(r["text"]) for r in generate(dev))
    for row in json.loads(PUBLIC.read_bytes()):
        blocked.update(key(row[field]) for field in ("excerpt", "question", "command"))
    blocked.update(key(r["text"]) for r in json.loads(PUBLIC.with_name("fresh.json").read_bytes()))
    return blocked


def snapshot(path):
    path = path.resolve(strict=True)
    if path.suffix == ".jsonl":
        return read(path)
    if path.name != "labels.sqlite3":
        raise ValueError("请指定当前导出的 .jsonl 或 labels.sqlite3。")
    # Immutable prevents SQLite from creating sidecars. Reject pending transactions.
    for suffix in ("-wal", "-journal"):
        sidecar = path.with_name(path.name + suffix)
        if sidecar.exists() and sidecar.stat().st_size:
            raise ValueError("数据库有日志，请使用新导出的 JSONL。")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        return [json.loads(raw) for (raw,) in db.execute("SELECT sample FROM reviews")]


class Groups:
    def __init__(self):
        self.parent = {}

    def root(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def join(self, a, b):
        self.parent[self.root(a)] = self.root(b)


def safe(text):
    if not isinstance(text, str) or not actions.is_utterance(text):
        return False
    s = key(text)
    return bool(re.fullmatch(r"[\u3400-\u9fff0-9、]+", s)) and not re.search(
        r"[0-9零〇一二三四五六七八九幺]{4}|电话|手机|微信|邮箱|地址|密码|密钥|账号|身份证|我叫|住址|姓名",
        s,
    )


def split(rows, base, blocked):
    """Hold out about a fifth of independent groups. Keep base-linked groups in train."""
    known = {key(r["text"]): actions.validate(r["label"]) for r in base}
    if not known or len(known) != len(base) or known.keys() & blocked:
        raise ValueError("基础训练集为空、存在重复或与历史测试重叠。")
    stats = Counter(records=len(rows))
    ids = Counter(r.get("id") for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str))
    groups = Groups()
    samples = {}
    seen = set()
    conflicts = set()
    for row in rows:
        try:
            if row["schema"] != actions.SCHEMA or row["review"] not in ("accepted", "corrected"):
                raise ValueError()
            # Multiple versions of one event lack a reliable ordering. Exclude them all.
            if "id" in row and (not row["id"] or ids[row["id"]] != 1):
                raise ValueError()
            label = actions.validate(row["label"])
            if (actions.validate(row["prediction"]) == label) != (row["review"] == "accepted"):
                raise ValueError()
            practice = row.get("practice")
            if practice is not None and (not isinstance(practice, str) or not practice.strip()):
                raise ValueError()
            texts = [row["text"]]
            if row.get("rewrite") not in (None, ""):
                texts.append(row["rewrite"])
            if not all(safe(t) for t in texts):
                raise ValueError()
        except (ValueError, KeyError, TypeError):
            stats["invalid"] += 1
            continue
        if not all(eligible(t, label) for t in texts) or len(label.get("target", "")) > 24:
            stats["outside_pilot"] += 1
            continue
        origin = key(texts[0])
        if any(key(t) in blocked for t in texts):
            stats["historical"] += 1
            continue
        if practice:
            groups.join(origin, ("practice", practice.strip()))
        for text in texts:
            k = key(text)
            groups.join(k, origin)
            if k in known:
                stats["base_duplicates"] += 1
                if known[k] != label:
                    conflicts.add(k)
                continue
            signature = (k, tuple(sorted(label.items())))
            if signature in seen:
                stats["duplicates"] += 1
            seen.add(signature)
            previous = samples.setdefault(k, {"text": text.strip(), "label": label})
            if previous["label"] != label:
                conflicts.add(k)
            previous["text"] = min(text.strip(), previous["text"])

    # Quarantine entire disputed components, including their alternate phrasings.
    disputed = {groups.root(k) for k in conflicts}
    pinned = {groups.root(k) for k in known.keys() & groups.parent.keys()}
    components = defaultdict(list)
    for k in sorted(samples):
        root = groups.root(k)
        if root not in disputed:
            components[root].append(k)
    available = sorted(
        components.keys() - pinned, key=lambda g: hashlib.sha256(components[g][0].encode()).digest()
    )
    n = min(len(available), max(1, round(len(components) / 5))) if len(components) >= 2 else 0
    test = set(available[:n])
    additions, heldout = [], []
    for root, keys in components.items():
        dest = heldout if root in test else additions
        dest.extend(samples[k] for k in keys)
    stats.update(
        conflicts=len(conflicts),
        disputed_groups=len(disputed),
        groups=len(components),
        heldout_groups=n,
        additions=len(additions),
        heldout=len(heldout),
    )
    return additions, heldout, dict(stats)


def build(source, out):
    additions, heldout, stats = split(snapshot(source), read(BASE), exclusions())
    out.mkdir(mode=0o700)
    for name, rows in [
        ("additions.jsonl", additions),
        ("heldout.jsonl", heldout),
        ("report.json", [stats]),
    ]:
        fd = os.open(out / name, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            for row in rows:
                file.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="父目录已存在的新目录")
    args = parser.parse_args()
    try:
        stats = build(args.reviews, args.out)
    except FileExistsError:
        parser.error("输出已存在，请指定新目录。")
    except json.JSONDecodeError as error:
        parser.error(f"JSON 解析失败，行 {error.lineno}，列 {error.colno}。")
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError):
        parser.error("请检查当前 JSONL 或已关闭的 labels.sqlite3、基础训练集、历史测试集和输出路径。")
    print(json.dumps(stats, sort_keys=True))
    if not stats["heldout"]:
        print("可独立留出的样本组不足，无法评估泛化效果。")


if __name__ == "__main__":
    main()
