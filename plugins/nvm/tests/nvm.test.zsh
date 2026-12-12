#!/usr/bin/env zsh

# Run with: zsh -df plugins/nvm/tests/nvm.test.zsh
emulate -LR zsh

plugin_dir=${0:A:h:h}
repo_dir=${plugin_dir:h:h}
test_dir=$(mktemp -d) || exit 1
trap 'command rm -rf -- "$test_dir"' EXIT

typeset -i tests=0 failures=0

check() {
  local description=$1
  shift
  (( tests++ ))
  if "$@"; then
    print -r -- "PASS: $description"
  else
    print -u2 -r -- "FAIL: $description"
    (( failures++ ))
  fi
}

# Helper to run an isolated zsh subshell with its own ZDOTDIR, HOME, NVM_DIR and stub PATH.
run_isolated() {
  local case_dir=$1
  local script_body=$2
  mkdir -p "$case_dir/zdotdir" "$case_dir/home" "$case_dir/bin" "$case_dir/cache"
  cat >| "$case_dir/run.zsh" <<EOF
emulate -LR zsh
export ZDOTDIR="$case_dir/zdotdir"
export HOME="$case_dir/home"
export ZSH="$repo_dir"
export ZSH_CACHE_DIR="$case_dir/cache"
export CASE_DIR="$case_dir"
typeset -gx PATH="$case_dir/bin:/bin:/usr/bin"
autoload -Uz compinit
compinit -D -u
$script_body
EOF
  zsh -df "$case_dir/run.zsh"
}

create_nvm_fixture() {
  local nvm_dir=$1
  local log_file=$2
  mkdir -p "$nvm_dir"
  cat >| "$nvm_dir/nvm.sh" <<EOF
print -r -- "source:nvm.sh" >> "$log_file"
nvm() {
  print -r -- "cmd=nvm|argc=\$#|argv=\${(j: :)\${(@q+)@}}" >> "$log_file"
  case "\$1" in
    version)
      if [[ "\$2" == "default" ]]; then
        print -r -- "v20.0.0"
      elif [[ -n "\$2" ]]; then
        print -r -- "\$2"
      else
        print -r -- "v18.0.0"
      fi
      ;;
  esac
  return 0
}
nvm_find_nvmrc() {
  if [[ -f "\$PWD/.nvmrc" ]]; then
    print -r -- "\$PWD/.nvmrc"
  fi
}
EOF
  cat >| "$nvm_dir/bash_completion" <<EOF
print -r -- "source:bash_completion:ZSH_VERSION=\${ZSH_VERSION-UNSET}" >> "$log_file"
_mock_nvm_comp() { :; }
complete -F _mock_nvm_comp nvm
EOF
}

create_path_stub() {
  local target=$1
  local log_file=$2
  mkdir -p "${target:h}"
  cat >| "$target" <<EOF
#!/bin/zsh -f
print -r -- "cmd=\${0:t}|argc=\$#|argv=\${(j: :)\${(@q+)@}}" >> "$log_file"
print -r -- "\${0:t}-ok"
EOF
  chmod +x "$target"
}

