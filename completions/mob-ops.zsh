# Tab completion for mob-ops in zsh. install.sh loads this from ~/.zshrc.
# It offers session names. What each command does is in: mob-ops --help
typeset -g _mob_ops_program=${${(%):-%x}:A:h:h}/mob-ops

_mob_ops() {
  local word=${words[CURRENT]} action before=''
  if [[ $word == (--resume|--close) ]]; then
    action=${word#--} before="$word "  # No space typed yet, so add it along with the name.
  elif (( CURRENT == 3 )) && [[ ${words[2]} == (--resume|--close) ]]; then
    action=${words[2]#--}
  elif (( CURRENT == 2 )) && [[ $word == -* ]]; then
    compadd -- --resume --close --ask --coach --clean-up --help
    return
  else
    return 1
  fi
  local -a lines names shown expl
  lines=(${(f)"$($_mob_ops_program --names $action 2>/dev/null)"})
  if (( ! $#lines )); then
    compadd -x "No sessions to $action."
    return 1
  fi
  names=(${lines%%:*})
  shown=("${(@)lines/:/   }")
  if [[ -n $before ]]; then
    _wanted -V sessions expl session compadd -Q -U -l -d shown -- "${(@)names/#/$before}"
  else
    _wanted -V sessions expl session compadd -l -d shown -- $names
  fi
}

compdef _mob_ops mob-ops
# Show the list on the first Tab, then move with Tab or the arrow keys. Only for mob-ops.
zstyle ':completion:*:*:mob-ops:*' menu yes select
