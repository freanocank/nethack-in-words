"""One private tmux control client. Commands are fixed strings or hex bytes."""

import os
import re
import select
import subprocess
import time


class Channel:
    def __init__(self, tmux, env):
        # Read explicit captures only, never resize the player's terminal.
        self.proc = subprocess.Popen(
            [*tmux, "-C", "attach-session", "-f", "ignore-size,no-output", "-t", "=play"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        self.buffer = bytearray()
        self._reply(1)

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        try:
            self.proc.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            self.proc.wait(timeout=1)

    def _line(self, deadline):
        while True:
            end = self.buffer.find(b"\n")
            if end >= 0:
                line = bytes(self.buffer[:end])
                del self.buffer[: end + 1]
                return line
            left = deadline - time.monotonic()
            if left <= 0 or not select.select([self.proc.stdout], [], [], left)[0]:
                raise TimeoutError("tmux did not respond")
            chunk = os.read(self.proc.stdout.fileno(), 16384)
            if not chunk or len(self.buffer) > 256 * 1024:
                raise OSError("Lost tmux control connection")
            self.buffer.extend(chunk)

    def _reply(self, commands):
        deadline = time.monotonic() + 3
        rows = []
        try:
            for _ in range(commands):
                while True:
                    line = self._line(deadline)
                    if re.fullmatch(rb"%begin \d+ \d+ \d+", line):
                        tag = line[6:]
                        break
                while True:
                    line = self._line(deadline)
                    if line == b"%error" + tag:
                        raise OSError("tmux command failed")
                    if line == b"%end" + tag:
                        break
                    rows.append(line)
            return b"\n".join(rows).decode("utf-8", "replace")
        except OSError:
            self.close()
            raise

    def _request(self, command, count):
        try:
            if self.proc.stdin.write(command) != len(command):
                raise OSError("Partial tmux command")
        except OSError:
            self.close()
            raise
        return self._reply(count)

    def capture(self):
        return self._request(
            b'capture-pane -e -p -t play:0.0 ; display-message -pt play:0.0 "#{cursor_x} #{cursor_y} #{pane_dead}"\n',
            2,
        )

    def send(self, key):
        # No interpolated user strings and no retry after a lost reply. The
        # server cannot know whether a lost reply already consumed a turn.
        self._request(b"send-keys -t play:0.0 -H " + key.encode("ascii").hex(" ").encode() + b"\n", 1)
