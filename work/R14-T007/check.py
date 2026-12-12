#!/usr/bin/env python3

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = Path(__file__).resolve().parent
README = ROOT / "plugins/zoxide/README.md"
PLUGIN = ROOT / "plugins/zoxide/zoxide.plugin.zsh"
ZSH = shutil.which("zsh")
EXAMPLE_HEADING = "## Complete example"


def run(command, *, env=None, cwd=ROOT):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def read_documented_example():
    readme = README.read_text()
    if readme.count(EXAMPLE_HEADING) != 1:
        raise AssertionError("README must contain exactly one complete example section")
    section = readme.split(EXAMPLE_HEADING, 1)[1]
    match = re.search(r"```zsh\s*\n(.*?)\n```", section, re.DOTALL)
    if match is None:
        raise AssertionError("complete example must contain one executable zsh block")
    commands = [
        line
        for line in match.group(1).splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    expected_commands = [
        'mkdir -p "$HOME/Projects/Demo Project"',
        'zoxide add "$HOME/Projects/Demo Project"',
        "z demo",
        "pwd",
    ]
    if commands != expected_commands:
        raise AssertionError(
            f"documented command sequence changed: expected {expected_commands!r}, "
            f"got {commands!r}"
        )
    return "\n".join(commands)


def snapshot_files(directory):
    result = {}
    if directory.exists():
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                result[str(path.relative_to(directory))] = path.read_text(
                    errors="replace"
                )
    return result


def write_mkdir_stub(bin_dir, command_log):
    stub = bin_dir / "mkdir"
    stub.write_text(
        f"""#!{sys.executable}
import json
import pathlib
import sys

args = sys.argv[1:]
with open({str(command_log)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps(["mkdir", *args]) + "\\n")
if len(args) != 2 or args[0] != "-p":
    sys.exit(2)
pathlib.Path(args[1]).mkdir(parents=True, exist_ok=True)
"""
    )
    stub.chmod(0o755)


def write_zoxide_stub(bin_dir, command_log):
    stub = bin_dir / "zoxide"
    stub.write_text(
        f"""#!{sys.executable}
import json
import os
import pathlib
import sys

args = sys.argv[1:]
with open({str(command_log)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps(["zoxide", *args]) + "\\n")

if args == ["init", "--cmd", "z", "zsh"]:
    sys.stdout.write('''function z() {{
  local result
  result="$(zoxide query -- "$@")" || return
  builtin cd -- "$result"
}}
''')
elif len(args) == 2 and args[0] == "add":
    pathlib.Path(os.environ["ZOXIDE_FIXTURE_DB"]).write_text(args[1] + "\\n")
elif len(args) == 3 and args[:2] == ["query", "--"]:
    database = pathlib.Path(os.environ["ZOXIDE_FIXTURE_DB"])
    if not database.exists():
        sys.exit(1)
    target = database.read_text().strip()
    if args[2].lower() not in pathlib.Path(target).name.lower():
        sys.exit(1)
    print(target)
else:
    sys.exit(2)
"""
    )
    stub.chmod(0o755)


def run_example_case(name, test_unknown_query):
    example_commands = read_documented_example()
    with tempfile.TemporaryDirectory(prefix="zoxide-example-") as temp_name:
        temp = Path(temp_name)
        home = temp / "local home"
        zdotdir = temp / "zdotdir"
        work = temp / "work dir"
        bin_dir = temp / "bin"
        cache = temp / "cache"
        for directory in (home, zdotdir, work, bin_dir, cache):
            directory.mkdir()

        (work / "keep.txt").write_text("unchanged\n")
        command_log = temp / "commands.jsonl"
        database = temp / "zoxide-db"
        write_mkdir_stub(bin_dir, command_log)
        write_zoxide_stub(bin_dir, command_log)

        target = home / "Projects" / "Demo Project"
        files_before = snapshot_files(work)
        shell_script = f'''
cd "$TEST_WORK"
export ZSH="$TEST_ZSH"
export ZSH_CACHE_DIR="$TEST_CACHE"
export UNRELATED_VAR=keep
source "$ZSH/plugins/zoxide/zoxide.plugin.zsh"
{example_commands}
example_status=$?
print -r -- "__EXAMPLE_STATUS__${{example_status}}"
print -r -- "__EXAMPLE_PWD__${{PWD}}"
'''
        if test_unknown_query:
            shell_script += r'''
before_unknown="$PWD"
z no-such-location
unknown_status=$?
print -r -- "__UNKNOWN_STATUS__${unknown_status}"
print -r -- "__UNKNOWN_PWD__${PWD}"
print -r -- "__UNKNOWN_BEFORE__${before_unknown}"
'''

        env = os.environ.copy()
        env.update(
            {
                "HOME": str(home),
                "ZDOTDIR": str(zdotdir),
                "PATH": str(bin_dir),
                "ZSH": str(ROOT),
                "TEST_ZSH": str(ROOT),
                "TEST_WORK": str(work),
                "TEST_CACHE": str(cache),
                "ZOXIDE_FIXTURE_DB": str(database),
                "UNRELATED_VAR": "keep",
            }
        )
        env.pop("ZOXIDE_CMD_OVERRIDE", None)
        proc = run([ZSH, "-dfc", shell_script], env=env, cwd=work)

        commands = [
            json.loads(line)
            for line in command_log.read_text().splitlines()
            if line
        ]
        markers = {}
        output_lines = []
        for line in proc.stdout.splitlines():
            if line.startswith("__") and "__" in line[2:]:
                key, value = line.split("__", 2)[1:]
                markers[key] = value
            else:
                output_lines.append(line)
        files_after = snapshot_files(work)
        database_after = database.read_text() if database.exists() else None
        expected_commands = [
            ["zoxide", "init", "--cmd", "z", "zsh"],
            ["mkdir", "-p", str(target)],
            ["zoxide", "add", str(target)],
            ["zoxide", "query", "--", "demo"],
        ]
        if test_unknown_query:
            expected_commands.append(
                ["zoxide", "query", "--", "no-such-location"]
            )
        expected_output = [str(target)]
        expected_unknown_status = "1" if test_unknown_query else None
        passed = (
            proc.returncode == 0
            and markers.get("EXAMPLE_STATUS") == "0"
            and markers.get("EXAMPLE_PWD") == str(target)
            and output_lines == expected_output
            and commands == expected_commands
            and target.is_dir()
            and files_before == files_after
            and database_after == f"{target}\n"
            and (
                not test_unknown_query
                or (
                    markers.get("UNKNOWN_STATUS") == expected_unknown_status
                    and markers.get("UNKNOWN_PWD") == str(target)
                    and markers.get("UNKNOWN_BEFORE") == str(target)
                )
            )
        )
        return {
            "name": name,
            "kind": (
                "documented_failure_edge" if test_unknown_query else "ordinary_success"
            ),
            "passed": passed,
            "input": {
                "documented_commands": example_commands.splitlines(),
                "test_unknown_query": test_unknown_query,
                "working_directory": str(work),
                "target_directory": str(target),
            },
            "expected": {
                "argv_calls": expected_commands,
                "stdout": expected_output,
                "example_exit_status": 0,
                "example_pwd": str(target),
                "files_before": files_before,
                "files_after": files_before,
                "database_before": None,
                "database_after": f"{target}\n",
                "unknown_query_exit_status": expected_unknown_status,
                "unknown_query_pwd_unchanged": str(target),
            },
            "actual": {
                "process_exit_status": proc.returncode,
                "argv_calls": commands,
                "stdout": output_lines,
                "example_exit_status": markers.get("EXAMPLE_STATUS"),
                "example_pwd": markers.get("EXAMPLE_PWD"),
                "unknown_query_exit_status": markers.get("UNKNOWN_STATUS"),
                "unknown_query_pwd": markers.get("UNKNOWN_PWD"),
                "unknown_query_pwd_before": markers.get("UNKNOWN_BEFORE"),
                "files_before": files_before,
                "files_after": files_after,
                "target_directory_exists": target.is_dir(),
                "database_before": None,
                "database_after": database_after,
                "stderr": proc.stderr,
            },
        }


def run_missing_zoxide_case():
    with tempfile.TemporaryDirectory(prefix="zoxide-missing-") as temp_name:
        temp = Path(temp_name)
        home = temp / "home"
        zdotdir = temp / "zdotdir"
        work = temp / "work"
        bin_dir = temp / "empty-bin"
        cache = temp / "cache"
        for directory in (home, zdotdir, work, bin_dir, cache):
            directory.mkdir()
        (work / "keep.txt").write_text("unchanged\n")
        before = snapshot_files(work)
        script = r'''
cd "$TEST_WORK"
export ZSH="$TEST_ZSH"
export ZSH_CACHE_DIR="$TEST_CACHE"
export UNRELATED_VAR=keep
source "$ZSH/plugins/zoxide/zoxide.plugin.zsh"
print -r -- "__PWD__${PWD}"
print -r -- "__Z_FUNCTION__${+functions[z]}"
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
                "UNRELATED_VAR": "keep",
            }
        )
        env.pop("ZOXIDE_CMD_OVERRIDE", None)
        proc = run([ZSH, "-dfc", script], env=env, cwd=work)
        files_after = snapshot_files(work)
        actual_lines = proc.stdout.splitlines()
        actual_pwd = next(
            (line[len("__PWD__") :] for line in actual_lines if line.startswith("__PWD__")),
            None,
        )
        actual_z_function = next(
            (
                line[len("__Z_FUNCTION__") :]
                for line in actual_lines
                if line.startswith("__Z_FUNCTION__")
            ),
            None,
        )
        expected_message = (
            "[oh-my-zsh] zoxide not found, please install it from "
            "https://github.com/ajeetdsouza/zoxide"
        )
        expected_pwd = str(work)
        passed = (
            proc.returncode == 0
            and proc.stdout.splitlines()
            == [
                expected_message,
                f"__PWD__{expected_pwd}",
                "__Z_FUNCTION__0",
            ]
            and files_after == before
            and snapshot_files(cache) == {}
        )
        return {
            "name": "missing_zoxide_emits_install_guidance_without_state_changes",
            "kind": "missing_dependency_edge",
            "passed": passed,
            "input": {
                "PATH": str(bin_dir),
                "working_directory": str(work),
            },
            "expected": {
                "argv_calls": [],
                "exit_status": 0,
                "stdout": [
                    expected_message,
                    f"__PWD__{expected_pwd}",
                    "__Z_FUNCTION__0",
                ],
                "files_before": before,
                "files_after": before,
                "cache_files": {},
                "PWD": expected_pwd,
            },
            "actual": {
                "process_exit_status": proc.returncode,
                "argv_calls": [],
                "stdout": actual_lines,
                "PWD": actual_pwd,
                "z_function_defined": actual_z_function == "1",
                "stderr": proc.stderr,
                "files_before": before,
                "files_after": files_after,
                "cache_files": snapshot_files(cache),
            },
        }


def main():
    native = run(["zsh", "-n", str(PLUGIN)])
    cases = [
        run_example_case(
            "executes_documented_register_jump_and_pwd_example",
            test_unknown_query=False,
        ),
        run_example_case(
            "unknown_query_fails_without_changing_directory",
            test_unknown_query=True,
        ),
        run_missing_zoxide_case(),
    ]
    case_count_valid = len(cases) >= 2
    report = {
        "tool_versions": {
            "zsh": run(["zsh", "--version"]).stdout.strip(),
            "python3": sys.version,
            "platform": platform.platform(),
        },
        "native_check": {
            "command": "zsh -n plugins/zoxide/zoxide.plugin.zsh",
            "exit_status": native.returncode,
            "stdout": native.stdout,
            "stderr": native.stderr,
        },
        "documented_example": {
            "heading": EXAMPLE_HEADING,
            "commands": read_documented_example().splitlines(),
        },
        "cases": cases,
        "case_count_valid": case_count_valid,
        "overall_pass": native.returncode == 0 and case_count_valid and all(
            case["passed"] for case in cases
        ),
    }
    (EVIDENCE / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    lines = [
        "# R14-T007 Evidence — `plugins/zoxide`",
        "",
        "## Tool Versions",
        f"- `zsh`: `{report['tool_versions']['zsh']}`",
        f"- `python3`: `{platform.python_version()}`",
        f"- `platform`: `{report['tool_versions']['platform']}`",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/zoxide/zoxide.plugin.zsh` -> exit `{native.returncode}`",
        "",
        "| Case | Kind | Expected result | Actual result | Stub argv calls | Status |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for case in cases:
        actual = case["actual"]
        if "example_exit_status" in case["expected"]:
            if case["kind"] == "documented_failure_edge":
                expected_result = (
                    f"example exit {case['expected']['example_exit_status']}; "
                    f"unknown query exit {case['expected']['unknown_query_exit_status']}; "
                    "PWD unchanged"
                )
                actual_result = (
                    f"example exit {actual['example_exit_status']}; "
                    f"unknown query exit {actual['unknown_query_exit_status']}; "
                    f"PWD={actual['unknown_query_pwd']}"
                )
            else:
                expected_result = (
                    f"exit {case['expected']['example_exit_status']}; "
                    f"PWD={case['expected']['example_pwd']}"
                )
                actual_result = (
                    f"exit {actual['example_exit_status']}; "
                    f"PWD={actual['example_pwd']}"
                )
        else:
            expected_result = (
                f"exit {case['expected']['exit_status']}; "
                f"PWD={case['expected']['PWD']}"
            )
            actual_result = (
                f"exit {actual['process_exit_status']}; PWD={actual['PWD']}"
            )
        lines.append(
            f"| `{case['name']}` | `{case['kind']}` | `{expected_result}` | "
            f"`{actual_result}` | `{json.dumps(actual['argv_calls'])}` | "
            f"{'**PASS**' if case['passed'] else '**FAIL**'} |"
        )
    lines.extend(
        [
            "",
            "The complete README code block is extracted and executed verbatim",
            "after loading the actual plugin. The temporary `mkdir` and `zoxide`",
            "stubs record argv as individual JSON array entries; no real zoxide",
            "installation is invoked. The success case verifies the printed path",
            "and changed `PWD`; edge cases verify that an unknown query leaves `PWD`",
            "unchanged and that missing zoxide emits the documented install message.",
            "All fixture files, HOME, ZDOTDIR, cache, database, and working",
            "directories are temporary.",
            "",
            "- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE / "evidence.md").write_text("\n".join(lines) + "\n")

    for case in cases:
        print(
            f"{case['name']}: {'PASS' if case['passed'] else 'FAIL'} "
            f"(exit={case['actual']['process_exit_status']}, "
            f"argv={json.dumps(case['actual']['argv_calls'])})"
        )
    print(
        f"native: {'PASS' if native.returncode == 0 else 'FAIL'} "
        f"(exit={native.returncode})"
    )
    print(f"overall: {'PASS' if report['overall_pass'] else 'FAIL'}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
