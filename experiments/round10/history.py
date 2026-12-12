"""Reproduce original per-row predictions in isolated trees of the three first-pass revisions."""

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
    "bc62511278c3265ad403a47fe102fec1bd0e78ae": ("edits", "relative"),
    "a292ca6f5cb854ee262cbccd65c946c5438295c2": ("mixed",),
    "dad3afebea24dc0da832ee452b7100826cb8c38e": ("fresh",),
}
MICRO_INPUTS = {
    "train.jsonl": "1c269b319db40d6a05a94729ced1b6cb9ec7e7a39157e56a4d33b4f0bc1505c0",
    "dev.jsonl": "3860df934d30a0ab8b9e4447d584a8c499090fdfdd6549c7a414c57ad1740763",
    "micro.json": "d1a395753180b477b80ba600a81d2240d6c596ca8fb8688aa2d0395240f098d7",
}
# Each digest includes ordered input, context, label, prediction and behavior flags.
# Durations are kept separately by evaluate.py and do not enter these fingerprints.
FIRST_PASS = {
    "edits": {
        "round9": "968d41a4fd6699e1f1b35e720918ecd0d37e040fe6965b02beb7b599df4fd71d",
        "checked": "325050c8b7fd437ab736cb10d25a4b61e6c6e3ee3ef08ba1be64e350fb5e66cf",
        "micro": "1825606b9492aaa67d67a6f79f13995841457bb676c39eff7f54b503072c3099",
        "offline": "a81e20751ed2a64d76741300c566e831c6597123d9f4d453046cdbb174f15123",
    },
    "relative": {
        "round9": "8e29fd2b15a7a8f21717acdfbf0b943b10027a8d819b684e09b6011f8ac9094e",
        "checked": "7f6cb7b63da18f2296556651ec729464419cfba56e6130ffcb9afbb8deb01408",
        "micro": "7f6cb7b63da18f2296556651ec729464419cfba56e6130ffcb9afbb8deb01408",
        "offline": "7f6cb7b63da18f2296556651ec729464419cfba56e6130ffcb9afbb8deb01408",
    },
    "mixed": {
        "round9": "bd19193b529fe46bd65a7c46504c0da1133a7526c0b117bfaab543ea09dbb6ea",
        "checked": "e40b683e1b8b43849aee8ed9a534a0bac99a9ad229df66295683d7c9ba1d57d8",
        "micro": "4984f25bccb163568a85260eba5faa33c14624fcffcf0eb8edba693c346fd201",
        "offline": "c0122a7ae407c7bdff0906f9e9fc13d474acbbde1317dba42189722cdc317c48",
    },
    "fresh": {
        "round9": "33d0311b1a2c9aa7140c273e18b3c067bc9ee017a0aa529883e436419b67733a",
        "checked": "6cc987ab6d5ed65ab11f064f3c70c5bf7e2a768eafae203d1650237834d176c7",
        "micro": "a06bd813d589f3ea3cdcc370b38bd87ad85ff24428b232cc61a86019f7d6f1dc",
        "offline": "77e38b28812746b1716ed4cc6171e4550f03be929206b862fcb13992c16cd02e",
    },
}


def inputs(tree):
    local = ROOT / ".local"
    data = tree / ".local"
    micro = data / "round10" / "micro"
    micro.mkdir(parents=True)
    for name, expected in MICRO_INPUTS.items():
        source = local / "round10" / "micro" / name
        if not source.is_file() or hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Missing or changed {source}. Rebuild with python -m experiments.round10.train")
        (micro / name).symlink_to(source)
    for name in ("encoder", "pilot", "round2", "round3", "round5", "round7", "round9"):
        (data / name).symlink_to(local / name, target_is_directory=True)


def verify(revision, suites):
    with tempfile.TemporaryDirectory() as temp:
        tree = Path(temp)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(["git", "archive", "--format=zip", revision], cwd=ROOT, stdout=archive, check=True)
            with ZipFile(archive) as snapshot:
                snapshot.extractall(tree)
        inputs(tree)
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "experiments.round10.evaluate",
                "--output",
                "results",
                "--repeats",
                "1",
            ],
            cwd=tree,
            env=dict(os.environ, HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false", PYTHONPATH=""),
            stdout=subprocess.DEVNULL,
            check=True,
        )
        for name in suites:
            for mode, expected in FIRST_PASS[name].items():
                report = json.loads((tree / "results" / f"{mode}.json").read_bytes())[name]
                rows = json.dumps(report["rows"], sort_keys=True, ensure_ascii=False).encode("utf-8")
                if hashlib.sha256(rows).hexdigest() != expected:
                    raise ValueError(f"Changed predictions for {revision[:7]} {name} {mode}")
            print(f"{revision[:7]} {name} verified in all four modes", flush=True)


if __name__ == "__main__":
    for commit, names in SNAPSHOTS.items():
        verify(commit, names)
