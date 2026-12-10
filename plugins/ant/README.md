# Ant

This plugin provides completion for [Ant](https://ant.apache.org/).

To use it, add `ant` to the plugins array in your zshrc file:

```zsh
plugins=(... ant)
```

It caches ant targets in a file named `.ant_targets`, you might want to add that to
your `.gitignore` file.

The plugin sets `ANT_ARGS` to enable colored output only when `ANT_ARGS` is unset
or empty, so an existing custom value is preserved. Completion refreshes
`.ant_targets` when `build.xml` is newer; if `ant -p` fails, the existing target
cache is left unchanged.
