"""Run the same stock-game benchmark against both archived clients."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from experiments.round42.opening import HERE, SOURCES

ROOT = HERE.parents[1]
REVISIONS = {"previous": "d75012a", "current": "885c895"}


def replay(mode, group, output):
    with tempfile.TemporaryDirectory(prefix="nh-open-") as tmp:
        tree = Path(tmp)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(
                ["git", "archive", "--format=zip", REVISIONS[mode]],
                cwd=ROOT,
                stdout=archive,
                check=True,
            )
            archive.seek(0)
            with ZipFile(archive) as files:
                files.extractall(tree)
        # Both clients use the same test protocol. The old constructor lacks
        # the new feature flag. No product code in either archive is changed.
        target = tree / "experiments/round42"
        shutil.copyfile(HERE / f"{group}.tsv", target / f"{group}.tsv")
        script = (HERE / "opening.py").read_text()
        if mode == "previous":
            script = script.replace("    pack_counts=True,\n", "")
        (target / "opening.py").write_text(script)
        local = tree / ".local"
        local.mkdir()
        for name in ["NetHack-5.0.0"] + [
            f"round{i}" for i in (2, 5, 7, 14, 15, 17, 19, 21, 24, 40)
        ]:
            (local / name).symlink_to(ROOT / ".local" / name, target_is_directory=True)
        env = dict(os.environ, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        env.pop("PYTHONPATH", None)
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "experiments.round42.opening",
                "--group",
                group,
                "--output",
                str(output.resolve()),
            ],
            cwd=tree,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--group", choices=SOURCES, default="fresh")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for mode, revision in REVISIONS.items():
        print(mode, revision, flush=True)
        replay(mode, args.group, args.output / mode)
