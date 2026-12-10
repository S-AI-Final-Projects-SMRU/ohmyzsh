#!/usr/bin/env zsh

# Run with: zsh -df plugins/ant/tests/ant.test.zsh
emulate -LR zsh

plugin_dir=${0:A:h:h}
repo_dir=${plugin_dir:h:h}
test_dir=$(mktemp -d) || exit 1
trap 'command rm -rf -- "$test_dir"' EXIT

typeset -i tests=0 failures=0
typeset stub_bin="$test_dir/bin"
typeset log_file="$test_dir/stub.log"
typeset comp_file="$test_dir/compadd.log"
typeset proj_dir="$test_dir/ant project"

mkdir -p "$stub_bin" "$test_dir/zdotdir" "$test_dir/home" "$test_dir/cache" "$proj_dir"

# Stub ant on temporary PATH to log exact argv without invoking a real JVM/Ant.
cat >| "$stub_bin/ant" <<'EOF'
#!/bin/zsh -f
{
  print -r -- "cmd=ant"
  print -r -- "cwd=$PWD"
  print -r -- "argc=$#"
  for arg in "$@"; do
    print -r -- "argv=${(q)arg}"
  done
} >> "${STUB_LOG_FILE:?}"
if [[ "${STUB_ANT_EXIT:-0}" != "0" ]]; then
  print -u2 -r -- "${STUB_ANT_STDERR:-Buildfile: build.xml failed}"
  return "${STUB_ANT_EXIT}"
fi
cat <<'OUT'
Buildfile: build.xml

Main targets:

 compile   Compile Java sources
 test      Run unit tests
 package   Build JAR artifact
Default target: compile
OUT
EOF
chmod +x "$stub_bin/ant"

export ZDOTDIR="$test_dir/zdotdir"
export HOME="$test_dir/home"
export ZSH="$repo_dir"
export ZSH_CACHE_DIR="$test_dir/cache"
export STUB_LOG_FILE="$log_file"
typeset -gx PATH="$stub_bin:/bin:/usr/bin"

fpath=("$plugin_dir" $fpath)
autoload -Uz compinit
compinit -D -u

# Stub compadd to capture completion candidates outside an interactive ZLE session.
compadd() {
  [[ $1 == -- ]] && shift
  print -rl -- "$@" >| "$comp_file"
}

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

# 1. Bootstrap & ANT_ARGS behavior (default vs preserved user value).
unset ANT_ARGS
typeset UNRELATED_VAR="unchanged-value"
source "$plugin_dir/ant.plugin.zsh"
check 'plugin sets default ANT_ARGS when unset and registers _comps[ant]=_ant' \
  test "$ANT_ARGS" = '-logger org.apache.tools.ant.listener.AnsiColorLogger' \
  -a "${_comps[ant]}" = '_ant' \
  -a "$UNRELATED_VAR" = 'unchanged-value' \
  -a ! -e "$log_file"

custom_out=$(zsh -df -c '
  export ANT_ARGS="-quiet"
  source "$1"
  print -r -- "$ANT_ARGS"
' zsh "$plugin_dir/ant.plugin.zsh")
check 'plugin preserves pre-existing ANT_ARGS' \
  test "$custom_out" = '-quiet'

# Load _ant definition for direct completion tests.
autoload +X _ant

# 2. Missing-state: no build.xml -> _ant does not run ant or create .ant_targets.
builtin cd "$proj_dir"
print -r -- "keep" >| "$proj_dir/unrelated.txt"
_ant
rc=$?
check 'missing build.xml skips ant invocation, creates no .ant_targets and preserves unrelated.txt' \
  test "$rc" = 0 \
  -a ! -e "$log_file" \
  -a ! -e "$proj_dir/.ant_targets" \
  -a "$(command cat -- "$proj_dir/unrelated.txt")" = 'keep'

# 3. Ordinary-success: build.xml present, no .ant_targets -> generates cache & completes targets.
print -r -- "<project/>" >| "$proj_dir/build.xml"
command rm -f -- "$log_file" "$comp_file"
_ant
rc=$?
expected_ant_call=$'cmd=ant\ncwd='"$proj_dir"$'\nargc=1\nargv=-p'
check 'first completion generates .ant_targets via ant -p and passes targets separately to compadd' \
  test "$rc" = 0 \
  -a "$(command cat -- "$log_file")" = "$expected_ant_call" \
  -a -f "$proj_dir/.ant_targets" \
  -a "$(command cat -- "$comp_file")" = $'compile\ntest\npackage' \
  -a "$(command cat -- "$proj_dir/unrelated.txt")" = 'keep'

# 4. Ordinary-success: cached .ant_targets newer than build.xml -> skips ant -p, still completes!
command rm -f -- "$log_file" "$comp_file"
_ant
rc=$?
check 'cached .ant_targets completes targets without re-running ant -p' \
  test "$rc" = 0 \
  -a ! -e "$log_file" \
  -a "$(command cat -- "$comp_file")" = $'compile\ntest\npackage'

# 5. Failure / edge-state: build.xml newer than .ant_targets and ant -p fails -> preserves old .ant_targets.
command rm -f -- "$log_file" "$comp_file"
print -r -- "old_target" >| "$proj_dir/.ant_targets"
touch -t 202001010000 "$proj_dir/.ant_targets"
touch -t 202001020000 "$proj_dir/build.xml"
export STUB_ANT_EXIT=1
_ant 2>| "$test_dir/err"
rc=$?
unset STUB_ANT_EXIT
expected_ant_call=$'cmd=ant\ncwd='"$proj_dir"$'\nargc=1\nargv=-p'
check 'failed ant -p returns non-zero and does not overwrite existing .ant_targets' \
  test "$rc" = 1 \
  -a "$(command cat -- "$log_file")" = "$expected_ant_call" \
  -a -s "$test_dir/err" \
  -a "$(command cat -- "$proj_dir/.ant_targets")" = 'old_target' \
  -a ! -e "$comp_file"

print -r -- "$tests tests, $failures failures"
(( tests > 0 && failures == 0 ))