# 1. Missing NVM_DIR / missing nvm.sh (supported empty/missing-state).
c1="$test_dir/c1"
out=$(run_isolated "$c1" "
  unset NVM_DIR
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c1/err\"
  print -r -- \"rc=\$?|nvm=\${+functions[nvm]}|lazy=\${+functions[_omz_nvm_load]}|autoload=\${+functions[load-nvmrc]}\"
")
check 'missing NVM_DIR returns cleanly without defining nvm or lazy wrappers' \
  test "$out" = 'rc=0|nvm=0|lazy=0|autoload=0' -a ! -s "$c1/err"

# 2. Already-loaded nvm guard skips re-sourcing NVM_DIR/nvm.sh.
c2="$test_dir/c2"
create_nvm_fixture "$c2/nvm" "$c2/log"
out=$(run_isolated "$c2" "
  export NVM_DIR=\"$c2/nvm\"
  nvm() { print -r -- existing-nvm; }
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c2/err\"
  print -r -- \"rc=\$?|out=\$(nvm)|log_exists=\$([[ -e '$c2/log' ]] && print 1 || print 0)\"
")
check 'already-defined nvm skips sourcing nvm.sh and preserves existing function' \
  test "$out" = 'rc=0|out=existing-nvm|log_exists=0' -a ! -s "$c2/err"

# 3. Eager initialization + completion registration.
c3="$test_dir/c3"
create_nvm_fixture "$c3/nvm" "$c3/log"
out=$(run_isolated "$c3" "
  export NVM_DIR=\"$c3/nvm\"
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c3/err\"
  print -r -- \"rc=\$?|nvm=\${+functions[nvm]}|comp=\${_comps[nvm]}|setup_comp=\${+functions[_omz_nvm_setup_completion]}|setup_auto=\${+functions[_omz_nvm_setup_autoload]}\"
")
check 'eager init sources nvm.sh, registers completion and cleans up setup helpers' \
  test "$out" = 'rc=0|nvm=1|comp=_bash_complete -F _mock_nvm_comp|setup_comp=0|setup_auto=0' -a ! -s "$c3/err"
check 'eager init sources nvm.sh and bash_completion with empty ZSH_VERSION' \
  test "$(command cat -- "$c3/log")" = $'source:nvm.sh\nsource:bash_completion:ZSH_VERSION='

# 4. Minimum accepted lazy-load argument list (_omz_nvm_load with 0 args, nvm/node with quoted args).
c4="$test_dir/c4"
create_nvm_fixture "$c4/nvm" "$c4/log"
create_path_stub "$c4/bin/node" "$c4/log"
out=$(run_isolated "$c4" "
  export NVM_DIR=\"$c4/nvm\"
  zstyle ':omz:plugins:nvm' lazy yes
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c4/err\"
  before_log=\$([[ -e '$c4/log' ]] && print 1 || print 0)
  before_lazy=\${+functions[_omz_nvm_load]}
  _omz_nvm_load
  after_lazy=\${+functions[_omz_nvm_load]}
  after_node_fn=\${+functions[node]}
  node -e \"console.log(1)\" \"arg with spaces\" \"it's ok\" >| \"$c4/node_out\"
  nvm --version >| \"$c4/nvm_out\"
  print -r -- \"before_log=\$before_log|before_lazy=\$before_lazy|after_lazy=\$after_lazy|after_node_fn=\$after_node_fn|comp=\${_comps[nvm]}\"
")
check 'lazy mode defers sourcing until _omz_nvm_load and unfunctions wrappers' \
  test "$out" = 'before_log=0|before_lazy=1|after_lazy=0|after_node_fn=0|comp=_bash_complete -F _mock_nvm_comp' -a ! -s "$c4/err"
IFS= read -r -d '' expected_c4_log <<'EOF' || true
source:nvm.sh
source:bash_completion:ZSH_VERSION=
cmd=node|argc=4|argv=-e 'console.log(1)' 'arg with spaces' 'it'\''s ok'
cmd=nvm|argc=1|argv=--version
EOF
expected_c4_log=${expected_c4_log%$'\n'}
check 'lazy-loaded node and nvm preserve exact quoted arguments' \
  test "$(command cat -- "$c4/log")" = "$expected_c4_log"

# 5. Optional arguments: lazy-cmd + autoload + silent-autoload.
c5="$test_dir/c5"
create_nvm_fixture "$c5/nvm" "$c5/log"
create_path_stub "$c5/bin/eslint" "$c5/log"
mkdir -p "$c5/proj"
print -r -- "v20.11.0" >| "$c5/proj/.nvmrc"
out=$(run_isolated "$c5" "
  export NVM_DIR=\"$c5/nvm\"
  zstyle ':omz:plugins:nvm' lazy yes
  zstyle ':omz:plugins:nvm' lazy-cmd eslint prettier
  zstyle ':omz:plugins:nvm' autoload yes
  zstyle ':omz:plugins:nvm' silent-autoload yes
  builtin cd \"$c5/proj\"
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c5/err\"
  has_eslint=\${+functions[eslint]}
  has_prettier=\${+functions[prettier]}
  eslint --config \"my config.json\" >| \"$c5/eslint_out\"
  print -r -- \"eslint=\$has_eslint|prettier=\$has_prettier|load_nvmrc=\${+functions[load-nvmrc]}|hook=\${chpwd_functions[(Ie)load-nvmrc]}\"
")
check 'optional lazy-cmd and autoload+silent-autoload register wrappers and chpwd hook' \
  test "$out" = 'eslint=1|prettier=1|load_nvmrc=1|hook=1' -a ! -s "$c5/err"
check 'optional lazy-cmd forwards quoted arguments and autoload passes --silent' \
  test "$(command cat -- "$c5/log")" = $'source:nvm.sh\nsource:bash_completion:ZSH_VERSION=\ncmd=nvm|argc=2|argv=version v20.11.0\ncmd=nvm|argc=1|argv=version\ncmd=nvm|argc=2|argv=use --silent\ncmd=eslint|argc=2|argv=--config \'my config.json\''

# 6. Documented invalid / ineffective combinations:
# 6a. lazy-cmd without lazy yes does not create lazy wrappers; nvm loads eagerly.
c6="$test_dir/c6"
create_nvm_fixture "$c6/nvm" "$c6/log"
out=$(run_isolated "$c6" "
  export NVM_DIR=\"$c6/nvm\"
  zstyle ':omz:plugins:nvm' lazy-cmd eslint
  zstyle ':omz:plugins:nvm' silent-autoload yes
  source \"$plugin_dir/nvm.plugin.zsh\" 2>| \"$c6/err\"
  print -r -- \"lazy=\${+functions[_omz_nvm_load]}|eslint_fn=\${+functions[eslint]}|load_nvmrc=\${+functions[load-nvmrc]}|nvm=\${+functions[nvm]}\"
")
check 'lazy-cmd without lazy=yes and silent-autoload without autoload=yes have no effect' \
  test "$out" = 'lazy=0|eslint_fn=0|load_nvmrc=0|nvm=1' -a ! -s "$c6/err"

# 6b. lazy-cmd pointing to a missing binary returns 127 after lazy load.
c7="$test_dir/c7"
create_nvm_fixture "$c7/nvm" "$c7/log"
out=$(run_isolated "$c7" "
  export NVM_DIR=\"$c7/nvm\"
  zstyle ':omz:plugins:nvm' lazy yes
  zstyle ':omz:plugins:nvm' lazy-cmd missing_custom_tool
  source \"$plugin_dir/nvm.plugin.zsh\"
  missing_custom_tool --flag >| \"$c7/out\" 2>| \"$c7/err\"
  rc=\$?
  print -r -- \"rc=\$rc|fn=\${+functions[missing_custom_tool]}|nvm=\${+functions[nvm]}\"
")
check 'lazy-cmd for missing binary lazy-loads nvm then returns 127' \
  test "$out" = 'rc=127|fn=0|nvm=1' -a -s "$c7/err"

print -r -- "$tests tests, $failures failures"
(( tests > 0 && failures == 0 ))
