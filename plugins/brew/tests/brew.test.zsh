#!/usr/bin/env zsh

# Run with: zsh -df plugins/brew/tests/brew.test.zsh
emulate -LR zsh

plugin_dir=${0:A:h:h}
repo_dir=${plugin_dir:h:h}
test_dir=$(mktemp -d) || exit 1
trap 'command rm -rf -- "$test_dir"' EXIT

typeset -i tests=0 failures=0
typeset stub_bin="$test_dir/bin"
typeset zdotdir="$test_dir/zdotdir"
typeset home_dir="$test_dir/home"
typeset log_file="$test_dir/brew.argv"
typeset state_file="$test_dir/shell.state"
typeset stdout_file="$test_dir/stdout"
typeset stderr_file="$test_dir/stderr"
typeset brew_stub="$stub_bin/brew"
typeset zsh_bin=${commands[zsh]}

mkdir -p "$stub_bin" "$zdotdir" "$home_dir"

# Log each argument on its own line so the fixture can distinguish one quoted
# argument containing spaces from multiple arguments.
cat >| "$brew_stub" <<'EOF'
#!/bin/sh
{
  printf 'argc=%s\n' "$#"
  for arg do
    printf 'argv=%s\n' "$arg"
  done
} > "${BREW_ARGV_LOG:?}"
if [ "${BREW_STUB_EXIT:-0}" -ne 0 ]; then
  printf '%s\n' "${BREW_STUB_ERROR:-stubbed brew failure}" >&2
fi
exit "${BREW_STUB_EXIT:-0}"
EOF
chmod +x "$brew_stub"

check_case() {
  local name=$1 command_line=$2 exit_status=$3 expected_argv=$4 expected_error=$5
  local expected_log actual_log actual_error rc expected_state actual_state expected_argc
  local arg_line
  local -a actual_args expected_args state_lines
  (( tests++ ))

  : >| "$log_file"
  : >| "$state_file"
  : >| "$stdout_file"
  : >| "$stderr_file"

  expected_state=$'before:ZDOTDIR='"$zdotdir"$'\nbefore:HOMEBREW_PREFIX='"$test_dir/homebrew"$'\nbefore:PATH='"$stub_bin:/usr/bin:/bin"$'\nafter:ZDOTDIR='"$zdotdir"$'\nafter:HOMEBREW_PREFIX='"$test_dir/homebrew"$'\nafter:PATH='"$stub_bin:/usr/bin:/bin"

  command env \
    ZDOTDIR="$zdotdir" \
    HOME="$home_dir" \
    ZSH="$repo_dir" \
    PATH="$stub_bin:/usr/bin:/bin" \
    HOMEBREW_PREFIX="$test_dir/homebrew" \
    BREW_ARGV_LOG="$log_file" \
    BREW_STATE_LOG="$state_file" \
    BREW_TEST_COMMAND="$command_line" \
    BREW_STUB_EXIT="$exit_status" \
    BREW_STUB_ERROR="$expected_error" \
    "$zsh_bin" -df -c '
      source "$ZSH/plugins/brew/brew.plugin.zsh" || exit 98
      {
        print -r -- "before:ZDOTDIR=$ZDOTDIR"
        print -r -- "before:HOMEBREW_PREFIX=$HOMEBREW_PREFIX"
        print -r -- "before:PATH=$PATH"
      } >| "$BREW_STATE_LOG"
      eval "$BREW_TEST_COMMAND"
      brew_status=$?
      {
        print -r -- "after:ZDOTDIR=$ZDOTDIR"
        print -r -- "after:HOMEBREW_PREFIX=$HOMEBREW_PREFIX"
        print -r -- "after:PATH=$PATH"
      } >> "$BREW_STATE_LOG"
      exit $brew_status
    ' >| "$stdout_file" 2>| "$stderr_file"
  rc=$?

  actual_log=$(command cat -- "$log_file")
  actual_error=$(command cat -- "$stderr_file")
  actual_state=$(command cat -- "$state_file")
  expected_args=("${(@f)expected_argv}")
  expected_argc=${#expected_args}
  expected_log="argc=$expected_argc
$expected_argv"
  actual_args=("${(@f)${actual_log#*$'\n'}}")
  state_lines=("${(@f)actual_state}")

  print -r -- "CASE: $name | exit=$rc"
  for arg_line in "${actual_args[@]}"; do
    print -r -- "ARGV: ${arg_line#argv=}"
  done
  for state_line in "${state_lines[@]}"; do
    print -r -- "STATE: $state_line"
  done
  print -r -- "STDERR: $actual_error"

  if (( rc == exit_status )) &&
    [[ "$actual_log" == "$expected_log" ]] &&
    [[ "$actual_error" == "$expected_error" ]] &&
    [[ "$actual_state" == "$expected_state" ]]; then
    print -r -- "PASS: $name | exit=$rc | $actual_log"
  else
    print -u2 -r -- "FAIL: $name"
    print -u2 -r -- "  expected exit=$exit_status argv=[$expected_log] stderr=[$expected_error]"
    print -u2 -r -- "  actual   exit=$rc argv=[$actual_log] stderr=[$actual_error]"
    print -u2 -r -- "  expected state=[$expected_state]"
    print -u2 -r -- "  actual state=[$actual_state]"
    (( failures++ ))
  fi
}

# Each command runs in a fresh zsh with temporary ZDOTDIR and a stub brew.
check_case 'ba_maps_to_autoremove' 'ba' 0 $'argv=autoremove' ''
check_case 'bcfg_maps_to_config' 'bcfg' 0 $'argv=config' ''
check_case 'bci_failure_preserves_cask_argument_and_status' \
  'bci --verbose "not a real cask"' 1 \
  $'argv=info\nargv=--cask\nargv=--verbose\nargv=not a real cask' \
  "Error: Cask 'not a real cask' is unavailable."
check_case 'bci_corrected_token_succeeds' 'bci firefox' 0 \
  $'argv=info\nargv=--cask\nargv=firefox' ''

print -r -- "$tests tests, $failures failures"
(( tests > 0 && failures == 0 ))
