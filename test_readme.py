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


def paired_links(text):
    """Compare local fragments by the translated section they target."""
    headings = re.findall(r"^## (.+)$", text, re.M)
    anchors = [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings]
    destinations = set()
    for url in links(text):
        if not url.startswith("#"):
            destinations.add(url)
            continue
        fragment = unquote(url[1:])
        if anchors.count(fragment) != 1:
            raise ValueError(f"Missing or ambiguous section link {url}")
        destinations.add(("section", anchors.index(fragment)))
    return destinations


class ReadmeTests(unittest.TestCase):
    def test_translated_fragments(self):
        en = "## Quick start\n## Playing in Chinese\n[Go](#playing-in-chinese)"
        zh = "## 快速开始\n## 用中文玩\n[前往](#用中文玩)"
        self.assertEqual(paired_links(en), paired_links(zh))
        self.assertNotEqual(paired_links(en), paired_links(zh.replace("#用中文玩", "#快速开始")))
        with self.assertRaises(ValueError):
            paired_links(zh.replace("#用中文玩", "#不存在"))
        with self.assertRaises(ValueError):
            paired_links(en + "\n## Playing in Chinese!")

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
        self.assertEqual(paired_links(en) - {"README_ZH.md"}, paired_links(zh) - {"README.md"})
        for text in (en, zh):
            headers = re.findall("^## (.+)$", text, re.M)
            self.assertEqual(len(headers), len(set(headers)))
            for url in links(text):
                path = urlsplit(url)
                if path.scheme:
                    self.assertIn(path.scheme, ("http", "https"))
                elif path.path:
                    self.assertTrue(exists(unquote(path.path)), url)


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
