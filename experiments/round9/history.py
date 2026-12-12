"""Re-run the five sealed Git snapshots and check each first-pass prediction, excluding timings."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS = {
    "blind": "01238b9",
    "independent": "e7615f2",
    "transfer": "935f4a5",
    "player": "eb9edbc",
    "final": "f0d2186",
}
MODES = ("round8", "simple", "checked", "model", "offline")


def verify(name, commit, expected):
    revision = subprocess.check_output(["git", "rev-parse", commit], cwd=ROOT, text=True).strip()
    if revision != expected["revision"]:
        raise ValueError(f"Unexpected revision for {name}")
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(["git", "archive", "--format=zip", revision], cwd=ROOT, stdout=archive, check=True)
            with ZipFile(archive) as snapshot:
                snapshot.extractall(tree)
        data = tree / ".local"
        data.mkdir()
        for folder in ("encoder", "pilot", "round2", "round3", "round5", "round7", "round9"):
            (data / folder).symlink_to(ROOT / ".local" / folder, target_is_directory=True)
        subprocess.run(
            [sys.executable, "-B", "-m", "experiments.round9.evaluate", "--output", "results", "--repeats", "1"],
            cwd=tree,
            env=dict(os.environ, HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", PYTHONPATH=""),
            stdout=subprocess.DEVNULL,
            check=True,
        )
        for mode in MODES:
            report = json.loads((tree / "results" / f"{mode}.json").read_text())[name]
            rows = json.dumps(report["rows"], ensure_ascii=False, sort_keys=True).encode()
            reference = expected["modes"][mode]
            if hashlib.sha256(rows).hexdigest() != reference["rows_sha256"]:
                raise ValueError(f"Prediction mismatch for {name} {mode}")
            for key in reference.keys() - {"ms", "with_model_ms", "rows_sha256"}:
                if reference[key] != report["stats"][key]:
                    raise ValueError(f"Score mismatch for {name} {mode} {key}")
    print(f"{commit} {name} verified in all five modes", flush=True)


if __name__ == "__main__":
    first = json.loads(Path(__file__).with_name("scores.json").read_text())["first_pass"]
    for name, commit in SNAPSHOTS.items():
        verify(name, commit, first[name])
