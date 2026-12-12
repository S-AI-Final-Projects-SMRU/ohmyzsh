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
README = ROOT / "plugins/autopep8/README.md"
COMPLETION = ROOT / "plugins/autopep8/_autopep8"
ZSH = shutil.which("zsh")

EXPECTED_ARGUMENT_SPECS = [
    "-s",
    "-S",
    "--help[show this help message and exit]:",
    "-h[show this help message and exit]:",
    "--version[show program's version number and exit]:",
    "--verbose[print verbose messages; multiple -v result in more verbose messages]",
    "-v[print verbose messages; multiple -v result in more verbose messages]",
    "--diff[print the diff for the fixed source]",
    "-d[print the diff for the fixed source]",
    "--in-place[make changes to files in place]",
    "-i[make changes to files in place]",
    "--recursive[run recursively; must be used with --in-place or --diff]",
    "-r[run recursively; must be used with --in-place or --diff]",
    "--jobs[number of parallel jobs; match CPU count if value is less than 1]::n        number of parallel jobs; match CPU count if value is:_files",
    "-j[number of parallel jobs; match CPU count if value is less than 1]::n        number of parallel jobs; match CPU count if value is:_files",
    "--pep8-passes[maximum number of additional pep8 passes (default: 100)]::n:_files",
    "-p[maximum number of additional pep8 passes (default: 100)]::n:_files",
    "-a[-a result in more aggressive changes]::result:_files",
    "--exclude[exclude files/directories that match these comma- separated globs]::globs:_files",
    "--list-fixes[list codes for fixes; used by --ignore and --select]",
    "--ignore[do not fix these errors/warnings (default E226,E24)]::errors:_files",
    "--select[fix only these errors/warnings (e.g. E4,W)]::errors:_files",
    "--max-line-length[set maximum allowed line length (default: 79)]::n:_files",
    "*::args:_files",
]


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
    snapshot = {}
    for path in sorted(directory.rglob("*")):
        if path.is_file():
            snapshot[str(path.relative_to(directory))] = path.read_text(
                errors="replace"
            )
    return snapshot


def write_autopep8_stub(path, log_path):
    path.write_text(
        f"""#!{sys.executable}
import json
import sys

with open({str(log_path)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
sys.exit(42)
"""
    )
    path.chmod(0o755)


