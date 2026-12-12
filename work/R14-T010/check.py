#!/usr/bin/env python3

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(__file__).resolve().parent
PLUGIN = ROOT / "plugins/tldr/tldr.plugin.zsh"
ZSH = shutil.which("zsh")
ORIGINAL_GUARD = '[[ "$BUFFER" = tldr\\ * ]] && return'
MUTATED_GUARD = '[[ "$BUFFER" != tldr\\ * ]] && return'


def run(command, *, env=None, cwd=ROOT):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def snapshot_files(directory):
    result = {}
    if directory.exists():
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                result[str(path.relative_to(directory))] = path.read_text(
                    errors="replace"
                )
    return result


def nul_log(path):
    if not path.exists():
        return []
    return [item.decode() for item in path.read_bytes().split(b"\0") if item]


def nul_calls(path):
    values = nul_log(path)
    calls = []
    index = 0
    while index < len(values):
        argument_count = int(values[index])
        index += 1
        calls.append(values[index : index + argument_count])
        index += argument_count
    return calls


def json_log(path):
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line
    ]


def write_tldr_stub(path, command_log):
    path.write_text(
        f"""#!{sys.executable}
import json
import sys

with open({str(command_log)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"argv": sys.argv[1:], "exit_status": 0}}) + "\\n")
"""
    )
    path.chmod(0o755)


