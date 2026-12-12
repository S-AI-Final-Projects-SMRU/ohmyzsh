# R14-T002 Evidence — `plugins/nvm`

## Tool Versions & Git Context
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7 (v3.14.7:823f0323ee6, Aug  5 2026, 07:07:01) [Clang 21.0.0 (clang-2100.1.1.101)]`
- Branch: `R14-T002` (`44a5decbc48c4f1885c754eb2044d09a466e4187`)

## Native & Fixture Checks
- `zsh -n plugins/nvm/nvm.plugin.zsh` -> exit `0`
- `zsh -n plugins/nvm/tests/nvm.test.zsh` -> exit `0`
- `zsh -df plugins/nvm/tests/nvm.test.zsh` -> exit `0` (`10 tests, 0 failures`)

## Isolated Contract Cases (`ZDOTDIR` + `ZSH` + `compinit` + Stub `PATH`)
| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Status |
| --- | --- | ---: | ---: | --- | --- |
| `minimum_lazy_load_zero_args` | `minimum_accepted` | `0` | `0` | `source_nvm.sh [], source_bash_completion [""]` | **PASS** |
| `minimum_lazy_node_quoted_args` | `minimum_accepted` | `0` | `0` | `source_nvm.sh [], source_bash_completion [""], node ["-e", "console.log(1)", "arg with spaces", "it's ok"]` | **PASS** |
| `optional_lazy_cmd_custom_command` | `optional_argument` | `0` | `0` | `source_nvm.sh [], source_bash_completion [""], eslint ["--config", "my config.json"]` | **PASS** |
| `optional_autoload_and_silent_autoload` | `optional_argument` | `0` | `0` | `source_nvm.sh [], source_bash_completion [""], nvm ["version", "v20.11.0"], nvm ["version"], nvm ["use", "--silent"]` | **PASS** |
| `invalid_missing_nvm_dir_state` | `invalid_or_missing_state` | `0` | `0` | `(none)` | **PASS** |
| `invalid_lazy_cmd_without_lazy_yes` | `invalid_or_missing_state` | `0` | `0` | `source_nvm.sh [], source_bash_completion [""]` | **PASS** |
| `invalid_lazy_cmd_missing_binary_127` | `invalid_or_missing_state` | `127` | `127` | `source_nvm.sh [], source_bash_completion [""]` | **PASS** |

- Tracked repository state unchanged during check run: `True`
- Overall check result: **PASS**
