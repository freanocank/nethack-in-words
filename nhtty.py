"""Private tty for the stock NetHack binary. Only the text a player sees is parsed."""

import hashlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from tty_channel import Channel

ROOT = Path(__file__).resolve().parent
DIST = ROOT / ".local/NetHack-5.0.0"
FARLOOK_PICK = "Pick a monster, object or location."
ROLES = {"valkyrie": "-val-dwa-fem-law", "archeologist": "-arc-hum-fem-law"}
OPT = (
    "windowtype:tty,!tutorial,!legacy,!news,!autopickup,!autoopen,"
    "!autounlock,time,number_pad:0,color,hilite_pet,!showexp"
)
STATUS = re.compile(
    r"(?P<depth>.+?)\s+\$:(?P<gold>\d+)\s+HP:(?P<hp>-?\d+)\((?P<maxhp>\d+)\)\s+"
    r"Pw:(?P<pw>\d+)\((?P<maxpw>\d+)\)\s+AC:(?P<ac>-?\d+)\s+"
    r"(?:Xp|Exp|HD):(?P<xl>\d+)(?:/\d+)?\s+T:(?P<turn>\d+)(?P<effects>.*)"
)
ANSI = re.compile(r"\x1b\[([0-9;]*)m")
MENU = re.compile(r"\((?:end|\d+ of \d+)\)\s*$", re.M)
YN = re.compile(r"\[[yY][nN][a-zA-Z#?]*\](?:\s+\(.\))?\s*$")
DIRECTIONS = {"w": "h", "s": "j", "n": "k", "e": "l", "nw": "y", "ne": "u", "sw": "b", "se": "n"}
OFFSET = {
    "w": (-1, 0),
    "s": (0, 1),
    "n": (0, -1),
    "e": (1, 0),
    "nw": (-1, -1),
    "ne": (1, -1),
    "sw": (-1, 1),
    "se": (1, 1),
}
DIR_CN = dict(zip(DIRECTIONS, ("左", "下", "上", "右", "左上", "右上", "左下", "右下")))


def parse_tty(colored):
    # Capture reverse-video pets separately. Never infer identity from hidden game data.
    marked = []
    rows = []
    invert = False
    for y, line in enumerate(colored.splitlines()):
        plain, last = "", 0
        for m in ANSI.finditer(line):
            frag = line[last : m.start()]
            if invert:
                marked.extend([len(plain) + i, y] for i, c in enumerate(frag) if c != " ")
            plain += frag
            for code in m[1].split(";"):
                if code in ("0", "", "27"):
                    invert = False
                if code == "7":
                    invert = True
            last = m.end()
        if invert:
            marked.extend([len(plain) + i, y] for i, c in enumerate(line[last:]) if c != " ")
        rows.append(plain + line[last:])
    return "\n".join(rows).rstrip(), marked


@dataclass
class Frame:
    view: str
    x: int
    y: int
    dead: bool = False
    pets: list | None = None

    def __post_init__(self):
        self.rows = self.view.splitlines()
        self.message = self.at(0).strip()
        self.prompt = self.at(self.y).strip()
        self.stats = {}
        for i, line in enumerate(self.rows):
            match = STATUS.match(line)
            if match:
                self.stats = {
                    k: int(v) if k not in ("depth", "effects") else v.strip()
                    for k, v in match.groupdict().items()
                }
                self.stats["hero"] = self.at(i - 1).split(" St:")[0].strip()
                self.stats["attributes"] = self.at(i - 1).strip()
        self.mode = self.classify()

    def at(self, y):
        return self.rows[y] if 0 <= y < len(self.rows) else ""

    def cell(self, x, y):
        return self.at(y)[x : x + 1] if x >= 0 else ""

    def classify(self):
        if self.dead:
            return "ended"
        if "--More--" in self.prompt or "--More--" in self.message:
            return "more"
        if MENU.search(self.prompt):
            return "menu"
        if YN.search(self.prompt) or "Really save?" in self.prompt:
            return "yesno"
        if re.search(r"(in what|what|which) direction", self.prompt, re.I):
            return "direction"
        if re.search(r"(?:[Ww]hat|[Ww]hich).*\?.*\[", self.prompt):
            return "item"
        # Far look starts on the hero square. An @ under the cursor alone
        # does not mean the game is ready to accept a movement command.
        if self.message in (
            "Pick a monster, object or location.",
            "Move cursor to a monster, object or location:",
        ):
            return "prompt"
        if re.search(
            r"(?:pick|choose|select) (?:a |an |the )?(?:location|target|position|object)|move the cursor|where do you want to",
            self.message,
            re.I,
        ):
            return "prompt"
        if self.stats and 1 <= self.y <= 21 and self.cell(self.x, self.y) == "@":
            return "play"
        return "prompt"

    def snapshot(self):
        return dict(
            screen=self.view,
            mode=self.mode,
            cursor=[self.x, self.y],
            stats=self.stats,
            pets=self.pets or [],
            message=self.message,
            prompt=self.prompt,
        )

    @property
    def fingerprint(self):
        return (self.view, self.x, self.y, self.dead)


