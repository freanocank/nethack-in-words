#!/bin/zsh
set -eu
cd "${0:A:h}/.local/NetHack-5.0.0"
unset NETHACKDIR NETHACKRC
export NETHACKOPTIONS='windowtype:tty,color,time,number_pad:0'
exec ./nethack "$@"
