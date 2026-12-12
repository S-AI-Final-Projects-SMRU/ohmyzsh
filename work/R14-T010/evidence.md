# R14-T010 Evidence — `plugins/tldr`

## Tool Versions
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- `platform`: `macOS-27.2.1-arm64-arm-64bit-Mach-O`

## Native & Regression Checks
- `zsh -n plugins/tldr/tldr.plugin.zsh` -> exit `0`

| Case | Input | Expected `BUFFER` | Actual `BUFFER` | ZLE calls | tldr argv | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `transforms_command_line_to_tldr_lookup` | `git status --short` | `tldr git` | `tldr git` | `[["-N", "tldr-command-line"], ["end-of-line"]]` | `[{"argv": ["git"], "exit_status": 0}]` | **PASS** |
| `leaves_existing_tldr_line_unchanged` | `tldr git` | `tldr git` | `tldr git` | `[["-N", "tldr-command-line"]]` | `[{"argv": ["git"], "exit_status": 0}]` | **PASS** |
| `uses_history_when_buffer_is_empty` | `` | `tldr git` | `tldr git` | `[["-N", "tldr-command-line"], ["up-history"], ["end-of-line"]]` | `[{"argv": ["git"], "exit_status": 0}]` | **PASS** |
| `inverted_already_tldr_guard_is_rejected_by_valid_command` | `git status --short` | `tldr git` | `git status --short` | `[["-N", "tldr-command-line"]]` | `[]` | **PASS** |

A temporary one-condition mutant inverted the guard for lines that
already start with `tldr `. The valid input `git status --short`
rejects it: the mutant leaves the buffer unchanged instead of
producing `tldr git`. The mutant is created and removed in a temporary
directory; it is not part of the repository change.

All widget cases use temporary HOME, ZDOTDIR, PATH and working
directories plus a stub `tldr` executable. No real tldr pages or
services are accessed; each test fixture checks its state and cleanup.

- Overall check result: **PASS**
