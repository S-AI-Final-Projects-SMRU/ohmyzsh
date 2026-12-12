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
PLUGIN = ROOT / "plugins/asdf/asdf.plugin.zsh"
ZSH = shutil.which("zsh")


def command(args, *, env=None, cwd=ROOT):
    return subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def tree_snapshot(directory):
    snapshot = {}
    if directory.exists():
        for path in sorted(directory.rglob("*")):
            if path.is_file():
                snapshot[str(path.relative_to(directory))] = path.read_text(
                    errors="replace"
                )
    return snapshot


def case_missing_dependency():
    with tempfile.TemporaryDirectory(prefix="asdf-missing-") as temp_name:
        temp = Path(temp_name)
        home = temp / "home"
        zdotdir = temp / "zdotdir"
        work = temp / "work dir"
        bin_dir = temp / "empty-bin"
        cache = temp / "cache"
        for directory in (home, zdotdir, work, bin_dir, cache):
            directory.mkdir()
        (work / "keep.txt").write_text("unchanged\n")
        before_files = tree_snapshot(work)
        path_before = str(bin_dir)

        script = r'''
setopt prompt_subst
cd "$TEST_WORK"
path=("$TEST_BIN")
export PATH
export ZSH_CACHE_DIR="$TEST_CACHE"
export ZSH="$TEST_ZSH"
export UNRELATED_VAR=keep-unrelated
source "$ZSH/plugins/asdf/asdf.plugin.zsh"
print -r -- "__STATE__${(j:,:)${(q)ASDF_DATA_DIR-unset}}|${(j:,:)${(q)path}}|$PWD|$UNRELATED_VAR"
print -r -- "__HAS_ASDF__${+commands[asdf]}"
'''
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(home),
                "ZDOTDIR": str(zdotdir),
                "ZSH": str(ROOT),
                "TEST_ZSH": str(ROOT),
                "TEST_WORK": str(work),
                "TEST_BIN": str(bin_dir),
                "TEST_CACHE": str(cache),
                "PATH": path_before,
            }
        )
        proc = command([ZSH, "-dfc", script], env=env)
        state_line = next(
            (line[len("__STATE__") :] for line in proc.stdout.splitlines()
             if line.startswith("__STATE__")),
            None,
        )
        has_asdf = next(
            (line[len("__HAS_ASDF__") :] for line in proc.stdout.splitlines()
             if line.startswith("__HAS_ASDF__")),
            None,
        )
        after_files = tree_snapshot(work)
        cache_after = tree_snapshot(cache)
        passed = (
            proc.returncode == 0
            and has_asdf == "0"
            and state_line == f"unset|{path_before}|{work}|keep-unrelated"
            and before_files == after_files
            and cache_after == {}
        )
        return {
            "name": "missing_asdf_leaves_local_shell_and_files_unchanged",
            "kind": "missing_dependency_edge",
            "passed": passed,
            "input": {
                "PATH": path_before,
                "ASDF_DATA_DIR": "unset",
                "working_directory": str(work),
                "UNRELATED_VAR": "keep-unrelated",
            },
            "expected": {
                "process_exit_status": 0,
                "asdf_available": False,
                "before_files": before_files,
                "after_files": before_files,
                "cache_files": {},
                "state": {
                    "ASDF_DATA_DIR": None,
                    "PATH": path_before,
                    "PWD": str(work),
                    "UNRELATED_VAR": "keep-unrelated",
                },
            },
            "actual": {
                "process_exit_status": proc.returncode,
                "asdf_available": has_asdf == "1",
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "before_files": before_files,
                "after_files": after_files,
                "cache_files": cache_after,
                "state_line": state_line,
            },
        }


def write_asdf_stub(bin_dir, log_path):
    stub = bin_dir / "asdf"
    stub.write_text(
        f"""#!{sys.executable}
import json
import sys

argv = sys.argv[1:]
with open({str(log_path)!r}, "a", encoding="utf-8") as log:
    log.write(json.dumps(argv) + "\\n")
if argv == ["completion", "zsh"]:
    print("# fixture asdf completion")
    print("_asdf() {{ :; }}")
    sys.exit(0)
sys.exit(23)
"""
    )
    stub.chmod(0o755)


