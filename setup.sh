#!/bin/bash
# Build the upstream terminal release in the project, without installing globally.
set -euo pipefail
umask 077
cd "$(dirname "$0")"
mkdir -p .local/downloads .local/build
cd .local
if [[ -e NetHack-5.0.0 ]]; then
    echo '已存在 NetHack-5.0.0，保留游戏和存档。'
    exit 0
fi
export PATH="/opt/homebrew/opt/bison/bin:/opt/homebrew/opt/flex/bin:$PATH"
export GIT_CEILING_DIRECTORIES="$PWD"
fetch() {
    local file="${1##*/}"
    if [[ ! -f "$file" ]]; then
        curl -fLsS --max-time 180 --retry 2 "$1" -o "$file.part"
        echo "$2  $file.part" | shasum -a 256 -c -
        mv "$file.part" "$file"
    else
        echo "$2  $file" | shasum -a 256 -c -
    fi
}
(
    cd downloads
    fetch https://www.nethack.org/download/5.0.0/nethack-500-src.tgz 2959b7886aac76185b90aea0c9f80d14343f604de0ae96b3dd2a760f7ab3bde9
    fetch https://www.lua.org/ftp/lua-5.4.8.tar.gz 4f18ddae154e793e46eeab727c59ef1c0c0c2b744e7b94219710d76f530629ae
)
tar xzf downloads/nethack-500-src.tgz -C build
(
    cd build/NetHack-5.0.0
    (cd sys/unix && sh setup.sh hints/macOS.500)
    mkdir -p lib
    tar xzf ../../downloads/lua-5.4.8.tar.gz -C lib
    make HACKDIR=. WANT_WIN_TTY=1 CURSES_UNICODE=0 nethack recover bogusmon data engrave epitaph oracles options quest.lua rumors spec_levs dlb > ../build.log 2>&1 || { tail -20 ../build.log; exit 1; }
    stage=$(mktemp -d ../stage.XXXXXX)
    mkdir "$stage/save"
    cp src/nethack util/recover dat/nhdat dat/license dat/symbols "$stage/"
    bash sys/unix/hints/macosx.sh editsysconf sys/unix/sysconf "$stage/sysconf"
    (cd "$stage" && touch perm record logfile xlogfile livelog)
    test ! -e ../../NetHack-5.0.0
    mv "$stage" ../../NetHack-5.0.0
)
echo 'NetHack 5.0.0 已就绪。'
