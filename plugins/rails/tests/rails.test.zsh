#!/usr/bin/env zsh

# Run with: zsh -df plugins/rails/tests/rails.test.zsh
emulate -LR zsh

plugin_dir=${0:A:h:h}
repo_dir=${plugin_dir:h:h}
test_dir=$(mktemp -d) || exit 1
trap 'command rm -rf -- "$test_dir"' EXIT

typeset -i tests=0 failures=0
typeset stub_bin="$test_dir/bin"
typeset empty_bin="$test_dir/empty_bin"
typeset log_file="$test_dir/stub.log"
typeset out_file="$test_dir/stdout"
typeset err_file="$test_dir/stderr"
typeset project_dir="$test_dir/project with spaces"
typeset original_pwd

mkdir -p "$stub_bin" "$empty_bin" "$test_dir/zdotdir" "$test_dir/home" "$test_dir/cache"

# Create PATH-based executable stubs that log exact argv boundaries and cwd.
create_stub() {
  local target=$1
  mkdir -p "${target:h}"
  cat >| "$target" <<'EOF'
#!/bin/zsh -f
local log_path="${STUB_LOG_FILE:?}"
local cmd_name="${0:t}"
local rc="${STUB_EXIT_CODE:-0}"
print -r -- "cmd=${cmd_name}|cwd=${PWD}|argc=$#|argv=${(j: :)${(@q+)@}}" >> "$log_path"
if [[ -n "${STUB_STDOUT:-}" ]]; then
  print -r -- "$STUB_STDOUT"
fi
if [[ -n "${STUB_STDERR:-}" ]]; then
  print -u2 -r -- "$STUB_STDERR"
fi
return "$rc"
EOF
  chmod +x "$target"
}

for cmd in rails rake ruby bundle; do
  create_stub "$stub_bin/$cmd"
done

# Stub tail to behave like real tail on log/development.log without blocking on -f.
cat >| "$stub_bin/tail" <<'EOF'
#!/bin/zsh -f
local log_path="${STUB_LOG_FILE:?}"
local rc="${STUB_EXIT_CODE:-0}"
print -r -- "cmd=tail|cwd=${PWD}|argc=$#|argv=${(j: :)${(@q+)@}}" >> "$log_path"
local target="${@[-1]}"
if [[ ! -e "$target" ]]; then
  print -u2 -r -- "tail: $target: No such file or directory"
  return 1
fi
cat -- "$target"
return "$rc"
EOF
chmod +x "$stub_bin/tail"

export ZDOTDIR="$test_dir/zdotdir"
export HOME="$test_dir/home"
export ZSH="$repo_dir"
export ZSH_CACHE_DIR="$test_dir/cache"
export STUB_LOG_FILE="$log_file"
typeset -gx PATH="$stub_bin:/bin:/usr/bin"

fpath=("$plugin_dir" $fpath)
autoload -Uz compinit
compinit -D -u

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

reset_logs() {
  command rm -f -- "$log_file" "$out_file" "$err_file"
  unset STUB_EXIT_CODE STUB_STDOUT STUB_STDERR
}

reset_project() {
  command rm -rf -- "$project_dir"
  mkdir -p "$project_dir"
  builtin cd "$project_dir"
}

# 1. Explicit plugin bootstrap must not execute external commands and must register aliases/completions.
source "$plugin_dir/rails.plugin.zsh" 2>| "$err_file"
bootstrap_rc=$?
check 'plugin loads cleanly with zero exit status and no stderr' \
  test "$bootstrap_rc" = 0 -a ! -s "$err_file"
check 'plugin loading does not invoke external commands' \
  test ! -e "$log_file"
check 'rails alias maps to _rails_command' \
  test "${aliases[rails]}" = '_rails_command'
check 'rake alias maps to _rake_command' \
  test "${aliases[rake]}" = '_rake_command'
check 'devlog alias maps to tail -f log/development.log' \
  test "${aliases[devlog]}" = 'tail -f log/development.log'
check 'completion is registered for rails and _rails_command' \
  test "${_comps[rails]}" = '_rails' -a "${_comps[_rails_command]}" = '_rails'
