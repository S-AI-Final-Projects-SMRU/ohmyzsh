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
PLUGIN = ROOT / "plugins/jfrog/jfrog.plugin.zsh"
ZSH = shutil.which("zsh")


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
    return [
        item.decode()
        for item in path.read_bytes().split(b"\0")
        if item
    ]


def json_log(path):
    if not path.exists():
        return []
    return [
        json.loads(line)
        for line in path.read_text().splitlines()
        if line
    ]


def write_jfrog_stub(bin_dir, command_log):
    script = f"""#!{sys.executable}
import json
import os
import pathlib
import sys

command = pathlib.Path(sys.argv[0]).name
argv = sys.argv[1:]
status = int(os.environ.get("JFROG_STUB_EXIT", "0"))
with open({str(command_log)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps({{"command": command, "argv": argv,
                          "hack": os.environ.get("_CLI_ZSH_AUTOCOMPLETE_HACK"),
                          "exit_status": status}}) + "\\n")
if status == 0 and argv and argv[-1] == "--generate-bash-completion":
    print("upload target")
    print("deploy target")
sys.exit(status)
"""
    for name in ("jfrog", "jf"):
        stub = bin_dir / name
        stub.write_text(script)
        stub.chmod(0o755)


def run_fixture(case_name, stub_exit, invocation):
    temp = tempfile.TemporaryDirectory(prefix="jfrog-check-")
    temp_path = Path(temp.name)
    home = temp_path / "home"
    zdotdir = temp_path / "zdotdir"
    work = temp_path / "working directory"
    bin_dir = temp_path / "bin"
    cache = temp_path / "cache"
    for directory in (home, zdotdir, work, bin_dir, cache):
        directory.mkdir()
    (work / "keep.txt").write_text("unchanged\n")

    command_log = temp_path / "command.jsonl"
    compdef_log = temp_path / "compdef.bin"
    candidate_log = temp_path / "candidates.bin"
    files_log = temp_path / "files.bin"
    write_jfrog_stub(bin_dir, command_log)
    files_before = snapshot_files(work)

    shell_script = r'''
cd "$TEST_WORK"
export ZSH="$TEST_ZSH"
export ZSH_CACHE_DIR="$TEST_CACHE"
export UNRELATED_VAR=keep
typeset -gA compstate
compstate[nmatches]=0
compdef() { builtin printf '%s\0' "$@" >> "$COMPDEF_LOG" }
_describe() {
  local -i match_count=0
  local candidate
  builtin printf '%s\0' "$1" >> "$DESCRIBE_LABEL_LOG"
  builtin printf '%s\0' "${opts[@]}" >> "$CANDIDATE_LOG"
  for candidate in "${opts[@]}"; do
    [[ -n "$candidate" ]] && (( match_count++ ))
  done
  compstate[nmatches]=$match_count
}
_files() {
  builtin printf 'called\0' >> "$FILES_LOG"
}
source "$ZSH/plugins/jfrog/jfrog.plugin.zsh"
'''
    if invocation == "aliases":
        shell_script += r'''
words=(jfrog rt upload "folder with space" "")
CURRENT=5
_jfrog
first_status=$?
print -r -- "__FIRST_STATUS__${first_status}"
words=(jf rt upload "folder with space" "")
CURRENT=5
compstate[nmatches]=0
_jfrog
second_status=$?
print -r -- "__SECOND_STATUS__${second_status}"
'''
    else:
        shell_script += r'''
words=(jfrog rt upload prefix)
CURRENT=4
_jfrog
completion_status=$?
print -r -- "__COMPLETION_STATUS__${completion_status}"
'''

    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "ZDOTDIR": str(zdotdir),
            "PATH": str(bin_dir),
            "TEST_ZSH": str(ROOT),
            "TEST_WORK": str(work),
            "TEST_CACHE": str(cache),
            "COMMAND_LOG": str(command_log),
            "COMPDEF_LOG": str(compdef_log),
            "CANDIDATE_LOG": str(candidate_log),
            "DESCRIBE_LABEL_LOG": str(temp_path / "describe-label.bin"),
            "FILES_LOG": str(files_log),
            "JFROG_STUB_EXIT": str(stub_exit),
            "UNRELATED_VAR": "keep",
        }
    )
    env.pop("_CLI_ZSH_AUTOCOMPLETE_HACK", None)
    proc = run([ZSH, "-dfc", shell_script], env=env, cwd=work)

    commands = json_log(command_log)
    compdefs = [
        nul_log(compdef_log)[index : index + 2]
        for index in range(0, len(nul_log(compdef_log)), 2)
    ]
    candidates = nul_log(candidate_log)
    files_calls = nul_log(files_log)
    labels = nul_log(temp_path / "describe-label.bin")
    statuses = {}
    for line in proc.stdout.splitlines():
        if line.startswith("__") and "__" in line[2:]:
            key, value = line.split("__", 2)[1:]
            statuses[key] = int(value)
    files_after = snapshot_files(work)

    expected_compdefs = [["_jfrog", "jfrog"], ["_jfrog", "jf"]]
    if invocation == "aliases":
        expected_calls = [
            {
                "command": name,
                "argv": [
                    "rt",
                    "upload",
                    "folder with space",
                    "--generate-bash-completion",
                ],
                "hack": "1",
                "exit_status": 0,
            }
            for name in ("jfrog", "jf")
        ]
        expected_candidates = [
            "upload target",
            "deploy target",
            "upload target",
            "deploy target",
        ]
        passed = (
            proc.returncode == 0
            and statuses == {"FIRST_STATUS": 0, "SECOND_STATUS": 0}
            and commands == expected_calls
            and compdefs == expected_compdefs
            and candidates == expected_candidates
            and labels == ["values", "values"]
            and files_calls == []
            and files_before == files_after
        )
    else:
        expected_calls = [
            {
                "command": "jfrog",
                "argv": ["rt", "upload", "--generate-bash-completion"],
                "hack": "1",
                "exit_status": stub_exit,
            }
        ]
        expected_candidates = []
        passed = (
            proc.returncode == 0
            and statuses == {"COMPLETION_STATUS": 0}
            and commands == expected_calls
            and compdefs == expected_compdefs
            and candidates == expected_candidates
            and labels == ["values"]
            and files_calls == ["called"]
            and files_before == files_after
        )

    temp.cleanup()
    cleanup_confirmed = not temp_path.exists()
    passed = passed and cleanup_confirmed
    return {
        "name": case_name,
        "kind": "ordinary_success" if invocation == "aliases" else "command_failure_edge",
        "passed": passed,
        "input": {
            "stub_exit_status": stub_exit,
            "invocation": invocation,
            "working_directory": str(work),
            "completion_words": (
                ["jfrog", "rt", "upload", "folder with space", ""]
                if invocation == "aliases"
                else ["jfrog", "rt", "upload", "prefix"]
            ),
            "files_before": files_before,
        },
        "expected": {
            "process_exit_status": 0,
            "command_calls": expected_calls,
            "compdefs": expected_compdefs,
            "candidates": expected_candidates,
            "fallback_files_calls": [] if invocation == "aliases" else ["called"],
            "files_after": files_before,
            "temporary_root_removed": True,
        },
        "actual": {
            "process_exit_status": proc.returncode,
            "completion_statuses": statuses,
            "command_calls": commands,
            "compdefs": compdefs,
            "candidates": candidates,
            "describe_labels": labels,
            "fallback_files_calls": files_calls,
            "files_before": files_before,
            "files_after": files_after,
            "temporary_root_removed": cleanup_confirmed,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        },
    }


