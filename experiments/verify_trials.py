"""Verify ordered predictions from independent first runs in disposable Git archives."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Trials:
    module: str
    revisions: dict
    modes: tuple
    files: tuple
    sizes: dict

    @property
    def store(self):
        return ROOT / ".local" / self.module

    @property
    def report(self):
        return ROOT / "experiments" / self.module / "first.json"

    def subset(self, directory, suite):
        """Hash every ordered row, including labels, calls and full client intents."""
        size = self.sizes[suite]
        results = {}
        for mode in self.modes:
            data = json.loads((directory / f"{mode}.json").read_bytes())[suite]
            rows = data["rows"]
            if len(rows) != size or any(
                r.get("index", i) != i for i, r in enumerate(rows)
            ):
                raise ValueError(f"Unexpected length or ordering in {suite}/{mode}")
            # Timings live only in stats. Save those from the original three runs.
            digest = hashlib.sha256(
                json.dumps(rows, sort_keys=True).encode()
            ).hexdigest()
            results[mode] = {"sha256": digest, **data["stats"]}
        return results

    def evidence(self):
        # Later evaluations contain older suites scored with revised code. Always
        # select the same-named group inside the corresponding first-run directory.
        return {
            "first": {
                suite: {
                    "revision": revision,
                    "stats": self.subset(self.store / suite, suite),
                }
                for suite, revision in self.revisions.items()
            }
        }

    def replay(self, suite, revision):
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
            for name in self.files:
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
                        f"from experiments.{self.module} import evaluate as e; "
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
            return self.subset(tree / "run", suite)

    def verify(self, expected):
        if set(expected["first"]) != set(self.revisions):
            raise ValueError("Unexpected first-run suite list")
        total = 0
        for suite, revision in self.revisions.items():
            first = expected["first"][suite]
            if first["revision"] != revision or set(first["stats"]) != set(self.modes):
                raise ValueError(f"Wrong revision or modes for {suite}")
            for mode, result in self.replay(suite, revision).items():
                saved = first["stats"][mode]
                for key in (saved.keys() | result.keys()) - {
                    "ms",
                    "model_ms",
                    "step_ms",
                    "positive_ms",
                    "key_ms",
                }:
                    if saved[key] != result[key]:
                        raise ValueError(f"Mismatch in {suite}/{mode}/{key}")
                if "key_ms" in saved or "key_ms" in result:
                    if saved["key_ms"]["n"] != 3 * result["key_ms"]["n"]:
                        raise ValueError(f"Unexpected query sample count in {suite}/{mode}")
                n = result["ms"]["n"]
                if saved["ms"]["n"] != n * 3:
                    raise ValueError(
                        f"Unexpected first-run timing count in {suite}/{mode}"
                    )
                total += n
                print(revision, suite, mode, n, result["sha256"], flush=True)
        print(f"Verified {total} ordered predictions.", flush=True)

    def main(self):
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument(
            "--record",
            action="store_true",
            help="Verify local first runs and create first.json",
        )
        args = parser.parse_args()
        if args.record and self.report.exists():
            parser.error("first.json already exists. Omit --record to verify it.")
        expected = (
            self.evidence() if args.record else json.loads(self.report.read_bytes())
        )
        self.verify(expected)
        if args.record:
            with self.report.open("x", encoding="utf-8") as output:
                output.write(json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
