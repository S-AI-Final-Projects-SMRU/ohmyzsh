# R14-T008 Evidence — `plugins/brew`

## Tool versions
- zsh: `zsh 5.9 (arm64-apple-darwin26.0)`
- Python: `3.14.7 (v3.14.7:823f0323ee6, Aug  5 2026, 07:07:01) [Clang 21.0.0 (clang-2100.1.1.101)]`

## Native checks
- `zsh -n plugins/brew/brew.plugin.zsh` — PASS (exit 0)
- `zsh -n plugins/brew/tests/brew.test.zsh` — PASS (exit 0)
- `zsh -df plugins/brew/tests/brew.test.zsh` — PASS (exit 0); 4 tests, 0 failures

## Alias contract cases
| Test | Input | Expected exit | Actual exit | Actual argv | Shell state | Result |
| --- | --- | ---: | ---: | --- | --- | --- |
| `ba_maps_to_autoremove` | `ba` | 0 | 0 | `["autoremove"]` | unchanged | **PASS** |
| `bcfg_maps_to_config` | `bcfg` | 0 | 0 | `["config"]` | unchanged | **PASS** |
| `bci_failure_preserves_cask_argument_and_status` | `bci --verbose "not a real cask"` | 1 | 1 | `["info", "--cask", "--verbose", "not a real cask"]` | unchanged | **PASS** |
| `bci_corrected_token_succeeds` | `bci firefox` | 0 | 0 | `["info", "--cask", "firefox"]` | unchanged | **PASS** |

The `bci_failure_preserves_cask_argument_and_status` case reaches the stub's real non-zero return (1); `bci_corrected_token_succeeds` then verifies the corrected invocation exits 0.

- Repository changes outside `work/R14-T008/` during the check: `none`
- Overall result: **PASS**
