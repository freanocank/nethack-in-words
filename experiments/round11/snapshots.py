"""Re-score the exact four first attempts without changing the running game or checkout."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from experiments.round11.evaluate import MODES

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / ".local/round11"
FIRST = {
    "blind": "9130eb5",
    "second": "7189639",
    "third": "ce7e1c7",
    "challenge": "3cf47ca",
}


def subset(path, suite):
    output = {}
    for name in (*MODES, "classifier"):
        data = json.loads((path / (name + ".json")).read_bytes())[suite]
        rows = data["rows"]
        if name == "classifier":
            rows = [{k: v for k, v in row.items() if k != "score"} for row in rows]
        digest = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
        output[name] = {"sha256": digest, **data["stats"]}
    return output


def evidence():
    def result(name):
        return json.loads((STORE / (name + ".json")).read_bytes())

    return {
        "training": result("model/run"),
        "first": {
            name: {
                "revision": rev,
                "stats": subset(STORE / ("first" if name == "blind" else name), name),
            }
            for name, rev in FIRST.items()
        },
        "regression": {name: subset(STORE / "regression", name) for name in FIRST},
        "revision": "621b9b5",
        "history": result("history")["counts"],
        "native": [result("driver"), result("driver2")],
        "play": [result("final-live"), result("final-norouter")],
    }


def verify():
    expected = json.loads(Path(__file__).with_name("scores.json").read_bytes())
    for suite, rev in FIRST.items():
        with tempfile.TemporaryDirectory() as td:
            tree = Path(td)
            archive = subprocess.check_output(
                ["git", "archive", "--format=zip", rev], cwd=ROOT
            )
            with ZipFile(BytesIO(archive)) as zipped:
                zipped.extractall(tree)
            for name in ("encoder", "round2", "round5", "round7", "round11/model"):
                dest = tree / ".local" / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.symlink_to(ROOT / ".local" / name, target_is_directory=True)
            # Run only the newly introduced split. The test file and parser are from the same revision.
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-c",
                    "from experiments.round11 import evaluate as e; "
                    f"e.HASHES = {{{suite!r}: e.HASHES[{suite!r}]}}; e.main()",
                    "--output",
                    "run",
                    "--repeats",
                    "1",
                ],
                cwd=tree,
                env={**os.environ, "PYTHONPATH": str(tree), "HF_HUB_OFFLINE": "1"},
                stdout=subprocess.DEVNULL,
                check=True,
            )
            for mode, result in subset(tree / "run", suite).items():
                if (
                    expected["first"][suite]["stats"][mode]["sha256"]
                    != result["sha256"]
                ):
                    raise ValueError(f"Inconsistent predictions in {suite}/{mode}")
            print(f"{rev} {suite}: all six outputs matched", flush=True)


if __name__ == "__main__":
    verify()
