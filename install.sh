#!/bin/sh
# Makes "mob-ops" work from any folder, by adding a link to it in a folder on your PATH.
# In zsh, it also turns on the Tab key, by adding a marked block to ~/.zshrc.
# Usage: ./install.sh            add both
#        ./install.sh --remove   take them away again
set -eu
here=$(cd "$(dirname "$0")" && pwd -P)
folder=${MOB_BIN:-/opt/homebrew/bin}
link=$folder/mob-ops
settings=${ZDOTDIR:-$HOME}/.zshrc
start='# >>> mob-ops >>>'
end='# <<< mob-ops <<<'

# Take our block out of the settings file, and leave every other line as it was.
remove_block() {
    [ -f "$settings" ] || return 0
    [ "$(grep -cxF "$start" "$settings")" != 0 ] || return 0
    if [ "$(grep -xF -e "$start" -e "$end" "$settings")" != "$start
$end" ]; then
        echo "The mob-ops block in $settings was edited, so I left it alone." >&2
        return 1
    fi
    rest=$(mktemp)
    sed "/^$start\$/,/^$end\$/d" "$settings" > "$rest"
    # Write into the file instead of replacing it, in case it is a link.
    if [ -s "$rest" ] || [ -L "$settings" ]; then cat "$rest" > "$settings"; else rm "$settings"; fi
    rm "$rest"
}

add_block() {
    if [ -s "$settings" ] && [ -n "$(tail -c 1 "$settings")" ]; then echo >> "$settings"; fi
    quoted=$(printf %s "$here/completions/mob-ops.zsh" | sed "s/'/'\\\\''/g")
    cat >> "$settings" <<BLOCK
$start
# Tab key for mob-ops. Undo with: ./install.sh --remove
if [[ -r '$quoted' ]]; then
  (( \$+functions[compdef] )) || { autoload -Uz compinit && compinit -i }
  source '$quoted'
fi
$end
BLOCK
}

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
    remove_block
    echo "Removed. ./mob-ops still works from its own folder."
    exit 0
fi
case ":$PATH:" in
    *":$folder:"*) ;;
    *) echo "$folder is not on your PATH, so I stopped." >&2; exit 1 ;;
esac
if [ "$ours" = no ]; then ln -s "$here/mob-ops" "$link"; fi
echo "Done. You can now type mob-ops from any folder."
case "${SHELL:-}" in
    */zsh) remove_block; add_block; echo "The Tab key works in new terminal windows." ;;
esac