def run_widget(plugin_path, name, buffer, history_buffer=""):
    temp = tempfile.TemporaryDirectory(prefix="tldr-widget-")
    temp_root = Path(temp.name)
    home = temp_root / "local home"
    zdotdir = temp_root / "zdotdir"
    work = temp_root / "working directory"
    bin_dir = temp_root / "bin"
    cache = temp_root / "cache"
    for directory in (home, zdotdir, work, bin_dir, cache):
        directory.mkdir()

    (work / "keep.txt").write_text("unchanged\n")
    command_log = temp_root / "tldr-argv.jsonl"
    zle_log = temp_root / "zle-argv.bin"
    bindkey_log = temp_root / "bindkey-argv.bin"
    write_tldr_stub(bin_dir / "tldr", command_log)
    files_before = snapshot_files(work)
    shell_script = r'''
cd "$TEST_WORK"
export ZSH="$TEST_ZSH"
export ZSH_CACHE_DIR="$TEST_CACHE"
export UNRELATED_VAR=keep
zle() {
  builtin printf '%s\0' "$#" "$@" >> "$ZLE_LOG"
  if [[ "$1" == up-history ]]; then
    BUFFER="$HISTORY_BUFFER"
  fi
}
bindkey() { builtin printf '%s\0' "$@" >> "$BINDKEY_LOG" }
source "$PLUGIN_PATH"
BUFFER="$BUFFER_INPUT"
before_buffer="$BUFFER"
tldr-command-line
widget_status=$?
after_buffer="$BUFFER"
execution_status=not-run
if [[ "$BUFFER" == tldr\ * ]]; then
  eval "$BUFFER"
  execution_status=$?
fi
print -r -- "__BEFORE__${before_buffer}"
print -r -- "__BUFFER__${after_buffer}"
print -r -- "__WIDGET_STATUS__${widget_status}"
print -r -- "__EXECUTION_STATUS__${execution_status}"
print -r -- "__STATE__${HOME}|${ZDOTDIR}|${PWD}|${PATH}|${UNRELATED_VAR}"
'''
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "ZDOTDIR": str(zdotdir),
            "PATH": str(bin_dir),
            "TEST_ZSH": str(ROOT),
            "TEST_CACHE": str(cache),
            "TEST_WORK": str(work),
            "PLUGIN_PATH": str(plugin_path),
            "BUFFER_INPUT": buffer,
            "HISTORY_BUFFER": history_buffer,
            "ZLE_LOG": str(zle_log),
            "BINDKEY_LOG": str(bindkey_log),
            "UNRELATED_VAR": "keep",
        }
    )
    proc = run([ZSH, "-dfc", shell_script], env=env, cwd=work)

    markers = {}
    for line in proc.stdout.splitlines():
        if line.startswith("__") and "__" in line[2:]:
            key, value = line.split("__", 2)[1:]
            markers[key] = value
    zle_calls = nul_calls(zle_log)
    bindkey_calls = [
        nul_log(bindkey_log)[index : index + 2]
        for index in range(0, len(nul_log(bindkey_log)), 2)
    ]
    tldr_calls = json_log(command_log)
    files_after = snapshot_files(work)
    expected_state = {
        "HOME": str(home),
        "ZDOTDIR": str(zdotdir),
        "PWD": str(work),
        "PATH": str(bin_dir),
        "UNRELATED_VAR": "keep",
    }
    state_after = markers.get("STATE", "").split("|")
    actual_state = dict(zip(expected_state, state_after))
    expected_buffer = (
        "tldr git"
        if name != "leaves_existing_tldr_line_unchanged"
        else buffer
    )
    expected_zle_calls = [["-N", "tldr-command-line"]]
    if name == "uses_history_when_buffer_is_empty":
        expected_zle_calls.append(["up-history"])
    if name != "leaves_existing_tldr_line_unchanged":
        expected_zle_calls.append(["end-of-line"])
    expected_tldr_calls = (
        [{"argv": ["git"], "exit_status": 0}]
        if expected_buffer.startswith("tldr ")
        else []
    )
    if expected_buffer.startswith("tldr "):
        expected_state["PWD"] = str(work)

    passed = (
        proc.returncode == 0
        and markers.get("BUFFER") == expected_buffer
        and markers.get("WIDGET_STATUS") == "0"
        and markers.get("EXECUTION_STATUS") == "0"
        and actual_state == expected_state
        and zle_calls == expected_zle_calls
        and bindkey_calls == [["\\etldr", "tldr-command-line"]]
        and tldr_calls == expected_tldr_calls
        and files_before == files_after
    )

    result = {
        "name": name,
        "passed": passed,
        "input": {
            "BUFFER": buffer,
            "history_buffer": history_buffer,
            "working_directory": str(work),
        },
        "expected": {
            "BUFFER": expected_buffer,
            "widget_exit_status": 0,
            "tldr_argv": expected_tldr_calls,
            "zle_calls": expected_zle_calls,
            "bindkey_calls": [["\\etldr", "tldr-command-line"]],
            "files_before": files_before,
            "files_after": files_before,
            "shell_state_after": expected_state,
        },
        "actual": {
            "process_exit_status": proc.returncode,
            "BUFFER": markers.get("BUFFER"),
            "widget_exit_status": markers.get("WIDGET_STATUS"),
            "execution_exit_status": markers.get("EXECUTION_STATUS"),
            "tldr_argv": tldr_calls,
            "zle_calls": zle_calls,
            "bindkey_calls": bindkey_calls,
            "files_before": files_before,
            "files_after": files_after,
            "shell_state_after": actual_state,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        },
    }
    temp.cleanup()
    result["actual"]["temporary_root_removed"] = not temp_root.exists()
    result["passed"] = result["passed"] and not temp_root.exists()
    return result


