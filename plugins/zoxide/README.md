# zoxide plugin

Initializes [zoxide](https://github.com/ajeetdsouza/zoxide), a smarter cd
command for your terminal.

![Tutorial](https://raw.githubusercontent.com/ajeetdsouza/zoxide/97dc08347d9dbf5b5a4516b79e0ac27366b962ce/contrib/tutorial.webp)

To use it, add `zoxide` to the plugins array in your `.zshrc` file:

```zsh
plugins=(... zoxide)
```

## Overriding `z` Alias

You can set the `ZOXIDE_CMD_OVERRIDE`, which will be passed to the `--cmd` flag of `zoxide init`. This allows you to set your `z` command to a default of `cd`.

**Note:** you have to [install zoxide](https://github.com/ajeetdsouza/zoxide#step-1-install-zoxide) first.

## Complete example

After installing zoxide and enabling this plugin, create and register a
directory, jump to it by name, and verify the current directory:

```zsh
mkdir -p "$HOME/Projects/Demo Project"
zoxide add "$HOME/Projects/Demo Project"
z demo
pwd
```

For example, `pwd` prints:

```text
/home/alex/Projects/Demo Project
```

The path depends on your home directory. The `pwd` result verifies that `z`
changed the shell's current directory. If a query has no match, `z` returns a
nonzero status and leaves the current directory unchanged.
