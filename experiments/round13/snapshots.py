"""Replay the three first location evaluations in disposable Git archives."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / ".local/round13"
REPORT = Path(__file__).with_name("first.json")
FIRST = {
    "field": "91d1acf",
    "blind": "ade2d6e",
    "transfer": "eb6dfcd",
}
OUTPUTS = ("round12", "strict", "wide", "model", "recover", "offline", "classifier")
SIZE = 150


def subset(path, suite):
    """Retain original timing summaries, but hash only the ordered decisions."""
    output = {}
    for name in OUTPUTS:
        data = json.loads((path / (name + ".json")).read_bytes())[suite]
        rows = data["rows"]
        if len(rows) != SIZE or any(row["index"] != i for i, row in enumerate(rows)):
            raise ValueError(f"Unexpected length or ordering in {suite}/{name}")
        # The classifier has a label only. All six clients also record the
        # complete interpreted action, its source and any model calls.
        decisions = [
            {k: v for k, v in row.items() if k not in ("ms", "model_ms", "confidence", "score")}
            for row in rows
        ]
        digest = hashlib.sha256(json.dumps(decisions, sort_keys=True).encode()).hexdigest()
        output[name] = {"sha256": digest, **data["stats"]}
    return output


def evidence():
    return {
        "first": {
            suite: {
                "revision": revision,
                "stats": subset(STORE / ("first" if suite == "field" else suite), suite),
            }
            for suite, revision in FIRST.items()
        }
    }


def replay(suite, revision):
    with tempfile.TemporaryDirectory() as directory:
        tree = Path(directory)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(["git", "archive", "--format=zip", revision], cwd=ROOT, stdout=archive, check=True)
            archive.seek(0)
            with ZipFile(archive) as zipped:
                zipped.extractall(tree)
        for name in ("encoder", "round2", "round5", "round7", "round13/model"):
            dest = tree / ".local" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(ROOT / ".local" / name, target_is_directory=True)
        # Parser, expected suite checksum and test cases come from the same commit.
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "from experiments.round13 import evaluate as e; "
                    f"e.HASHES = {{{suite!r}: e.HASHES[{suite!r}]}}; e.main()"
                ),
                "--output",
                "run",
                "--repeats",
                "1",
            ],
            cwd=tree,
            env={
                **os.environ,
                "PYTHONPATH": str(tree),
                "HF_HUB_OFFLINE": "1",
                "HF_HUB_DISABLE_PROGRESS_BARS": "1",
            },
            stdout=subprocess.DEVNULL,
            check=True,
        )
        return subset(tree / "run", suite)


def verify(expected):
    for suite, revision in FIRST.items():
        first = expected["first"][suite]
        if first["revision"] != revision:
            raise ValueError(f"Wrong first revision for {suite}")
        results = replay(suite, revision)
        for mode, result in results.items():
            saved = first["stats"][mode]
            for key in (saved.keys() | result.keys()) - {"ms", "model_ms"}:
                if saved[key] != result[key]:
                    raise ValueError(f"Mismatch in {suite}/{mode}/{key}")
            print(revision, suite, mode, SIZE, result["sha256"], flush=True)
    print(f"Verified {len(FIRST) * len(OUTPUTS) * SIZE} ordered predictions.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="Verify local first runs and create first.json")
    args = parser.parse_args()
    if args.record and REPORT.exists():
        parser.error("first.json already exists. Omit --record to verify it.")
    expected = evidence() if args.record else json.loads(REPORT.read_bytes())
    verify(expected)
    if args.record:
        with REPORT.open("x", encoding="utf-8") as output:
            output.write(json.dumps(expected, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
