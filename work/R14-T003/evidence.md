# R14-T003 Evidence — `plugins/ant`

## Tool Versions & Git Context
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7 (v3.14.7:823f0323ee6, Aug  5 2026, 07:07:01) [Clang 21.0.0 (clang-2100.1.1.101)]`
- Branch: `R14-T003`

## Native & Fixture Checks
- `zsh -n plugins/ant/ant.plugin.zsh` -> exit `0`
- `zsh -n plugins/ant/_ant` -> exit `0`
- `zsh -n plugins/ant/tests/ant.test.zsh` -> exit `0`
- `zsh -df plugins/ant/tests/ant.test.zsh` -> exit `0` (`6 tests, 0 failures`)

## Isolated Contract Cases (Before/After Files & Shell State)
| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Compadd Candidates | Status |
| --- | --- | ---: | ---: | --- | --- | --- |
| `init_sets_default_ant_args_and_preserves_unrelated` | `ordinary_success` | `0` | `0` | `(none)` | `(none)` | **PASS** |
| `init_preserves_existing_ant_args` | `ordinary_success` | `0` | `0` | `(none)` | `(none)` | **PASS** |
| `completion_generates_ant_targets_and_preserves_unrelated` | `ordinary_success` | `0` | `0` | `ant ["-p"]` | `compile, test, package` | **PASS** |
| `completion_uses_cached_ant_targets_without_running_ant` | `ordinary_success` | `0` | `0` | `(none)` | `compile, test` | **PASS** |
| `missing_build_xml_skips_ant_and_creates_no_cache` | `empty_missing_state` | `0` | `0` | `(none)` | `(none)` | **PASS** |
| `failed_ant_p_preserves_existing_cache_and_exits_nonzero` | `empty_missing_state` | `1` | `1` | `ant ["-p"]` | `(none)` | **PASS** |

### Before/after state

| Case | Files before | Files after | Shell before | Shell after |
| --- | --- | --- | --- | --- |
| `init_sets_default_ant_args_and_preserves_unrelated` | `{"unrelated.txt": "keep\n"}` | `{"unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |
| `init_preserves_existing_ant_args` | `{"unrelated.txt": "keep\n"}` | `{"unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-quiet", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-quiet", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |
| `completion_generates_ant_targets_and_preserves_unrelated` | `{"build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{".ant_targets": "compile\ntest\npackage\n", "build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |
| `completion_uses_cached_ant_targets_without_running_ant` | `{".ant_targets": "compile\ntest\n", "build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{".ant_targets": "compile\ntest\n", "build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |
| `missing_build_xml_skips_ant_and_creates_no_cache` | `{"unrelated.txt": "keep\n"}` | `{"unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |
| `failed_ant_p_preserves_existing_cache_and_exits_nonzero` | `{".ant_targets": "old_target\n", "build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{".ant_targets": "old_target\n", "build.xml": "<project/>\n", "unrelated.txt": "keep\n"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "UNRELATED_VAR": "keep-unrelated"}` | `{"ANT_ARGS": "-logger org.apache.tools.ant.listener.AnsiColorLogger", "COMP_ANT": "_ant", "PATH_MATCH": "1", "PWD_MATCH": "1", "UNRELATED_VAR": "keep-unrelated"}` |

The JSON report records each case's separate argv, files and shell definitions before and after execution. In particular, completion creates `.ant_targets` from `ant -p` output while leaving `unrelated.txt` unchanged; when `ant -p` fails, the previous `.ant_targets` contents remain unchanged and the exit status is `1`.

- Tracked repository state unchanged during check run: `True`
- Overall check result: **PASS**
