# R14-T007 Evidence — `plugins/zoxide`

## Tool Versions
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- `platform`: `macOS-27.2.1-arm64-arm-64bit-Mach-O`

## Native & Fixture Checks
- `zsh -n plugins/zoxide/zoxide.plugin.zsh` -> exit `0`

| Case | Kind | Expected result | Actual result | Stub argv calls | Status |
| --- | --- | --- | --- | --- | --- |
| `executes_documented_register_jump_and_pwd_example` | `ordinary_success` | `exit 0; PWD=/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-8g8uytb5/local home/Projects/Demo Project` | `exit 0; PWD=/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-8g8uytb5/local home/Projects/Demo Project` | `[["zoxide", "init", "--cmd", "z", "zsh"], ["mkdir", "-p", "/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-8g8uytb5/local home/Projects/Demo Project"], ["zoxide", "add", "/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-8g8uytb5/local home/Projects/Demo Project"], ["zoxide", "query", "--", "demo"]]` | **PASS** |
| `unknown_query_fails_without_changing_directory` | `documented_failure_edge` | `example exit 0; unknown query exit 1; PWD unchanged` | `example exit 0; unknown query exit 1; PWD=/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-yigh5x2w/local home/Projects/Demo Project` | `[["zoxide", "init", "--cmd", "z", "zsh"], ["mkdir", "-p", "/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-yigh5x2w/local home/Projects/Demo Project"], ["zoxide", "add", "/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-example-yigh5x2w/local home/Projects/Demo Project"], ["zoxide", "query", "--", "demo"], ["zoxide", "query", "--", "no-such-location"]]` | **PASS** |
| `missing_zoxide_emits_install_guidance_without_state_changes` | `missing_dependency_edge` | `exit 0; PWD=/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-missing-p5ao8a1b/work` | `exit 0; PWD=/var/folders/7f/4s4rmb3x05bgyzc4wxn8k53r0000gn/T/zoxide-missing-p5ao8a1b/work` | `[]` | **PASS** |

The complete README code block is extracted and executed verbatim
after loading the actual plugin. The temporary `mkdir` and `zoxide`
stubs record argv as individual JSON array entries; no real zoxide
installation is invoked. The success case verifies the printed path
and changed `PWD`; edge cases verify that an unknown query leaves `PWD`
unchanged and that missing zoxide emits the documented install message.
All fixture files, HOME, ZDOTDIR, cache, database, and working
directories are temporary.

- Overall check result: **PASS**
