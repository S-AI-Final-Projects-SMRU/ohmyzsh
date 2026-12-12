# JFrog CLI

This plugin provides completion for [JFrog CLI](https://github.com/jfrog/jfrog-cli).

JFrog CLI provides a simple interface that automates access to [Artifactory](https://jfrog.com/artifactory), [Xray](https://jfrog.com/xray), [Bintray](https://jfrog.com/bintray) and [Mission Control](https://jfrog.com/mission-control) through their respective REST APIs.

To use it, add `jfrog` to the plugins array in your zshrc file:

```zsh
plugins=(... jfrog)
```

Install JFrog CLI and make its `jfrog` command available on your `PATH` to use
completion. The plugin also registers the `jf` command name. During completion,
it asks the local CLI for candidates with `--generate-bash-completion`; loading
the plugin does not require connecting to Artifactory, Xray, or another remote
service. If the CLI returns no candidates while completing a non-option word,
the plugin falls back to file completion.
