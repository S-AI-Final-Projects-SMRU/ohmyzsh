# R14-T009 Evidence — `plugins/jfrog`

## Tool Versions
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- `platform`: `macOS-27.2.1-arm64-arm-64bit-Mach-O`

## Native & Fixture Checks
- `zsh -n plugins/jfrog/jfrog.plugin.zsh` -> exit `0`

| Case | Kind | Expected status | Actual status | JFrog stub argv | Cleanup | Result |
| --- | --- | ---: | ---: | --- | --- | --- |
| `both_command_names_generate_candidates_with_exact_argv` | `ordinary_success` | `0` | `[0, 0]` | `[{"command": "jfrog", "argv": ["rt", "upload", "folder with space", "--generate-bash-completion"], "hack": "1", "exit_status": 0}, {"command": "jf", "argv": ["rt", "upload", "folder with space", "--generate-bash-completion"], "hack": "1", "exit_status": 0}]` | `True` | **PASS** |
| `jfrog_cli_failure_falls_back_to_file_completion` | `command_failure_edge` | `23` | `[23]` | `[{"command": "jfrog", "argv": ["rt", "upload", "--generate-bash-completion"], "hack": "1", "exit_status": 23}]` | `True` | **PASS** |

The fixture sources the actual plugin in Zsh with temporary
`ZDOTDIR`, `HOME`, PATH, cache and working directory. Stub `jfrog`
and `jf` commands capture each argv item separately; no remote JFrog
service is contacted. The success case checks both command aliases,
registered completion functions, returned candidates and a quoted
path argument. The failure case verifies CLI status 23 and the
plugin's `_files` fallback. Each temporary root is checked as removed.

- Overall check result: **PASS**
