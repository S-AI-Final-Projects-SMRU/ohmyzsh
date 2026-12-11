# Man plugin

This plugin adds a shortcut to insert man before the previous command.

To use it, add `man` to the plugins array in your zshrc file:

```zsh
plugins=(... man)
```
# Keyboard Shortcuts
| Shortcut                          | Description                                                            |
|-----------------------------------|------------------------------------------------------------------------|
| <kbd>Esc</kbd> + man              | add man before the previous command to see the manual for this command |

The plugin preserves shell-quoted command paths and arguments. For commands
with spaces, quote the command path (for example,
`'/opt/Tool Folder/bin/tool' --help`). Arguments containing wildcard characters
are kept as separate arguments and are not expanded against unrelated files.
