#!/bin/sh
# Makes "mob-ops" work from any folder, by adding a link to it in a folder on your PATH.
# Usage: ./install.sh            add the link
#        ./install.sh --remove   take it away again
set -eu
here=$(cd "$(dirname "$0")" && pwd -P)
folder=${MOB_BIN:-/opt/homebrew/bin}
link=$folder/mob-ops

if [ -L "$link" ] && [ "$(readlink "$link")" = "$here/mob-ops" ]; then
    ours=yes
elif [ -e "$link" ] || [ -L "$link" ]; then
    echo "Something else is already at $link, so I left it alone." >&2
    exit 1
else
    ours=no
fi

if [ "${1:-}" = "--remove" ]; then
    if [ "$ours" = yes ]; then rm "$link"; fi
    echo "Removed. ./mob-ops still works from its own folder."
    exit 0
fi
case ":$PATH:" in
    *":$folder:"*) ;;
    *) echo "$folder is not on your PATH, so I stopped." >&2; exit 1 ;;
esac
if [ "$ours" = no ]; then ln -s "$here/mob-ops" "$link"; fi
echo "Done. You can now type mob-ops from any folder."