check 'completion is registered for rake and _rake_command' \
  test "${_comps[rake]}" = '_rake' -a "${_comps[_rake_command]}" = '_rake'

# 2. _rails_command precedence and argument quoting (ordinary-success cases).
reset_project
create_stub "$project_dir/bin/stubs/rails"
create_stub "$project_dir/bin/rails"
create_stub "$project_dir/script/rails"
create_stub "$project_dir/script/server"
reset_logs
export STUB_STDOUT="stubs-ok"
original_pwd=$PWD
rails console "arg with spaces" "it's quoted" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails prefers bin/stubs/rails, preserves quoting, exit 0, stdout and PWD' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "stubs-ok" \
  -a ! -s "$err_file" \
  -a "$PWD" = "$original_pwd" \
  -a "$(command cat -- "$log_file")" = "cmd=rails|cwd=${project_dir}|argc=3|argv=console 'arg with spaces' 'it'\\''s quoted'"

command rm -f -- "$project_dir/bin/stubs/rails"
reset_logs
export STUB_STDOUT="bin-ok"
rails generate model "User Profile" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails falls back to bin/rails and preserves quoted arguments' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "bin-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=rails|cwd=${project_dir}|argc=3|argv=generate model 'User Profile'"

command rm -f -- "$project_dir/bin/rails"
reset_logs
export STUB_STDOUT="script-rails-ok"
rails db:migrate "STEP=1 2" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails falls back to ruby script/rails and preserves arguments' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "script-rails-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=ruby|cwd=${project_dir}|argc=3|argv=script/rails db:migrate 'STEP=1 2'"

command rm -f -- "$project_dir/script/rails"
reset_logs
export STUB_STDOUT="script-server-ok"
rails console "env with spaces" --sandbox >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails falls back to ruby script/<subcommand> when script/server exists' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "script-server-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=ruby|cwd=${project_dir}|argc=3|argv=script/console 'env with spaces' --sandbox"

# Empty-argument edge case when script/server exists.
reset_logs
rails >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails with empty arguments under script/server returns exit 1 and reports error without calling ruby' \
  test "$rc" = 1 \
  -a ! -s "$out_file" \
  -a "$(command cat -- "$err_file")" = "rails: missing script name under script/" \
  -a ! -e "$log_file"

command rm -f -- "$project_dir/script/server"
reset_logs
export STUB_STDOUT="path-rails-ok"
rails new "my app" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails falls back to command rails on PATH when no local scripts exist' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "path-rails-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=rails|cwd=${project_dir}|argc=2|argv=new 'my app'"

# Empty-argument fallback case on PATH.
reset_logs
rails >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails fallback with zero arguments invokes command rails with argc=0' \
  test "$rc" = 0 \
  -a "$(command cat -- "$log_file")" = "cmd=rails|cwd=${project_dir}|argc=0|argv="

# Non-zero exit status propagation.
reset_logs
export STUB_EXIT_CODE=2
export STUB_STDERR="rails simulated failure"
rails server >| "$out_file" 2>| "$err_file"
rc=$?
check 'rails propagates non-zero exit status and stderr from underlying command' \
  test "$rc" = 2 -a "$(command cat -- "$err_file")" = "rails simulated failure"

# Missing rails command on isolated PATH (failure/missing-state).
reset_logs
(
  PATH="$empty_bin"
  rails --version >| "$out_file" 2>| "$err_file"
)
rc=$?
check 'rails returns 127 when rails command is missing from PATH' \
  test "$rc" = 127 -a -s "$err_file" -a ! -e "$log_file"

# 3. _rake_command precedence and missing-state tests.
reset_project
create_stub "$project_dir/bin/stubs/rake"
create_stub "$project_dir/bin/rake"
print -r -- "source 'https://rubygems.org'" >| "$project_dir/Gemfile"
reset_logs
export STUB_STDOUT="rake-stubs-ok"
rake db:migrate "NAME=add users" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rake prefers bin/stubs/rake and preserves quoted arguments' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "rake-stubs-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=rake|cwd=${project_dir}|argc=2|argv=db:migrate 'NAME=add users'"

