#!/bin/zsh
set -eu
export PATH="/opt/homebrew/bin:/usr/bin:/bin:$PATH"
base=${0:A:h}
cd "$base/.local/NetHack-5.0.0"
unset NETHACKDIR NETHACKRC TMUX TMUX_PANE
export NETHACKOPTIONS='windowtype:tty,!tutorial,!legacy,!news,!autopickup,!autoopen,!autounlock,time,number_pad:0,color'
socket="nh5-zh-$(printf %s "$base" | cksum | cut -d' ' -f1)"
server=(tmux -L "$socket" -f /dev/null)
if (( COLUMNS < 85 || LINES < 31 )); then
    printf '\033[8;34;100t'
    sleep 0.25
fi
if ! "$server[@]" has-session -t demo 2>/dev/null; then
    game=$("$server[@]" new-session -s demo -d -P -F '#{pane_id}' -x 100 -y 34 ./nethack -u Trial-val-dwa-fem-law -@)
    "$server[@]" set-option -g status off
    "$server[@]" set-option -g pane-border-style fg=colour239
    "$server[@]" set-option -g pane-active-border-style fg=colour37
    "$server[@]" bind-key -n Tab select-pane -t :.+
    py="$HOME/venvs/mlx-vlm/bin/python"
    [[ -x "$py" ]] || py=$(command -v python3)
    "$server[@]" split-window -t "$game" -v -l 5 "$py" -B "$base/chinese.py" "$game"
fi
exec "$server[@]" attach-session -t demo
