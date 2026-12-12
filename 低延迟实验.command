#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
py=.local/encoder/venv/bin/python
if [[ ! -x "$py" || ! -f .local/encoder/frozen.safetensors ]]; then
    echo "请先按 experiments/encoder/README.md 准备本地模型，或使用 中文试玩.command。"
    exit 1
fi
[[ -x .local/NetHack-5.0.0/nethack ]] || ./setup.sh
exec "$py" -B server.py --model mini --fast-tty --port 18768 --profile .local/低延迟实验 --open