def case_successful_initialization():
    with tempfile.TemporaryDirectory(prefix="asdf-success-") as temp_name:
        temp = Path(temp_name)
        home = temp / "local home"
        zdotdir = temp / "zdotdir"
        work = temp / "work dir"
        bin_dir = temp / "bin"
        cache = temp / "local cache"
        for directory in (home, zdotdir, work, bin_dir, cache):
            directory.mkdir()
        (cache / "completions").mkdir()
        (work / "keep.txt").write_text("unchanged\n")

        asdf_data = home / ".asdf"
        shims = asdf_data / "shims"
        other_path = temp / "other path"
        shims.mkdir(parents=True)
        other_path.mkdir()
        log_path = temp / "asdf-argv.jsonl"
        write_asdf_stub(bin_dir, log_path)

        # Test that the plugin moves an existing shim entry to the front and deduplicates it.
        original_path = [
            str(bin_dir),
            str(other_path),
            str(shims),
            str(other_path),
            str(shims),
        ]
        before_files = tree_snapshot(work)
        before_cache = tree_snapshot(cache)
        script = r'''
cd "$TEST_WORK"
path=("$TEST_BIN" "$TEST_OTHER" "$TEST_SHIMS" "$TEST_OTHER" "$TEST_SHIMS")
export PATH
export ZSH_CACHE_DIR="$TEST_CACHE"
export ZSH="$TEST_ZSH"
export UNRELATED_VAR=keep-unrelated
source "$ZSH/plugins/asdf/asdf.plugin.zsh"
wait
print -r -- "__STATE__${ASDF_DATA_DIR}|${(j:,:)path}|$PWD|$UNRELATED_VAR"
print -r -- "__CACHE__${ZSH_CACHE_DIR}/completions/_asdf"
'''
        env = os.environ.copy()
        env.update(
            {
                "HOME": str(home),
                "ZDOTDIR": str(zdotdir),
                "ZSH": str(ROOT),
                "TEST_ZSH": str(ROOT),
                "TEST_WORK": str(work),
                "TEST_BIN": str(bin_dir),
                "TEST_OTHER": str(other_path),
                "TEST_SHIMS": str(shims),
                "TEST_CACHE": str(cache),
                "PATH": os.pathsep.join([str(bin_dir), *original_path]),
            }
        )
        env.pop("ASDF_DATA_DIR", None)
        proc = command([ZSH, "-dfc", script], env=env)
        calls = []
        if log_path.exists():
            calls = [
                json.loads(line)
                for line in log_path.read_text().splitlines()
                if line
            ]
        state_line = next(
            (line[len("__STATE__") :] for line in proc.stdout.splitlines()
             if line.startswith("__STATE__")),
            None,
        )
        completion_path_line = next(
            (line[len("__CACHE__") :] for line in proc.stdout.splitlines()
             if line.startswith("__CACHE__")),
            None,
        )
        completion_file = cache / "completions" / "_asdf"
        expected_content = "# fixture asdf completion\n_asdf() { :; }\n"
        expected_path = [str(shims), str(bin_dir), str(other_path), str(other_path)]
        expected_state = (
            f"{asdf_data}|{','.join(expected_path)}|{work}|keep-unrelated"
        )
        after_files = tree_snapshot(work)
        after_cache = tree_snapshot(cache)
        passed = (
            proc.returncode == 0
            and calls == [["completion", "zsh"]]
            and completion_file.is_file()
            and completion_file.read_text() == expected_content
            and completion_path_line == str(completion_file)
            and state_line == expected_state
            and before_files == after_files
            and before_cache == {}
        )
        return {
            "name": "asdf_initialization_sets_local_shims_and_caches_completion",
            "kind": "ordinary_success",
            "passed": passed,
            "input": {
                "ASDF_DATA_DIR": "unset (defaults under temporary HOME)",
                "ZSH_CACHE_DIR": str(cache),
                "initial_path": original_path,
                "working_directory": str(work),
                "stub_argv_response": "# fixture asdf completion\\n_asdf() { :; }",
            },
            "expected": {
                "process_exit_status": 0,
                "calls": [["completion", "zsh"]],
                "completion_file": str(completion_file),
                "completion_content": expected_content,
                "before_files": before_files,
                "after_files": before_files,
                "cache_before": before_cache,
                "state": {
                    "ASDF_DATA_DIR": str(asdf_data),
                    "PATH": expected_path,
                    "PWD": str(work),
                    "UNRELATED_VAR": "keep-unrelated",
                },
            },
            "actual": {
                "process_exit_status": proc.returncode,
                "calls": calls,
                "completion_path": completion_path_line,
                "completion_content": (
                    completion_file.read_text()
                    if completion_file.is_file()
                    else None
                ),
                "before_files": before_files,
                "after_files": after_files,
                "cache_before": before_cache,
                "cache_after": after_cache,
                "state_line": state_line,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            },
        }