command rm -f -- "$project_dir/bin/stubs/rake"
reset_logs
export STUB_STDOUT="rake-bin-ok"
rake routes "GREP=api v1" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rake falls back to bin/rake and preserves quoted arguments' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "rake-bin-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=rake|cwd=${project_dir}|argc=2|argv=routes 'GREP=api v1'"

command rm -f -- "$project_dir/bin/rake"
reset_logs
export STUB_STDOUT="bundle-rake-ok"
rake test "TESTOPTS=--name='test spaces'" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rake uses bundle exec rake when Gemfile and bundle exist' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "bundle-rake-ok" \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=bundle|cwd=${project_dir}|argc=4|argv=exec rake test 'TESTOPTS=--name='\''test spaces'\'"

command rm -f -- "$project_dir/Gemfile"
print -r -- "source 'https://rubygems.org'" >| "$project_dir/gems.rb"
reset_logs
export STUB_STDOUT="gemsrb-rake-ok"
rake stats >| "$out_file" 2>| "$err_file"
rc=$?
check 'rake uses bundle exec rake when gems.rb and bundle exist' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "gemsrb-rake-ok" \
  -a "$(command cat -- "$log_file")" = "cmd=bundle|cwd=${project_dir}|argc=3|argv=exec rake stats"

# Missing bundle with Gemfile/gems.rb falls back to command rake.
mkdir -p "$test_dir/rake_only_bin"
create_stub "$test_dir/rake_only_bin/rake"
reset_logs
(
  PATH="$test_dir/rake_only_bin"
  export STUB_STDOUT="rake-no-bundle-ok"
  rake "task with spaces" >| "$out_file" 2>| "$err_file"
)
rc=$?
check 'rake falls back to command rake when bundle is missing from PATH even with gems.rb' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "rake-no-bundle-ok" \
  -a "$(command cat -- "$log_file")" = "cmd=rake|cwd=${project_dir}|argc=1|argv='task with spaces'"

command rm -f -- "$project_dir/gems.rb"
reset_logs
export STUB_STDOUT="path-rake-ok"
rake "arg with spaces" >| "$out_file" 2>| "$err_file"
rc=$?
check 'rake falls back to command rake when no local scripts or Gemfile exist' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = "path-rake-ok" \
  -a "$(command cat -- "$log_file")" = "cmd=rake|cwd=${project_dir}|argc=1|argv='arg with spaces'"

# Missing rake on isolated PATH.
reset_logs
(
  PATH="$empty_bin"
  rake >| "$out_file" 2>| "$err_file"
)
rc=$?
check 'rake returns 127 when neither bundle nor rake exists on PATH' \
  test "$rc" = 127 -a -s "$err_file" -a ! -e "$log_file"

# 4. devlog alias tests (ordinary-success and missing log/development.log state).
reset_project
mkdir -p "$project_dir/log"
print -r -- "Started GET \"/\" for 127.0.0.1" >| "$project_dir/log/development.log"
reset_logs
devlog >| "$out_file" 2>| "$err_file"
rc=$?
check 'devlog tails log/development.log with expected argv and exit 0' \
  test "$rc" = 0 \
  -a "$(command cat -- "$out_file")" = 'Started GET "/" for 127.0.0.1' \
  -a ! -s "$err_file" \
  -a "$(command cat -- "$log_file")" = "cmd=tail|cwd=${project_dir}|argc=2|argv=-f log/development.log"

command rm -rf -- "$project_dir/log"
reset_logs
devlog >| "$out_file" 2>| "$err_file"
rc=$?
check 'devlog fails cleanly when log/development.log is missing and creates no log directory' \
  test "$rc" = 1 \
  -a ! -s "$out_file" \
  -a "$(command cat -- "$err_file")" = "tail: log/development.log: No such file or directory" \
  -a ! -e "$project_dir/log" \
  -a "$(command cat -- "$log_file")" = "cmd=tail|cwd=${project_dir}|argc=2|argv=-f log/development.log"

print -r -- "$tests tests, $failures failures"
(( tests > 0 && failures == 0 ))