class Tty:
    """The socket, save files and log paths are local to one profile."""

    def __init__(self, home, player=None, persistent=False, role="valkyrie"):
        self.role = ROLES[role]
        self.persistent = persistent
        self.channel = None
        self.home = Path(home).resolve()
        self.game = self.home / "game"
        if player is None:
            config = self.home / "player.txt"
            player = config.read_text(encoding="utf-8").strip() if config.is_file() else "Hero"
        if not re.fullmatch(r"[A-Za-z]{1,12}", player):
            raise ValueError("角色名应为 1 至 12 个英文字母。请检查角色配置文件 player.txt。")
        self.player = player
        self.tmux = [
            shutil.which("tmux") or "tmux",
            "-L",
            "nhcn-" + hashlib.sha256(str(self.home).encode()).hexdigest()[:16],
            "-f",
            "/dev/null",
        ]
        self.env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("TMUX", "TMUX_PANE", "NETHACKDIR", "NETHACKRC", "NETHACKOPTIONS", "HACKDIR")
        }
        self.env.update(LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", NETHACKOPTIONS=OPT)
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)

    def run(self, *args, check=True):
        return subprocess.run(
            [*self.tmux, *args],
            text=True,
            errors="replace",
            env=self.env,
            capture_output=True,
            timeout=5,
            check=check,
        )

    def connected(self):
        return self.run("has-session", "-t", "=play", check=False).returncode == 0

    def has_save(self):
        return any((self.game / "save").glob(str(os.getuid()) + self.player + "*"))

    def start(self):
        if self.connected():
            active = self.read()
            if not active.dead:
                return active
            self.close()
            self.run("kill-session", "-t", "=play")
        self.game.mkdir(mode=0o700, exist_ok=True)
        (self.game / "save").mkdir(mode=0o700, exist_ok=True)
        for name in ("nethack", "nhdat", "license", "symbols", "sysconf", "recover"):
            if not (self.game / name).exists():
                shutil.copy2(DIST / name, self.game / name)
        for name in ("perm", "record", "logfile", "xlogfile", "livelog"):
            (self.game / name).touch(exist_ok=True)
        self.run(
            "new-session",
            "-d",
            "-s",
            "play",
            "-x",
            "116",
            "-y",
            "32",
            "-c",
            str(self.game),
            "./nethack",
            "-u",
            self.player + self.role,
            "-@",
            ";",
            "set-option",
            "-w",
            "-t",
            "play",
            "remain-on-exit",
            "on",
        )
        return self.settle(None, 5)

    def close(self):
        if self.channel:
            self.channel.close()
            self.channel = None

    def control(self):
        if self.channel is None or self.channel.proc.stdout.closed:
            self.channel = Channel(self.tmux, self.env)
        return self.channel

    def read(self):
        if self.persistent:
            result = self.control().capture()
        else:
            result = self.run(
                "capture-pane",
                "-e",
                "-p",
                "-t",
                "play:0.0",
                ";",
                "display-message",
                "-pt",
                "play:0.0",
                "#{cursor_x} #{cursor_y} #{pane_dead}",
            ).stdout
        data, _, xy = result.rstrip("\n").rpartition("\n")
        x, y, dead = map(int, xy.split())
        plain, pets = parse_tty(data)
        return Frame(plain, x, y, bool(dead), pets)

    def settle(self, previous, timeout=0.34, *, cursor=False):
        end = time.monotonic() + timeout
        last = None
        # The persistent client can capture a menu without spawning tmux.
        # Startup and saves still get their original settling window.
        fast = self.persistent and previous is not None and timeout <= 0.34
        if cursor and not fast:
            raise ValueError("Expected a persistent cursor capture")
        delay = 0.0005 if cursor else 0.0015 if fast else 0.006
        confirm = 0.001 if cursor else 0.003 if fast else 0.008
        while True:
            # Require two identical changed frames. Poll more slowly on blocked
            # movement, where the terminal may never emit a changed frame.
            time.sleep(delay if self.persistent else 0.023)
            now = self.read()
            if now.dead or time.monotonic() >= end:
                if cursor:
                    # A partial frame cannot authorize a second direction key.
                    raise TimeoutError("Far-look cursor did not settle")
                return now
            if previous is None:
                # Under load, a splash or a half drawn map can sit unchanged
                # for several polls. Wait for the hero or a real game prompt.
                changed = now.mode in {"play", "more", "yesno", "menu", "direction", "item"}
            else:
                changed = now.fingerprint != previous.fingerprint
            identity = (now.fingerprint, now.pets) if cursor else now.fingerprint
            if cursor and getattr(now, "message", None) == FARLOOK_PICK:
                # tmux may already show the new cursor with the original
                # selection prompt. Wait for the description, never resend.
                last = None
                delay = confirm
                continue
            if changed and last == identity:
                return now
            delay = confirm if changed else min(delay * 2, 0.030)
            last = identity

    def move_cursor(self, frame, key):
        """One verified far-look step. Never retry or batch adjacent steps."""
        if not self.persistent or frame.dead or key not in DIRECTIONS.values():
            raise ValueError("Invalid cursor step")
        self.control().send(key)
        return self.settle(frame, cursor=True)

    def send(self, frame, key):
        if frame.dead or not key or len(key) > 32 or not key.isascii():
            raise ValueError("不能向当前游戏发送该输入。")
        if self.persistent:
            self.control().send(key)
        else:
            self.run("send-keys", "-t", "play:0.0", "-H", *[format(n, "02x") for n in key.encode("ascii")])
        return self.settle(frame, 1.2 if "Really save?" in frame.prompt else 0.34)
