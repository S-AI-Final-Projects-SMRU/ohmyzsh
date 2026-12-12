# R14-T005 Evidence — `plugins/asdf`

## Tool Versions
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- `platform`: `macOS-27.2.1-arm64-arm-64bit-Mach-O`

## Native & Fixture Checks
- `zsh -n plugins/asdf/asdf.plugin.zsh` -> exit `0`

| Case | Kind | Expected exit | Actual exit | Calls logged | Status |
| --- | --- | ---: | ---: | --- | --- |
| `missing_asdf_leaves_local_shell_and_files_unchanged` | `missing_dependency_edge` | `0` | `0` | `[]` | **PASS** |
| `asdf_initialization_sets_local_shims_and_caches_completion` | `ordinary_success` | `0` | `0` | `[["completion", "zsh"]]` | **PASS** |

The missing-dependency case uses an empty temporary PATH, verifies
that the plugin exits cleanly without setting `ASDF_DATA_DIR`,
changing PATH, invoking `asdf`, or touching unrelated files/cache.
The success case uses a stub `asdf` that logs each argument separately
and generates fixture completion output. Both cases use temporary
`HOME`, `ZDOTDIR`, cache and working directories; neither calls a real
asdf installation.

- Overall check result: **PASS**
