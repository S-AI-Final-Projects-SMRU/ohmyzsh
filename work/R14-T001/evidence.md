# R14-T001 Evidence — `plugins/rails`

## Tool Versions & Git Context
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7 (v3.14.7:823f0323ee6, Aug  5 2026, 07:07:01) [Clang 21.0.0 (clang-2100.1.1.101)]`
- Branch: `R14-T001` (`4c66ff89cd888523c88b8cbbab02e6e5e0bc738f`)

## Native & Fixture Checks
- `zsh -n plugins/rails/rails.plugin.zsh` -> exit `0`
- `zsh -n plugins/rails/tests/rails.test.zsh` -> exit `0`
- `zsh -df plugins/rails/tests/rails.test.zsh` -> exit `0` (`25 tests, 0 failures`)

## Isolated Contract Cases (`ZDOTDIR` + `ZSH` + `compinit` + Stub `PATH`)
| Case | Kind | Expected Exit | Actual Exit | Argv Logged | Status |
| --- | --- | ---: | ---: | --- | --- |
| `rails_bin_stubs_success_and_quoting` | `ordinary_success` | `0` | `0` | `rails ["console", "arg with spaces", "it's ok"]` | **PASS** |
| `rails_script_server_legacy_dispatch` | `ordinary_success` | `0` | `0` | `ruby ["script/console", "env with spaces", "--sandbox"]` | **PASS** |
| `rails_script_server_empty_args_failure` | `empty_missing_state` | `1` | `1` | `(none)` | **PASS** |
| `rails_missing_from_path_failure` | `empty_missing_state` | `127` | `127` | `(none)` | **PASS** |
| `rake_gemfile_bundle_exec_success` | `ordinary_success` | `0` | `0` | `bundle ["exec", "rake", "db:migrate", "NAME=add users"]` | **PASS** |
| `rake_gemfile_without_bundle_fallback_success` | `empty_missing_state` | `0` | `0` | `rake ["task with spaces"]` | **PASS** |
| `devlog_existing_file_success` | `ordinary_success` | `0` | `0` | `tail ["-f", "log/development.log"]` | **PASS** |
| `devlog_missing_logfile_failure` | `empty_missing_state` | `1` | `1` | `tail ["-f", "log/development.log"]` | **PASS** |

- Tracked repository state unchanged during check run: `True`
- Overall check result: **PASS**
