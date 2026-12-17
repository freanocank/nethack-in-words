#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export TOKENIZERS_PARALLELISM=false HF_HUB_OFFLINE=1
[[ -x .local/NetHack-5.0.0/nethack ]] || ./setup.sh
args=(server.py --role archeologist --profile .local/最新试玩 --port 18781 --fast-tty --review-context --spoken-commands --gear-dialogue --letter-edits --pickup-settings --paired-edits --transfer-previews --stock-goals --direct-goals --pack-goals --dialogue --route-steps --ground-pickups --ground-followups --reuse-floor --ground-roles --meal-review --meal-list --door-review --watch-turns --walk-edits --spoken-walk --stair-walk --spoken-targets --resume-walk --pet-wait --avoid-retrace --door-walk --gold-walk --gold-choice --collect-gold --arrival-gold --pack-counts --stock-counts --stock-take --recount --open)
py=.local/encoder/venv/bin/python
if [[ -x "$py" && -f .local/round2/candidate/fluent/frozen.safetensors ]]; then
    if [[ -f .local/round5/wide.safetensors ]]; then
        if [[ -f .local/round7/reply.safetensors ]]; then
            if [[ -f .local/round14/model/path.safetensors ]]; then
                [[ ! -f .local/round15/model/light.json ]] || args+=(--light-steps)
                [[ ! -f .local/round17/model/light.json ]] || args+=(--light-ground-edits)
                [[ ! -f .local/round19/model/light.json ]] || args+=(--light-ground-roles)
                [[ ! -f .local/round21/model/light.json ]] || args+=(--light-meals)
                [[ ! -f .local/round24/model/light.json ]] || args+=(--light-doors)
                [[ ! -f .local/round45/model/contrast.json ]] || args+=(--light-stock)
                if [[ -f .local/round48/contrast/char_cues.json && -f .local/round48/contrast/coverage.json ]]; then
                    args+=(--light-approach)
                fi
                [[ ! -f .local/round62/model/light.json ]] || args+=(--light-pack-goals)
                if [[ -f .local/round60/contrast/tuned.safetensors && -f .local/round60/contrast/training.json ]]; then
                    args+=(--tuned-goals)
                fi
                if [[ -f .local/round59/contrast/tuned.safetensors && -f .local/round59/contrast/training.json ]]; then
                    args+=(--tuned-previews)
                fi
                if [[ -f .local/round58/extra/tuned.safetensors && -f .local/round58/extra/training.json ]]; then
                    args+=(--tuned-pairs)
                fi
                if [[ -f .local/round57/extra/tuned.safetensors && -f .local/round57/extra/training.json ]]; then
                    args+=(--tuned-settings)
                fi
                exec "$py" -B "${args[@]}" --model mini14
            fi
            exec "$py" -B "${args[@]}" --model mini7
        fi
        exec "$py" -B "${args[@]}" --model mini6
    fi
    exec "$py" -B "${args[@]}" --model mini2
fi
if [[ -f .local/round24/model/light.json ]]; then
    exec python3 -B "${args[@]}" --model light --light-doors
fi
exec python3 -B "${args[@]}" --no-ai
