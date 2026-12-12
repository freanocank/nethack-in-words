#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
if [[ ! -x .local/NetHack-5.0.0/nethack ]]; then
    ./setup.sh
fi
py="$HOME/venvs/mlx-vlm/bin/python"
[[ -x "$py" ]] || py=$(command -v python3)
exec "$py" -B server.py --open
