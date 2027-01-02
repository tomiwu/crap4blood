#!/usr/bin/env python3
"""Repository checks: no secrets, no personal email addresses, correct package layout."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = [
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{32,}"),
    re.compile(r"\bxai-[A-Za-z0-9]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
ALLOWED_EMAIL = re.compile(r"@(?:example\.(?:com|org|invalid)|users\.noreply\.github\.com)$|@localhost$")
EFFECTS = re.compile(r"\bstd\.sys\.(?:Fs|Process|Stdio|Env)\b|\bstd\.os\.")
EFFECT_FILES = {"src/io.blood", "src/main.blood"}

RAW_START = re.compile(r'r(#*)"')
CHAR_LITERAL = re.compile(r"'(?:[^\\'\n]|\\u\{[0-9a-fA-F]+\}|\\.)'")
IDENT_CHAR = re.compile(r"\w")


def scan_blood(text):
    """Blank strings, raw strings, character literals and comments. Return the code and the comment lines (from 0)."""
    code, comment_lines, depths, in_string, i, line = [], set(), [], False, 0, 0
    while i < len(text):
        c = text[i]
        end, blank = i + 1, True
        if in_string:
            if c == "\\" or text.startswith("$$", i):
                end = i + 2
            elif c == '"':
                in_string = False
            elif text.startswith("${", i):
                depths.append(0)
                in_string, end = False, i + 2
        elif text.startswith("//", i):
            comment_lines.add(line)
            end = text.find("\n", i) if "\n" in text[i:] else len(text)
        elif (m := RAW_START.match(text, i)) and not (i and IDENT_CHAR.match(text[i - 1])):
            stop = text.find('"' + m.group(1), m.end())
            end = len(text) if stop < 0 else stop + 1 + len(m.group(1))
        elif c == '"':
            in_string = True
        elif (m := CHAR_LITERAL.match(text, i)):
            end = m.end()
        elif c == "}" and depths and depths[-1] == 0:
            depths.pop()
            in_string = True
        else:
            if depths and c in "{}":
                depths[-1] += 1 if c == "{" else -1
            blank = False
        chunk = text[i:end]
        code.append(re.sub(r"[^\n]", " ", chunk) if blank else chunk)
        line += chunk.count("\n")
        i = end
    return "".join(code), comment_lines


# The maximum number of comment lines for each refactored file. Later slices add their files.
MAX_COMMENT_LINES = {
    "src/ranges.blood": 8, "src/score.blood": 2, "src/report.blood": 1, "src/lcov.blood": 4, "src/outline.blood": 2,
    "src/cli.blood": 0, "src/io.blood": 3, "src/main.blood": 0, "src/exclude.blood": 1, "src/markdown.blood": 0, "src/github.blood": 0,
    "src/sarif.blood": 1, "src/baseline.blood": 0, "src/comparison.blood": 0, "src/settings.blood": 0, "src/config.blood": 0,
}
MAX_PRODUCTION_COMMENT_LINES = 20
REAL_HANDLER = re.compile(r"\bstd\.sys\.(?:Host|SystemFs)\b")
PROVIDE = re.compile(r"\bprovide\b")
TOP_ITEM = re.compile(r"^[^\s}@].*", re.M)
MAIN_FN = re.compile(r"(?:pub\s+)?fn\s+main\b")


def check_blood_rules(path, text):
    """Only `main` provides handlers. A test never provides a real host handler. Some files have a comment limit."""
    code, comment_lines = scan_blood(text)
    errors = []
    if path.endswith("_tests.blood"):
        if REAL_HANDLER.search(code):
            errors.append(f"{path}: a test must not provide a real host handler (std.sys.Host, std.sys.SystemFs)")
    else:
        for m in PROVIDE.finditer(code):
            owners = TOP_ITEM.findall(code, 0, m.start())
            if path != "src/main.blood" or not owners or not MAIN_FN.match(owners[-1]):
                errors.append(f"{path}: only main in src/main.blood may provide handlers")
                break
    limit = MAX_COMMENT_LINES.get(path)
    if limit is not None and len(comment_lines) > limit:
        errors.append(f"{path}: {len(comment_lines)} comment lines, the maximum is {limit}")
    return errors


def check_production_comments(blood):
    """All production code together has a maximum number of comment lines."""
    total = sum(len(scan_blood(text)[1]) for path, text in blood.items() if not path.endswith("_tests.blood"))
    if total > MAX_PRODUCTION_COMMENT_LINES:
        return [f"src: {total} comment lines in production code, the maximum is {MAX_PRODUCTION_COMMENT_LINES}"]
    return []


CI_PATH = ".github/workflows/ci.yml"
# The shared Blood workflow runs check, lint, test and build. The local jobs keep their own steps.
SHARED_BLOOD_CI = "tomiwu/actions/.github/workflows/blood-ci.yml@v1"
CI_JOBS = ["ci", "test-loop", "crap", "windows", "action-test", "gate"]
REQUIRED_JOBS = ["gate"]
REQUIRED_WORKFLOW_LINES = [
    "permissions:\n  contents: read\n",
    "  workflow_dispatch:\n",
    "  pull_request:\n",
]
SETUP_ACTION = ".github/actions/setup-blood/action.yml"
SETUP_BLOOD = "uses: ./.github/actions/setup-blood\n"
CLANG_STEPS = [
    SETUP_BLOOD,
    "run: sudo apt-get update && sudo apt-get install -y clang lld",
    "run: bash scripts/require-clang.sh",
]
LOCAL_LINUX_STEPS = ["    runs-on: ubuntu-24.04\n", "uses: actions/checkout@v7", *CLANG_STEPS]
# The shared workflow must get the Clang setup and the commands of the old jobs.
SHARED_CI_LINES = [
    "sudo apt-get update && sudo apt-get install -y clang lld && bash scripts/require-clang.sh",
    "check-command: blood check && (cd tests/sample && blood check)",
    "lint-command: blood lint && python3 scripts/check_repo.py",
    "run-crap: false",
]
WINDOWS_STEPS = [
    "    runs-on: windows-latest\n",
    "    timeout-minutes: 20\n",
    "        shell: pwsh\n",
    "uses: actions/checkout@v7",
    SETUP_BLOOD,
    "      - name: Test the package\n        run: blood test\n",
    "        working-directory: tests/sample\n        run: blood test\n",
    "run: python -I scripts/e2e_windows.py ",
]


def job_names(text):
    return re.findall(r"^  (\w[\w-]*):[ \t]*$", text.partition("\njobs:\n")[2], re.M)


def missing_steps(path, job, text, steps):
    body = job_text(text, job)
    return [f"{path}: job {job} must have {step.strip()!r}" for step in steps if step not in body]


def needs_of(text, job):
    m = re.search(r"^    needs:\s*\[([^\]]*)\]", job_text(text, job), re.M)
    return [x.strip() for x in m.group(1).split(",") if x.strip()] if m else []


def check_workflow(path, text):
    names = job_names(text)
    errors = [f"{path}: job {job} is missing" for job in CI_JOBS if job not in names]
    errors += [f"{path}: job {job} is not allowed" for job in names if job not in CI_JOBS]
    if names and sorted(names) == sorted(CI_JOBS) and names != CI_JOBS:
        errors.append(f"{path}: the jobs must be in this order: {CI_JOBS}")
    errors += [f"{path}: missing {line.strip()!r}" for line in REQUIRED_WORKFLOW_LINES if line not in text]
    ci = job_text(text, "ci")
    if f"uses: {SHARED_BLOOD_CI}\n" not in ci:
        errors.append(f"{path}: job ci must call {SHARED_BLOOD_CI}, pinned to the major tag")
    errors += [f"{path}: job ci must have {line.strip()!r}" for line in SHARED_CI_LINES if line not in ci]
    for job in ("test-loop", "crap"):
        errors += missing_steps(path, job, text, LOCAL_LINUX_STEPS)
    for job in ("test-loop", "crap", "windows"):
        if "matrix" in job_text(text, job):
            errors.append(f"{path}: job {job} must not use a matrix, it changes the check name")
    errors += missing_steps(path, "windows", text, WINDOWS_STEPS)
    if "bloodwork" in job_text(text, "windows"):
        errors.append(f"{path}: bloodwork does not run on Windows")
    if "    uses: ./.github/workflows/action-test.yml\n" not in job_text(text, "action-test"):
        errors.append(f"{path}: job action-test must call ./.github/workflows/action-test.yml")
    if "setup-blood@v" in text:
        errors.append(f"{path}: use the local action {SETUP_ACTION}, the update workflow cannot change this file")
    for job in names:
        body = job_text(text, job)
        ifs = re.findall(r"^\s*(?:- )?if:.*$", body, re.M)
        if job == "gate":
            if [x.strip() for x in ifs] != ["if: always()"]:
                errors.append(f"{path}: job gate must have exactly one if: always()")
        elif ifs:
            errors.append(f"{path}: job {job} must not use if:")
    if re.search(r"\|\| true|\bsecrets\.", text, re.M):
        errors.append(f"{path}: '|| true' and secrets are not allowed")
    others = [job for job in names if job != "gate"]
    if sorted(needs_of(text, "gate")) != sorted(others):
        errors.append(f"{path}: job gate must need every other job: {others}")
    for job in others:
        if needs_of(text, job):
            errors.append(f"{path}: only job gate can use needs")
    return errors


def job_text(text, job):
    """The lines of one job in a workflow."""
    m = re.search(rf"^  {job}:[ \t]*\n(.*?)(?=^  \w[\w-]*:[ \t]*$|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


RELEASE = ".github/workflows/release.yml"
OPTIONAL_RUNNERS = {"macos": "macos-15", "windows": "windows-latest"}


def needed_jobs(text, job):
    """All jobs that must finish before `job` starts."""
    needs = re.search(r"^    needs:(.*(?:\n {4,}- .*)*)", job_text(text, job), re.M)
    direct = set(re.findall(r"\w[\w-]*", needs.group(1))) if needs else set()
    return direct.union(*(needed_jobs(text, name) for name in direct))


def without_optional_builds(text):
    """The release workflow without its optional build jobs and without the names of its macOS jobs and its macOS archive."""
    for name in OPTIONAL_RUNNERS:
        text = text.replace(job_text(text, f"build-{name}"), "")
    return re.sub(r"\b(?:(?:build|publish)-macos|macos-arm64)\b", "", text)


def check_release_workflow(path, text):
    """Only an optional build can fail, it has a timeout, and only its own publication waits for it."""
    errors = [f"{path}: job {job} is missing" for job in ("release", *(f"publish-{name}" for name in OPTIONAL_RUNNERS))
              if job not in job_names(text)]
    for name, runner in OPTIONAL_RUNNERS.items():
        build = f"build-{name}"
        lines = [f"    runs-on: {runner}\n", "    continue-on-error: true\n", "    timeout-minutes: 15\n"]
        errors += missing_steps(path, build, text, lines)
        if job_text(text, build).count("continue-on-error:") > 1:
            errors.append(f"{path}: a step of {build} must not use continue-on-error")
        errors += [f"{path}: {job} must not depend on {build}" for job in job_names(text)
                   if job != f"publish-{name}" and build in needed_jobs(text, job)]
    return errors


ACTION_TEST = ".github/workflows/action-test.yml"
EXPECTED_BREACH = "        id: breach\n        continue-on-error: true\n        uses: ./\n"
EXPECTED_FAILURES = {
    "action-test": {"breach": EXPECTED_BREACH},
    "action-test-windows": {"breach": EXPECTED_BREACH, "no-lcov": EXPECTED_BREACH.replace("breach", "no-lcov")},
}


def without_expected_failures(text):
    """The Action test without its steps that must fail. A later step of the job must check the outcome of each one."""
    for job, steps in EXPECTED_FAILURES.items():
        body = job_text(text, job)
        for name, step in steps.items():
            if f"${{{{ steps.{name}.outcome }}}}" in body:
                text = text.replace(body, body := body.replace(step, "", 1))
    return text


# The end-to-end scripts that each job must run. e2e-bloodwork.sh needs bloodwork in the same job.
JOB_SCRIPTS = {
    "test-command": {"e2e-bloodwork.sh"},
    "build-command": {"e2e.sh"},
}


def input_text(ci_job, key):
    """The value of one input of the shared workflow call, with its block lines."""
    m = re.search(rf"^      {key}:(.*(?:\n        .*)*)", ci_job, re.M)
    return m.group(0) if m else ""


def check_e2e_wiring(scripts, precommit_text, ci_text):
    """Each e2e script must run in scripts/precommit.sh and in CI. A script that needs bloodwork needs it in its job."""
    errors = []
    for name in sorted(scripts):
        if f"scripts/{name}" not in precommit_text:
            errors.append(f"scripts/precommit.sh: does not run scripts/{name}")
        if f"scripts/{name}" not in ci_text:
            errors.append(f"{CI_PATH}: does not run scripts/{name}")
    for job, names in JOB_SCRIPTS.items():
        text, wanted = input_text(job_text(ci_text, "ci"), job), names & scripts
        missing = [name for name in sorted(wanted) if f"scripts/{name}" not in text]
        errors += [f"{CI_PATH}: the {job} input of job ci must run scripts/{name}" for name in missing]
        if "e2e-bloodwork.sh" in wanted and "scripts/install-bloodwork.sh" not in text:
            errors.append(f"{CI_PATH}: the {job} input of job ci must install bloodwork")
    return errors


def check_test_wiring(names, precommit_text, ci_text):
    """Each Python test in scripts/ must run in scripts/precommit.sh and in CI."""
    return [f"{path}: does not run scripts/{name}" for name in sorted(names)
            for path, text in (("scripts/precommit.sh", precommit_text), (CI_PATH, ci_text)) if f"scripts/{name}" not in text]


PROTECT_CONTEXTS = re.compile(r'"contexts":\s*\[(.*?)\]', re.S)
PROTECT_JOBS = re.compile(r"^for job in ([\w -]+); do$", re.M)
LOOP_JOBS = re.compile(r"^const REQUIRED_CI_JOBS = \[(.*?)\];", re.M | re.S)


def check_required_checks(ci_text, protect_text, loop_text):
    """The only required check is gate. The workflow, scripts/protect-main.sh and the loop must agree."""
    want = REQUIRED_JOBS
    found = {
        "scripts/protect-main.sh contexts": PROTECT_CONTEXTS.search(protect_text),
        ".sandcastle/main.mts REQUIRED_CI_JOBS": LOOP_JOBS.search(loop_text),
    }
    errors = []
    if "gate" not in job_names(ci_text):
        errors.append(f"{CI_PATH}: job gate is missing")
    for name, m in found.items():
        have = re.findall(r'"([^"]+)"', m.group(1)) if m else None
        if have is None or sorted(have) != sorted(want):
            errors.append(f"{name}: {have} are not the required checks: {want}")
    jobs = PROTECT_JOBS.search(protect_text)
    found_jobs = jobs.group(1).split() if jobs else None
    if found_jobs != want:
        errors.append(f"scripts/protect-main.sh job check: {found_jobs} are not the required jobs: {want}")
    return errors


TOOLCHAIN = re.compile(r'^\s*toolchain:\s*"([^"]*)"', re.M)
PIN_PATTERNS = [
    ("package.blood", TOOLCHAIN),
    ("tests/sample/package.blood", TOOLCHAIN),
    (SETUP_ACTION, re.compile(r"setup-blood@v(\S+)")),
    (SETUP_ACTION, re.compile(r"^\s*WINDOWS_BLOOD_VERSION:\s*(\S+)", re.M)),
    (".sandcastle/Containerfile", re.compile(r"^ARG BLOOD_VERSION=(\S+)", re.M)),
]
PIN_FILES = sorted({path for path, _ in PIN_PATTERNS})


def check_version_pins(texts):
    """Each manifest, each setup-blood reference and the container must pin the same Blood version."""
    found = [(path, pattern, sorted(set(pattern.findall(texts.get(path, ""))))) for path, pattern in PIN_PATTERNS]
    errors = [f"{path}: no Blood version pin for {pattern.pattern!r}" for path, pattern, pins in found if not pins]
    if len({pin for _, _, pins in found for pin in pins}) > 1:
        errors.append(f"Blood version pins differ: {', '.join(f'{path} {pins}' for path, _, pins in found if pins)}")
    return errors


README_PLATFORMS = [
    "Linux x86-64", "macOS 15", "Apple Silicon", "Linux arm64", "install.sh", "WSL2", "native Windows",
    "--lcov FILE", "blood build crap4blood.main --release -o crap4blood.exe", "macOS on Intel",
    "experimental", "windows-x86_64.zip",
]


def check_readme(text):
    """The README must have a Platforms section that names each platform."""
    section = re.search(r"^## Platforms\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not section:
        return ["README.md: the section 'Platforms' is missing"]
    missing = [name for name in README_PLATFORMS if name not in section.group(1)]
    return [f"README.md: the section 'Platforms' does not name {name!r}" for name in missing]


def check_self_crap(script_text, files):
    """The CRAP gate must run the crap4blood binary. A second implementation of the score is not allowed."""
    errors = []
    if '"$tmp/crap4blood"' not in script_text or "blood build crap4blood.main" not in script_text:
        errors.append("scripts/self-crap.sh: must build and run the crap4blood binary")
    if re.search(r"python|\.py\b", script_text):
        errors.append("scripts/self-crap.sh: must not run another CRAP implementation")
    if "--no-config" not in script_text:
        errors.append("scripts/self-crap.sh: must pass --no-config, a config file must not weaken the gate")
    if "crap4blood.json" in files:
        errors.append("crap4blood.json: this repository has no default config file")
    for name in sorted(f for f in files if re.fullmatch(r"scripts/bootstrap[\w.]*", f)):
        errors.append(f"{name}: the bootstrap gate is deleted")
    return errors


DEPENDABOT = ".github/dependabot.yml"
UPDATE_BLOOD = ".github/workflows/update-blood.yml"
AUTO_MERGE = ".github/workflows/auto-merge-deps.yml"
PROTECT_PATH = "scripts/protect-main.sh"
DEPENDABOT_ECOSYSTEMS = {"github-actions": "/", "npm": "/.sandcastle"}
UPDATE_PERMISSIONS = {"actions": "write", "contents": "write", "pull-requests": "write"}
AUTO_MERGE_PERMISSIONS = {"contents": "write", "pull-requests": "write"}


def yaml_value(text, key):
    m = re.search(rf"^\s*{key}:\s*[\"']?([^\"'\n#]*?)[\"']?\s*$", text, re.M)
    return m.group(1) if m else None


def yaml_keys(text, section):
    """The keys at two spaces of a top-level mapping, for example `on` or `permissions`, with their values."""
    m = re.search(rf"^{section}:[ \t]*\n((?:[ \t]+\S.*\n?)+)", text, re.M)
    return dict(re.findall(r"^  ([\w-]+):[ \t]*(\S*)", m.group(1), re.M)) if m else {}


def check_dependabot(text):
    blocks = {yaml_value(b, "package-ecosystem"): b for b in re.split(r"^  - (?=package-ecosystem:)", text, flags=re.M)[1:]}
    errors = []
    for name, directory in DEPENDABOT_ECOSYSTEMS.items():
        block = blocks.get(name, "")
        types = re.search(r"update-types:\s*\[([^\]]*)\]", block)
        wanted = {
            f"an entry for {name}": bool(block),
            f"directory {directory}": yaml_value(block, "directory") == directory,
            "a weekly schedule": yaml_value(block, "interval") == "weekly",
            "one group for minor and patch updates": bool(types) and set(re.findall(r"\w+", types.group(1))) == {"minor", "patch"},
        }
        errors += [f"{DEPENDABOT}: {name} needs {what}" for what, ok in wanted.items() if not ok]
    if 'dependency-name: "anomalyco/blood/*"' not in blocks.get("github-actions", ""):
        errors.append(f"{DEPENDABOT}: github-actions must ignore anomalyco/blood/*, the update workflow pins it")
    return errors


def check_automation_workflow(path, text, triggers, permissions, phrases):
    have = set(yaml_keys(text, "on"))
    errors = [f"{path}: missing the trigger {name}" for name in triggers if name not in have]
    if yaml_keys(text, "permissions") != permissions:
        errors.append(f"{path}: the permissions must be exactly {permissions}")
    errors += [f"{path}: must contain {phrase!r}" for phrase in phrases if phrase not in text]
    return errors


def check_dependency_automation(texts):
    """The files for automatic dependency updates must exist with the right triggers, permissions and commands."""
    errors = [f"{path}: is missing" for path in (DEPENDABOT, UPDATE_BLOOD, AUTO_MERGE, PROTECT_PATH) if path not in texts]
    if DEPENDABOT in texts:
        errors += check_dependabot(texts[DEPENDABOT])
    if UPDATE_BLOOD in texts:
        errors += check_automation_workflow(
            UPDATE_BLOOD, texts[UPDATE_BLOOD], ["schedule", "workflow_dispatch"], UPDATE_PERMISSIONS,
            ["cron:", "bash scripts/update-blood.sh"],
        )
    if AUTO_MERGE in texts:
        errors += check_automation_workflow(
            AUTO_MERGE, texts[AUTO_MERGE], ["pull_request", "workflow_dispatch"], AUTO_MERGE_PERMISSIONS,
            ["github.actor == 'dependabot[bot]'", "startsWith(github.head_ref, 'deps/blood-')", "--auto --squash"],
        )
        if "--admin" in texts[AUTO_MERGE]:
            errors.append(f"{AUTO_MERGE}: an admin merge is not allowed")
    errors += [f"{PROTECT_PATH}: must set {name}" for name in ("allow_auto_merge", "can_approve_pull_request_reviews")
               if PROTECT_PATH in texts and name not in texts[PROTECT_PATH]]
    return errors


UPDATE_SCRIPT = "scripts/update-blood.sh"
UPDATE_SCRIPT_PHRASES = [
    "gh pr create", "gh workflow run ci.yml --ref", "gh workflow run auto-merge-deps.yml", "scripts/update_pins.py",
    "--state open", "scripts/update_pins.py next",
]


def check_update_script(text):
    """The script must start CI and auto-merge itself: a pull request from GITHUB_TOKEN starts no workflow."""
    errors = [f"{UPDATE_SCRIPT}: must contain {phrase!r}" for phrase in UPDATE_SCRIPT_PHRASES if phrase not in text]
    if "--state all" in text:
        errors.append(f"{UPDATE_SCRIPT}: a closed pull request must not stop a later update")
    return errors


README_DEPENDENCIES = [
    "Dependabot", "update-blood.yml", "auto-merge-deps.yml", "deps/blood-", "GITHUB_TOKEN", "scripts/protect-main.sh",
    "scripts/build-image.sh", "scripts/start-loop.sh", "rebuild",
]


def check_readme_dependencies(text):
    """The README must have a Dependency updates section that names the workflows and the rebuild of the loop image."""
    section = re.search(r"^## Dependency updates\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not section:
        return ["README.md: the section 'Dependency updates' is missing"]
    return [f"README.md: the section 'Dependency updates' does not name {name!r}" for name in README_DEPENDENCIES
            if name not in section.group(1)]


DEMO_GIF = "docs/demo/demo.gif"
DEMO_TAPE = "docs/demo/demo.tape"
RECORD_DEMO = "scripts/record-demo.sh"
DEMO_FILES = ["README.md", DEMO_TAPE, DEMO_GIF, RECORD_DEMO]
MAX_DEMO_BYTES = 1_000_000
DEMO_COMMANDS = [
    "crap4blood --version", "crap4blood", "echo $?", "crap4blood --summary", "crap4blood --top 3 --sort crap",
    "crap4blood --format markdown", "crap4blood --write-baseline crap-baseline.json",
    "crap4blood --baseline crap-baseline.json", "echo $?",
]


def check_demo(readme, tape, gif, script):
    """The README shows a small GIF before its first section, and the tape types the commands in the correct order."""
    contents = dict(zip(DEMO_FILES, (readme, tape, gif, script)))
    errors = [f"{path}: is missing" for path, content in contents.items() if content is None]
    text = (readme or b"").decode()
    if readme is not None and not re.search(rf"!\[[^\]]+\]\({re.escape(DEMO_GIF)}\)", text.partition("\n## ")[0]):
        errors.append(f"README.md: must show {DEMO_GIF} with alt text before the first section")
    if readme is not None and "### Record the demo again" not in text:
        errors.append("README.md: must have a section on how to record the demo again")
    typed = re.findall(r'^Type "(.*)"$', (tape or b"").decode(), re.M)
    if tape is not None and typed != DEMO_COMMANDS:
        errors.append(f"{DEMO_TAPE}: the commands are {typed}, expected {DEMO_COMMANDS}")
    if gif is not None and not gif.startswith(b"GIF8"):
        errors.append(f"{DEMO_GIF}: is not a GIF")
    if len(gif or b"") >= MAX_DEMO_BYTES:
        errors.append(f"{DEMO_GIF}: {len(gif)} bytes, the size must be below {MAX_DEMO_BYTES}")
    script_text = (script or b"").decode()
    if script is not None and "sha256sum" in script_text and "shasum" not in script_text:
        errors.append(f"{RECORD_DEMO}: the checksum must also work with shasum on macOS")
    return errors


# Fixtures that scripts/e2e.sh must not find.
MISSING_ON_PURPOSE = {"none.lcov"}


def check_fixtures(e2e_text, files):
    """Each fixture that e2e.sh names must be a tracked or not-ignored file."""
    errors = []
    for name in sorted(set(re.findall(r'\$fixtures/([\w./-]+)', e2e_text)) - MISSING_ON_PURPOSE):
        if f"tests/fixtures/{name}" not in files:
            errors.append(f"scripts/e2e.sh: fixture tests/fixtures/{name} is missing or ignored by git")
    return errors


ENV_SET = re.compile(r'Env\.Test\.set\("([^"]+)"')


def check_env_sets(sources):
    """A unit test that sets an environment variable that production code does not read cannot fail."""
    tests = {path: text for path, text in sources.items() if path.endswith("_tests.blood")}
    prod = "".join(text for path, text in sources.items() if path not in tests)
    errors = []
    for path, text in sorted(tests.items()):
        for name in sorted(set(ENV_SET.findall(text))):
            if f'Env.var("{name}")' not in prod:
                errors.append(f"{path}: a test sets the environment variable {name}, but src/ does not read it")
    return errors


def check_text(path, text):
    errors = []
    name = Path(path).name
    if (name == ".env" or name.startswith(".env.")) and name != ".env.example":
        errors.append(f"{path}: secret file is tracked")
    if name == "webhook.env":
        errors.append(f"{path}: secret file is tracked")
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            errors.append(f"{path}: contains a token-shaped value")
    for m in EMAIL.finditer(text):
        if not ALLOWED_EMAIL.search(m.group(0)):
            errors.append(f"{path}: contains an email address")
    if path.startswith("src/") and path.endswith(".blood"):
        base = Path(path).name
        is_test = base.endswith("_tests.blood")
        errors.extend(check_blood_rules(path, text))
        if not is_test and path not in EFFECT_FILES and EFFECTS.search(text):
            errors.append(f"{path}: side effects are allowed only in src/io.blood and src/main.blood")
        if path == "src/outline.blood" and re.search(r"\bSet\.new\s*\(", scan_blood(text)[0]):
            errors.append(f"{path}: first occurrences must not use a mutable Set")
        if re.search(r'"/tmp["/]', text):
            errors.append(f"{path}: use std.sys.temp_dir(), /tmp is not the temporary directory on Windows")
        if not is_test and '"PWD"' in text:
            errors.append(f"{path}: production code must not read the environment variable PWD")
        if not text.lstrip().startswith("namespace crap4blood") and not re.search(r"^namespace crap4blood\b", text, re.M):
            errors.append(f"{path}: missing namespace crap4blood")
    if path.startswith("scripts/e2e") and path.endswith(".py") and re.search(r"[\"']PATH[\"']\s*:", text):
        errors.append(f"{path}: an e2e script must not set PATH, the toolchain can be in another directory")
    if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
        shared = without_optional_builds(text) if path == RELEASE else text
        required = without_expected_failures(shared) if path == ACTION_TEST else shared
        if re.search(r"macos", shared, re.I):
            errors.append(f"{path}: macOS is not tested in CI")
        if re.search(r"continue-on-error:\s*true", required):
            errors.append(f"{path}: continue-on-error is not allowed")
        if "pull_request_target" in text:
            errors.append(f"{path}: pull_request_target is not allowed")
        if re.search(r"hashFiles\(", text):
            errors.append(f"{path}: conditional steps based on file existence are not allowed")
        if re.search(r"\|\| true", text):
            errors.append(f"{path}: '|| true' is not allowed")
        if re.search(r"\bsecrets\.(?!GITHUB_TOKEN\b)", text):
            errors.append(f"{path}: only secrets.GITHUB_TOKEN is allowed")
        if path == ACTION_TEST:
            if "  workflow_call:" not in text:
                errors.append(f"{path}: must have workflow_call, because ci.yml calls it")
            if re.search(r"^  (pull_request|push):", text, re.M):
                errors.append(f"{path}: must not run on pull_request or push, else it runs twice")
        if path == ".github/workflows/ci.yml":
            errors.extend(check_workflow(path, text))
        if path == RELEASE:
            errors.extend(check_release_workflow(path, text))
    return errors


def main():
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT, check=True, stdout=subprocess.PIPE,
    ).stdout
    errors = []
    files = {r.decode() for r in out.split(b"\0") if r}
    e2e = ROOT / "scripts/e2e.sh"
    if e2e.is_file():
        errors.extend(check_fixtures(e2e.read_text(encoding="utf-8"), files))
    self_crap = ROOT / "scripts/self-crap.sh"
    if self_crap.is_file():
        errors.extend(check_self_crap(self_crap.read_text(encoding="utf-8"), {f for f in files if (ROOT / f).exists()}))
    ci = ROOT / CI_PATH
    precommit = ROOT / "scripts/precommit.sh"
    if ci.is_file() and precommit.is_file():
        precommit_text, ci_text = precommit.read_text(encoding="utf-8"), ci.read_text(encoding="utf-8")
        names = {Path(f).name for f in files if re.fullmatch(r"scripts/e2e[\w-]*\.sh", f)}
        errors.extend(check_e2e_wiring(names, precommit_text, ci_text))
        tests = {Path(f).name for f in files if re.fullmatch(r"scripts/\w+_test\.py", f)}
        errors.extend(check_test_wiring(tests, precommit_text, ci_text))
    protect, loop, readme = (ROOT / f for f in ["scripts/protect-main.sh", ".sandcastle/main.mts", "README.md"])
    if ci.is_file() and protect.is_file() and loop.is_file():
        texts = [f.read_text(encoding="utf-8") for f in (ci, protect, loop)]
        errors.extend(check_required_checks(*texts))
    pins = {path: (ROOT / path).read_text(encoding="utf-8") for path in PIN_FILES if (ROOT / path).is_file()}
    errors.extend(check_version_pins(pins))
    if readme.is_file():
        errors.extend(check_readme(readme.read_text(encoding="utf-8")))
    automation = {p: (ROOT / p).read_text(encoding="utf-8") for p in (DEPENDABOT, UPDATE_BLOOD, AUTO_MERGE, PROTECT_PATH) if (ROOT / p).is_file()}
    errors.extend(check_dependency_automation(automation))
    update_script = ROOT / UPDATE_SCRIPT
    errors.extend(check_update_script(update_script.read_text(encoding="utf-8")) if update_script.is_file() else [f"{UPDATE_SCRIPT}: is missing"])
    if readme.is_file():
        errors.extend(check_readme_dependencies(readme.read_text(encoding="utf-8")))
    demo = ((ROOT / f).read_bytes() if f in files and (ROOT / f).is_file() else None for f in DEMO_FILES)
    errors.extend(check_demo(*demo))
    blood = {f: (ROOT / f).read_text(encoding="utf-8") for f in files if f.startswith("src/") and f.endswith(".blood")}
    errors.extend(check_env_sets(blood))
    errors.extend(check_production_comments(blood))
    for raw in sorted(set(out.split(b"\0"))):
        if not raw:
            continue
        path = raw.decode()
        p = ROOT / path
        if not p.is_file() or p.is_symlink():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        errors.extend(check_text(path, text))
    for e in errors:
        print(e, file=sys.stderr)
    if errors:
        return 1
    print("repository checks: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
