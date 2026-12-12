# R14-T006 Evidence — `plugins/autopep8`

## Tool Versions
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- `platform`: `macOS-27.2.1-arm64-arm-64bit-Mach-O`

## Native Checks
- `zsh -n plugins/autopep8/README.md` -> exit `0` (requested target; not a shell source file)
- `zsh -n plugins/autopep8/_autopep8` -> exit `0`

## Characterization Cases

| Case | Kind | Expected exit | Actual exit | `_arguments` invocation count | Status |
| --- | --- | ---: | ---: | ---: | --- |
| `completion_preserves_option_and_file_argument_specs` | `ordinary_success` | `0` | `0` | `24` | **PASS** |
| `completion_propagates_arguments_parser_failure` | `parser_failure_edge` | `7` | `7` | `24` | **PASS** |

Both cases source the actual completion definition in a temporary
Zsh environment and stub `_arguments` to capture its complete argv
as NUL-separated arguments. The success case verifies every option
and file argument spec; the edge case verifies that a nonzero parser
status propagates. The temporary `autopep8` executable is not invoked,
and the working-directory fixture remains unchanged.

The original completion declarations were characterized first: both
cases passed with 24 `_arguments` arguments. Paired short/long aliases
now share a brace-expanded declaration; expected and actual argument
lists still match exactly, including their original long-before-short
ordering. This makes the shared option state explicit without changing
the completion behavior.

- Overall check result: **PASS**