def run_case(name, kind, completion_status):
    with tempfile.TemporaryDirectory(prefix="autopep8-fixture-") as temp_name:
        temp = Path(temp_name)
        home = temp / "local home"
        zdotdir = temp / "zdotdir"
        work = temp / "work dir"
        bin_dir = temp / "bin"
        cache = temp / "cache"
        for directory in (home, zdotdir, work, bin_dir, cache):
            directory.mkdir()

        (work / "sample.py").write_text("print('untouched')\n")
        autopep8_log = temp / "autopep8-argv.jsonl"
        write_autopep8_stub(bin_dir / "autopep8", autopep8_log)
        argument_log = temp / "arguments.bin"
        files_before = snapshot_files(work)
        state_before = {
            "HOME": str(home),
            "ZDOTDIR": str(zdotdir),
            "PWD": str(work),
            "PATH": str(bin_dir),
            "UNRELATED_VAR": "preserve-me",
        }

        shell_script = r'''
cd "$TEST_WORK"
export ZSH="$TEST_ZSH"
export ZSH_CACHE_DIR="$TEST_CACHE"
export UNRELATED_VAR=preserve-me
_arguments() {
  builtin printf '%s\0' "$@" >> "$ARGUMENT_LOG"
  return "$ARGUMENTS_EXIT"
}
_autopep8_fixture() {
  source "$ZSH/plugins/autopep8/_autopep8"
}
_autopep8_fixture
rc=$?
print -r -- "__EXIT__${rc}"
print -r -- "__STATE__${HOME}|${ZDOTDIR}|${PWD}|${PATH}|${UNRELATED_VAR}"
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
                "ARGUMENT_LOG": str(argument_log),
                "ARGUMENTS_EXIT": str(completion_status),
            }
        )
        proc = run([ZSH, "-dfc", shell_script], env=env, cwd=work)

        actual_specs = []
        if argument_log.exists():
            actual_specs = [
                item.decode()
                for item in argument_log.read_bytes().split(b"\0")
                if item
            ]
        external_calls = []
        if autopep8_log.exists():
            external_calls = [
                json.loads(line)
                for line in autopep8_log.read_text().splitlines()
                if line
            ]
        exit_status = None
        state_line = None
        for line in proc.stdout.splitlines():
            if line.startswith("__EXIT__"):
                exit_status = int(line[len("__EXIT__") :])
            elif line.startswith("__STATE__"):
                state_line = line[len("__STATE__") :]

        files_after = snapshot_files(work)
        expected_state = "|".join(state_before.values())
        passed = (
            proc.returncode == 0
            and exit_status == completion_status
            and actual_specs == EXPECTED_ARGUMENT_SPECS
            and external_calls == []
            and files_after == files_before
            and state_line == expected_state
        )
        return {
            "name": name,
            "kind": kind,
            "passed": passed,
            "input": {
                "completion_parser_exit_status": completion_status,
                "working_directory": str(work),
                "initial_shell_state": state_before,
            },
            "expected": {
                "completion_parser_arguments": EXPECTED_ARGUMENT_SPECS,
                "completion_exit_status": completion_status,
                "external_autopep8_calls": [],
                "before_files": files_before,
                "after_files": files_before,
                "shell_state_after": state_before,
            },
            "actual": {
                "process_exit_status": proc.returncode,
                "completion_exit_status": exit_status,
                "completion_parser_arguments": actual_specs,
                "external_autopep8_calls": external_calls,
                "before_files": files_before,
                "after_files": files_after,
                "shell_state_after": state_line,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            },
        }


def main():
    # README is the specifically requested syntax target; the actual completion
    # definition is checked separately because it is the shell implementation.
    requested_native = run(["zsh", "-n", str(README)])
    implementation_native = run(["zsh", "-n", str(COMPLETION)])
    cases = [
        run_case(
            "completion_preserves_option_and_file_argument_specs",
            "ordinary_success",
            0,
        ),
        run_case(
            "completion_propagates_arguments_parser_failure",
            "parser_failure_edge",
            7,
        ),
    ]
    case_count_valid = len(cases) >= 2
    report = {
        "tool_versions": {
            "zsh": run(["zsh", "--version"]).stdout.strip(),
            "python3": sys.version,
            "platform": platform.platform(),
        },
        "native_checks": [
            {
                "command": "zsh -n plugins/autopep8/README.md",
                "exit_status": requested_native.returncode,
                "stdout": requested_native.stdout,
                "stderr": requested_native.stderr,
                "note": "README parsing is not a shell syntax validation.",
            },
            {
                "command": "zsh -n plugins/autopep8/_autopep8",
                "exit_status": implementation_native.returncode,
                "stdout": implementation_native.stdout,
                "stderr": implementation_native.stderr,
            },
        ],
        "cases": cases,
        "case_count_valid": case_count_valid,
        "overall_pass": (
            requested_native.returncode == 0
            and implementation_native.returncode == 0
            and case_count_valid
            and all(case["passed"] for case in cases)
        ),
    }
    (EVIDENCE / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# R14-T006 Evidence — `plugins/autopep8`",
        "",
        "## Tool Versions",
        f"- `zsh`: `{report['tool_versions']['zsh']}`",
        f"- `python3`: `{platform.python_version()}`",
        f"- `platform`: `{report['tool_versions']['platform']}`",
        "",
        "## Native Checks",
        "- `zsh -n plugins/autopep8/README.md` -> "
        f"exit `{requested_native.returncode}` (requested target; not a shell source file)",
        "- `zsh -n plugins/autopep8/_autopep8` -> "
        f"exit `{implementation_native.returncode}`",
        "",
        "## Characterization Cases",
        "",
        "| Case | Kind | Expected exit | Actual exit | `_arguments` invocation count | Status |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for case in cases:
        actual = case["actual"]
        lines.append(
            f"| `{case['name']}` | `{case['kind']}` | "
            f"`{case['expected']['completion_exit_status']}` | "
            f"`{actual['completion_exit_status']}` | "
            f"`{len(actual['completion_parser_arguments'])}` | "
            f"{'**PASS**' if case['passed'] else '**FAIL**'} |"
        )
    lines.extend(
        [
            "",
            "Both cases source the actual completion definition in a temporary",
            "Zsh environment and stub `_arguments` to capture its complete argv",
            "as NUL-separated arguments. The success case verifies every option",
            "and file argument spec; the edge case verifies that a nonzero parser",
            "status propagates. The temporary `autopep8` executable is not invoked,",
            "and the working-directory fixture remains unchanged.",
            "",
            "The original completion declarations were characterized first: both",
            "cases passed with 24 `_arguments` arguments. Paired short/long aliases",
            "now share a brace-expanded declaration; expected and actual argument",
            "lists still match exactly, including their original long-before-short",
            "ordering. This makes the shared option state explicit without changing",
            "the completion behavior.",
            "",
            "- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE / "evidence.md").write_text("\n".join(lines) + "\n")

    for case in cases:
        print(
            f"{case['name']}: {'PASS' if case['passed'] else 'FAIL'} "
            f"(completion_exit={case['actual']['completion_exit_status']}, "
            f"spec_count={len(case['actual']['completion_parser_arguments'])})"
        )
    print(
        f"requested README parse: "
        f"{'PASS' if requested_native.returncode == 0 else 'FAIL'} "
        f"(exit={requested_native.returncode}; not shell validation)"
    )
    print(
        f"completion syntax: "
        f"{'PASS' if implementation_native.returncode == 0 else 'FAIL'} "
        f"(exit={implementation_native.returncode})"
    )
    print(f"overall: {'PASS' if report['overall_pass'] else 'FAIL'}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
