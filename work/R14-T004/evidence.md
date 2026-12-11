# R14-T004 Evidence — `plugins/man`

## Tool Versions & Git Context
- `zsh`: `zsh 5.9 (arm64-apple-darwin26.0)`
- `python3`: `3.14.7`
- Branch: `R14-T004`

## Native & Fixture Checks
- `zsh -n plugins/man/man.plugin.zsh` -> exit `0`

## Isolated Contract Cases

| Case | Kind | Expected Exit | Actual Exit | Calls Logged | Status |
| --- | --- | ---: | ---: | --- | --- |
| `preserves_quoted_path_and_wildcard_argument` | `ordinary_success` | `0` | `0` | `[["/tmp/Tool Folder/bin/tool-*wildcard"], ["/tmp/Tool Folder/bin/tool", "*wildcard"]]` | **PASS** |
| `missing_page_falls_back_to_command_path` | `documented_failure_edge` | `0` | `0` | `[["/tmp/Tool Folder/bin/tool-*wildcard"], ["/tmp/Tool Folder/bin/tool"]]` | **PASS** |

### Before/after state

Each fixture used a temporary `ZDOTDIR`, a temporary PATH, and a stub
`man` command. Unrelated files and shell variables were unchanged.

The successful case sends the path and wildcard as two exact argv entries:
`[<path with spaces>, <literal *wildcard>]`. The wildcard is not expanded
to the fixture's `alpha-wildcard.txt` or `beta-wildcard.txt` files.

The edge case makes the page lookup fail, then verifies the fallback keeps
the command path as one argument.

- Tracked repository state unchanged during check run: `true`
- Overall check result: **PASS**
