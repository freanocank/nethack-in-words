"""Check both GitHub entry points without network access."""

import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parent


def links(text):
    return re.findall(r"\]\(([^)\s]+)\)", text)


class ReadmeTests(unittest.TestCase):
    def test_bilingual_entry_points(self):
        self.check_guides(
            lambda name: (ROOT / name).read_text(encoding="utf-8"),
            lambda name: (ROOT / name).resolve().is_relative_to(ROOT) and (ROOT / name).is_file(),
        )

    def check_guides(self, read, exists):
        en, zh = read("README.md"), read("README_ZH.md")
        self.assertTrue(en.startswith("# NetHack in Words\n\n"))
        badges, intro = en.split("English | [中文](README_ZH.md)\n\n", 1)
        self.assertTrue(zh.startswith(badges + "[English](README.md) | 中文\n\n"))
        self.assertIn("License-MITNC--1.0", badges)
        self.assertIn("Python-3.10", badges)
        self.assertIn("macOS", badges)
        self.assertIn("NetHack 5.0.0", intro.split("\n")[0])
        self.assertIn("NetHack 5.0.0", zh.split("| 中文\n\n", 1)[1].split("\n")[0])
        self.assertEqual(re.findall(r"```sh\n(.*?)```", en, re.S), re.findall(r"```sh\n(.*?)```", zh, re.S))
        self.assertIn("#playing-in-chinese", links(en))
        self.assertIn("#用中文玩", links(zh))
        self.assertEqual(
            set(links(en)) - {"README_ZH.md", "#playing-in-chinese"},
            set(links(zh)) - {"README.md", "#用中文玩"},
        )
        for text in (en, zh):
            headers = re.findall("^## (.+)$", text, re.M)
            self.assertEqual(len(headers), len(set(headers)))
            for url in links(text):
                path = urlsplit(url)
                if path.scheme:
                    self.assertIn(path.scheme, ("http", "https"))
                elif path.path:
                    self.assertTrue(exists(unquote(path.path)), url)
                elif path.fragment:
                    self.assertIn(unquote(path.fragment), {h.lower().replace(" ", "-") for h in headers})


def check_revision(rev):
    """Read exactly the Git tree being sent, including the case of each filename."""
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", rev):
        raise ValueError("Expected a full Git object ID")

    def git(*args):
        return subprocess.check_output(["git", *args]).decode("utf-8")

    files = set(git("ls-tree", "-rz", "--name-only", rev).split("\0"))
    missing = {"README.md", "README_ZH.md"} - files
    if missing:
        raise ValueError("Missing " + ", ".join(sorted(missing)))
    ReadmeTests().check_guides(lambda name: git("show", f"{rev}:{name}"), files.__contains__)


if __name__ == "__main__":
    if sys.argv[1:] == ["--pre-push"]:
        failed = False
        for line in sys.stdin:
            local, rev, remote, previous = line.split()
            if rev.strip("0") and remote.startswith("refs/heads/"):
                try:
                    check_revision(rev)
                except (AssertionError, ValueError, subprocess.CalledProcessError) as error:
                    failed = True
                    print(f"README check failed for {rev[:8]} ({error})", file=sys.stderr)
                else:
                    print(f"README checks passed for {rev[:8]}", file=sys.stderr)
        sys.exit(int(failed))
    else:
        unittest.main()