def main():
    native = run(["zsh", "-n", str(PLUGIN)])
    original = PLUGIN.read_text()
    if original.count(ORIGINAL_GUARD) != 1:
        raise AssertionError("expected exactly one target guard to mutate")

    cases = [
        run_widget(
            PLUGIN,
            "transforms_command_line_to_tldr_lookup",
            "git status --short",
        ),
        run_widget(
            PLUGIN,
            "leaves_existing_tldr_line_unchanged",
            "tldr git",
        ),
        run_widget(
            PLUGIN,
            "uses_history_when_buffer_is_empty",
            "",
            history_buffer="git status --short",
        ),
    ]
    case_count_valid = len(cases) >= 2

    mutant_root = tempfile.TemporaryDirectory(prefix="tldr-mutant-")
    mutant_path = Path(mutant_root.name) / "tldr.plugin.zsh"
    mutant_path.write_text(original.replace(ORIGINAL_GUARD, MUTATED_GUARD, 1))
    mutant = run_widget(
        mutant_path,
        "mutant_valid_input_should_fail",
        "git status --short",
    )
    mutant_root.cleanup()
    mutation_rejected = (
        not mutant["passed"]
        and mutant["actual"]["BUFFER"] == "git status --short"
        and mutant["actual"]["tldr_argv"] == []
        and not Path(mutant_root.name).exists()
    )
    mutant["name"] = "inverted_already_tldr_guard_is_rejected_by_valid_command"
    mutant["kind"] = "temporary_mutation_rejection"
    mutant["passed"] = mutation_rejected
    mutant["actual"]["mutant_temporary_root_removed"] = not Path(mutant_root.name).exists()

    all_cases = [*cases, mutant]
    report = {
        "tool_versions": {
            "zsh": run(["zsh", "--version"]).stdout.strip(),
            "python3": sys.version,
            "platform": platform.platform(),
        },
        "native_check": {
            "command": "zsh -n plugins/tldr/tldr.plugin.zsh",
            "exit_status": native.returncode,
            "stdout": native.stdout,
            "stderr": native.stderr,
        },
        "mutation": {
            "original_condition": ORIGINAL_GUARD,
            "mutated_condition": MUTATED_GUARD,
            "mutation_written_only_to_temporary_directory": True,
            "mutant_fixture": mutant,
            "rejected_by_valid_input": mutation_rejected,
        },
        "cases": all_cases,
        "case_count_valid": case_count_valid,
        "overall_pass": (
            native.returncode == 0
            and case_count_valid
            and all(case["passed"] for case in all_cases)
        ),
    }
    (EVIDENCE / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# R14-T010 Evidence — `plugins/tldr`",
        "",
        "## Tool Versions",
        f"- `zsh`: `{report['tool_versions']['zsh']}`",
        f"- `python3`: `{platform.python_version()}`",
        f"- `platform`: `{report['tool_versions']['platform']}`",
        "",
        "## Native & Regression Checks",
        f"- `zsh -n plugins/tldr/tldr.plugin.zsh` -> exit `{native.returncode}`",
        "",
        "| Case | Input | Expected `BUFFER` | Actual `BUFFER` | ZLE calls | tldr argv | Status |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for case in all_cases:
        actual = case["actual"]
        lines.append(
            f"| `{case['name']}` | `{case['input']['BUFFER']}` | "
            f"`{case['expected']['BUFFER']}` | `{actual['BUFFER']}` | "
            f"`{json.dumps(actual['zle_calls'])}` | "
            f"`{json.dumps(actual['tldr_argv'])}` | "
            f"{'**PASS**' if case['passed'] else '**FAIL**'} |"
        )
    lines.extend(
        [
            "",
            "A temporary one-condition mutant inverted the guard for lines that",
            "already start with `tldr `. The valid input `git status --short`",
            "rejects it: the mutant leaves the buffer unchanged instead of",
            "producing `tldr git`. The mutant is created and removed in a temporary",
            "directory; it is not part of the repository change.",
            "",
            "All widget cases use temporary HOME, ZDOTDIR, PATH and working",
            "directories plus a stub `tldr` executable. No real tldr pages or",
            "services are accessed; each test fixture checks its state and cleanup.",
            "",
            "- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE / "evidence.md").write_text("\n".join(lines) + "\n")

    for case in all_cases:
        print(
            f"{case['name']}: {'PASS' if case['passed'] else 'FAIL'} "
            f"(BUFFER={case['actual']['BUFFER']!r}, "
            f"tldr_argv={json.dumps(case['actual']['tldr_argv'])})"
        )
    print(
        f"native: {'PASS' if native.returncode == 0 else 'FAIL'} "
        f"(exit={native.returncode})"
    )
    print(f"overall: {'PASS' if report['overall_pass'] else 'FAIL'}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