def main():
    native = command(["zsh", "-n", str(PLUGIN)])
    cases = [case_missing_dependency(), case_successful_initialization()]
    case_count_valid = len(cases) >= 2
    report = {
        "tool_versions": {
            "zsh": command(["zsh", "--version"]).stdout.strip(),
            "python3": sys.version,
            "platform": platform.platform(),
        },
        "native_check": {
            "command": "zsh -n plugins/asdf/asdf.plugin.zsh",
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
        "# R14-T005 Evidence — `plugins/asdf`",
        "",
        "## Tool Versions",
        f"- `zsh`: `{report['tool_versions']['zsh']}`",
        f"- `python3`: `{platform.python_version()}`",
        f"- `platform`: `{report['tool_versions']['platform']}`",
        "",
        "## Native & Fixture Checks",
        f"- `zsh -n plugins/asdf/asdf.plugin.zsh` -> exit `{native.returncode}`",
        "",
        "| Case | Kind | Expected exit | Actual exit | Calls logged | Status |",
        "| --- | --- | ---: | ---: | --- | --- |",
    ]
    for case in cases:
        actual = case["actual"]
        calls = actual.get("calls", [])
        if case["name"].startswith("missing_"):
            calls = []
        lines.append(
            f"| `{case['name']}` | `{case['kind']}` | "
            f"`{case['expected']['process_exit_status']}` | "
            f"`{actual['process_exit_status']}` | "
            f"`{json.dumps(calls)}` | "
            f"{'**PASS**' if case['passed'] else '**FAIL**'} |"
        )
    lines.extend(
        [
            "",
            "The missing-dependency case uses an empty temporary PATH, verifies",
            "that the plugin exits cleanly without setting `ASDF_DATA_DIR`,",
            "changing PATH, invoking `asdf`, or touching unrelated files/cache.",
            "The success case uses a stub `asdf` that logs each argument separately",
            "and generates fixture completion output. Both cases use temporary",
            "`HOME`, `ZDOTDIR`, cache and working directories; neither calls a real",
            "asdf installation.",
            "",
            f"- Overall check result: "
            f"{'**PASS**' if report['overall_pass'] else '**FAIL**'}",
        ]
    )
    (EVIDENCE / "evidence.md").write_text("\n".join(lines) + "\n")

    for case in cases:
        print(
            f"{case['name']}: {'PASS' if case['passed'] else 'FAIL'} "
            f"(exit={case['actual']['process_exit_status']}, "
            f"argv={json.dumps(case['actual'].get('calls', []))})"
        )
    print(
        f"native: {'PASS' if native.returncode == 0 else 'FAIL'} "
        f"(exit={native.returncode})"
    )
    print(f"overall: {'PASS' if report['overall_pass'] else 'FAIL'}")
    return 0 if report["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