def main():
    native = run(["zsh", "-n", str(PLUGIN)])
    cases = [
        run_fixture(
            "both_command_names_generate_candidates_with_exact_argv",
            stub_exit=0,
            invocation="aliases",
        ),
        run_fixture(
            "jfrog_cli_failure_falls_back_to_file_completion",
            stub_exit=23,
            invocation="failure",
        ),
    ]
    case_count_valid = len(cases) >= 2
    report = {
        "tool_versions": {
            "zsh": run(["zsh", "--version"]).stdout.strip(),
            "python3": sys.version,
            "platform": platform.platform(),
        },
        "native_check": {
            "command": "zsh -n plugins/jfrog/jfrog.plugin.zsh",
            "exit_status": native.returncode,
            "stdout": native.stdout,
            "stderr": native.stderr,
        },
        "cases": cases,
        "case_count_valid": case_count_valid,
        "overall_pass": native.returncode == 0 and case_count_valid and all(
            case["passed"] for case in cases
        ),
    }
    (EVIDENCE / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# R14-T009 Evidence — `plugins/jfrog`",
        "",
        "## Tool Versions",
        f"- `zsh`: `{report['tool_versions']['zsh']}`",
        f"- `python3`: `{platform.python_version()}`",
        f"- `platform`: `{report['tool_versions']['platform']}`",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/jfrog/jfrog.plugin.zsh` -> exit `{native.returncode}`",
        "",
        "| Case | Kind | Expected status | Actual status | JFrog stub argv | Cleanup | Result |",
        "| --- | --- | ---: | ---: | --- | --- | --- |",
    ]
    for case in cases:
        actual = case["actual"]
        statuses = actual["command_calls"]
        stub_statuses = [call["exit_status"] for call in statuses]
        lines.append(
            f"| `{case['name']}` | `{case['kind']}` | "
            f"`{case['input']['stub_exit_status']}` | "
            f"`{stub_statuses}` | `{json.dumps(statuses)}` | "
            f"`{actual['temporary_root_removed']}` | "
            f"{'**PASS**' if case['passed'] else '**FAIL**'} |"
        )
    lines.extend(
        [
            "",
            "The fixture sources the actual plugin in Zsh with temporary",
            "`ZDOTDIR`, `HOME`, PATH, cache and working directory. Stub `jfrog`",
            "and `jf` commands capture each argv item separately; no remote JFrog",
            "service is contacted. The success case checks both command aliases,",
            "registered completion functions, returned candidates and a quoted",
            "path argument. The failure case verifies CLI status 23 and the",
            "plugin's `_files` fallback. Each temporary root is checked as removed.",
            "",
            "- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE / "evidence.md").write_text("\n".join(lines) + "\n")

    for case in cases:
        print(
            f"{case['name']}: {'PASS' if case['passed'] else 'FAIL'} "
            f"(stub_status={case['input']['stub_exit_status']}, "
            f"argv={json.dumps(case['actual']['command_calls'])}, "
            f"cleanup={case['actual']['temporary_root_removed']})"
        )
    print(
        f"native: {'PASS' if native.returncode == 0 else 'FAIL'} "
        f"(exit={native.returncode})"
    )
    print(f"overall: {'PASS' if report['overall_pass'] else 'FAIL'}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
