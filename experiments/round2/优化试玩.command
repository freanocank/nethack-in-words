#!/bin/zsh
set -eu
cd "${0:A:h:h:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
[[ -x .local/NetHack-5.0.0/nethack ]] || ./setup.sh
args=(server.py --role archeologist --profile .local/第二轮试玩 --port 18770 --fast-tty --open)
py=.local/encoder/venv/bin/python
if [[ -x "$py" && -f .local/round2/candidate/fluent/frozen.safetensors ]]; then
    exec "$py" -B "${args[@]}" --model mini2
elif [[ -x "$py" && -f .local/encoder/frozen.safetensors ]]; then
    exec "$py" -B "${args[@]}" --model mini
fi
exec python3 -B "${args[@]}" --no-ai
