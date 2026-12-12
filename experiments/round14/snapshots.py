"""Verify each route suite against the code and cases from its first evaluation."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / ".local/round14"
REPORT = Path(__file__).with_name("first.json")
FIRST = {
    "field": "1d0f48a",
    "blind": "485a57b",
    "unsupported": "4fb9c2a",
    "transfer": "7c6f1af",
    "open": "dc38d08",
    "final": "33133d0",
}
OUTPUTS = ("round13", "strict", "wide", "model", "recover", "offline", "classifier")
INPUTS = (
    "round2/candidate/fluent/frozen.safetensors",
    "round5/wide.safetensors",
    "round7/reply.safetensors",
    "round14/model/path.safetensors",
    "round14/model/train.jsonl",
    "round14/model/dev.jsonl",
)


def subset(directory, suite):
    """Hash every ordered row, including labels, calls and full client intents."""
    size = 100 if suite in ("unsupported", "open") else 150
    results = {}
    for mode in OUTPUTS:
        data = json.loads((directory / f"{mode}.json").read_bytes())[suite]
        rows = data["rows"]
        if len(rows) != size or any(r["index"] != i for i, r in enumerate(rows)):
            raise ValueError(f"Unexpected length or ordering in {suite}/{mode}")
        # Timings live only in stats. Save those from the original three runs.
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        results[mode] = {"sha256": digest, **data["stats"]}
    return results


def evidence():
    # Later evaluations contain older suites scored with revised code. Always
    # select the same-named group inside the corresponding first-run directory.
    return {
        "first": {
            suite: {"revision": revision, "stats": subset(STORE / suite, suite)}
            for suite, revision in FIRST.items()
        }
    }


def replay(suite, revision):
    with tempfile.TemporaryDirectory(prefix="nh-route-") as directory:
        tree = Path(directory)
        with tempfile.TemporaryFile(dir=tree) as archive:
            subprocess.run(
                ["git", "archive", "--format=zip", revision],
                cwd=ROOT,
                stdout=archive,
                check=True,
            )
            archive.seek(0)
            with ZipFile(archive) as zipped:
                zipped.extractall(tree)
        for name in INPUTS:
            dest = tree / ".local" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / ".local" / name, dest)
        # Run the archived checksum and overlap checks on every suite available
        # at this revision, then score only the suite first introduced here.
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "from experiments.round14 import evaluate as e; "
                    "all_suites = e.suites; "
                    f"e.suites = lambda: {{{suite!r}: all_suites()[{suite!r}]}}; "
                    "e.main()"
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
                "TMPDIR": str(tree),
                "HF_HUB_OFFLINE": "1",
                "HF_HUB_DISABLE_PROGRESS_BARS": "1",
            },
            stdout=subprocess.DEVNULL,
            check=True,
        )
        return subset(tree / "run", suite)


def verify(expected):
    if set(expected["first"]) != set(FIRST):
        raise ValueError("Unexpected first-run suite list")
    total = 0
    for suite, revision in FIRST.items():
        first = expected["first"][suite]
        if first["revision"] != revision or set(first["stats"]) != set(OUTPUTS):
            raise ValueError(f"Wrong revision or modes for {suite}")
        for mode, result in replay(suite, revision).items():
            saved = first["stats"][mode]
            for key in (saved.keys() | result.keys()) - {"ms", "model_ms"}:
                if saved[key] != result[key]:
                    raise ValueError(f"Mismatch in {suite}/{mode}/{key}")
            n = result["ms"]["n"]
            if saved["ms"]["n"] != n * 3:
                raise ValueError(f"Unexpected first-run timing count in {suite}/{mode}")
            total += n
            print(revision, suite, mode, n, result["sha256"], flush=True)
    print(f"Verified {total} ordered predictions.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--record",
        action="store_true",
        help="Verify local first runs and create first.json",
    )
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
