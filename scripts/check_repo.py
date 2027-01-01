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
    "src/main.blood": 3,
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
LINUX_JOBS = ["check", "lint", "test", "build", "crap"]
PLATFORM_JOB = "platforms"
PLATFORM_RUNNERS = ["macos-15"]
REQUIRED_JOBS = [*LINUX_JOBS, PLATFORM_JOB]
REQUIRED_WORKFLOW_LINES = [
    "permissions:\n  contents: read\n",
    "  workflow_dispatch:\n",
    "  pull_request:\n",
]
SETUP_BLOOD = "uses: anomalyco/blood/.github/actions/setup-blood@v"
LINUX_STEPS = [
    "    runs-on: ubuntu-24.04\n",
    "uses: actions/checkout@v7",
    SETUP_BLOOD,
    "run: sudo apt-get update && sudo apt-get install -y clang lld",
    "run: bash scripts/require-clang.sh",
]
PLATFORM_STEPS = [
    "      fail-fast: false\n",
    "    runs-on: ${{ matrix.os }}\n",
    "    defaults:\n      run:\n        shell: bash\n",
    "uses: actions/checkout@v7",
    SETUP_BLOOD,
    "run: bash scripts/require-clang.sh",
    "run: blood check",
    "run: (cd tests/sample && blood check)",
    "run: blood lint",
    "run: blood test",
    "run: (cd tests/sample && blood test)",
    'bash scripts/install-bloodwork.sh "$RUNNER_TEMP/bin"',
    'run: blood build crap4blood.main --release -o "$RUNNER_TEMP/crap4blood"',
    'run: bash scripts/e2e.sh "$RUNNER_TEMP/crap4blood"',
    'run: bash scripts/e2e-bloodwork.sh "$RUNNER_TEMP/crap4blood"',
]
MATRIX_OS = re.compile(r"^        os: \[(.*)\]$", re.M)


def job_names(text):
    return re.findall(r"^  (\w[\w-]*):[ \t]*$", text.partition("\njobs:\n")[2], re.M)


def matrix_runners(job):
    m = MATRIX_OS.search(job)
    return [runner.strip() for runner in m.group(1).split(",") if runner.strip()] if m else []


def job_checks(text, job):
    """The check names of one job. A job with a matrix has one check for each runner: `job (runner)`."""
    runners = matrix_runners(job_text(text, job))
    return [f"{job} ({runner})" for runner in runners] if runners else [job]


def required_checks(text):
    return [name for job in job_names(text) for name in job_checks(text, job)]


def missing_steps(path, job, text, steps):
    body = job_text(text, job)
    return [f"{path}: job {job} must have {step.strip()!r}" for step in steps if step not in body]


def check_workflow(path, text):
    errors = [f"{path}: job {job} is missing" for job in REQUIRED_JOBS if job not in job_names(text)]
    errors += [f"{path}: job {job} is not allowed" for job in job_names(text) if job not in REQUIRED_JOBS]
    errors += [f"{path}: missing {line.strip()!r}" for line in REQUIRED_WORKFLOW_LINES if line not in text]
    for job in LINUX_JOBS:
        errors += missing_steps(path, job, text, LINUX_STEPS)
        if "matrix" in job_text(text, job):
            errors.append(f"{path}: job {job} must not use a matrix, it changes the check name")
    platforms = job_text(text, PLATFORM_JOB)
    errors += missing_steps(path, PLATFORM_JOB, text, PLATFORM_STEPS)
    if matrix_runners(platforms) != PLATFORM_RUNNERS:
        errors.append(f"{path}: job {PLATFORM_JOB} must run on the runners {PLATFORM_RUNNERS}")
    if "apt-get" in platforms:
        errors.append(f"{path}: job {PLATFORM_JOB} must not use apt-get")
    if re.search(r"^\s*(?:- )?if:|\|\| true|\bsecrets\.", text, re.M):
        errors.append(f"{path}: conditional steps, '|| true' and secrets are not allowed")
    return errors


def job_text(text, job):
    """The lines of one job in a workflow."""
    m = re.search(rf"^  {job}:[ \t]*\n(.*?)(?=^  \w[\w-]*:[ \t]*$|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


# The end-to-end scripts that each job must run. e2e-bloodwork.sh needs bloodwork in the same job.
JOB_SCRIPTS = {
    "test": {"e2e-bloodwork.sh"},
    "build": {"e2e.sh"},
    PLATFORM_JOB: {"e2e.sh", "e2e-bloodwork.sh"},
}


def check_e2e_wiring(scripts, precommit_text, ci_text):
    """Each e2e script must run in scripts/precommit.sh and in CI. A script that needs bloodwork needs it in its job."""
    errors = []
    for name in sorted(scripts):
        if f"scripts/{name}" not in precommit_text:
            errors.append(f"scripts/precommit.sh: does not run scripts/{name}")
        if f"scripts/{name}" not in ci_text:
            errors.append(f"{CI_PATH}: does not run scripts/{name}")
    for job, names in JOB_SCRIPTS.items():
        text, wanted = job_text(ci_text, job), names & scripts
        missing = [name for name in sorted(wanted) if f"scripts/{name}" not in text]
        errors += [f"{CI_PATH}: the {job} job must run scripts/{name}" for name in missing]
        if "e2e-bloodwork.sh" in wanted and "scripts/install-bloodwork.sh" not in text:
            errors.append(f"{CI_PATH}: the {job} job must install bloodwork")
    return errors


PROTECT_CONTEXTS = re.compile(r'"contexts":\s*\[(.*?)\]', re.S)
PROTECT_JOBS = re.compile(r"^for job in ([\w -]+); do$", re.M)
LOOP_JOBS = re.compile(r"^const REQUIRED_CI_JOBS = \[(.*?)\];", re.M | re.S)


def check_required_checks(ci_text, protect_text, loop_text):
    """The check names in the workflow, in scripts/protect-main.sh and in the loop must be the same."""
    want = required_checks(ci_text)
    found = {
        "scripts/protect-main.sh contexts": PROTECT_CONTEXTS.search(protect_text),
        ".sandcastle/main.mts REQUIRED_CI_JOBS": LOOP_JOBS.search(loop_text),
    }
    errors = []
    for name, m in found.items():
        have = re.findall(r'"([^"]+)"', m.group(1)) if m else None
        if have is None or sorted(have) != sorted(want):
            errors.append(f"{name}: {have} are not the checks of the workflow: {want}")
    jobs = PROTECT_JOBS.search(protect_text)
    found_jobs = jobs.group(1).split() if jobs else None
    if found_jobs != job_names(ci_text):
        errors.append(f"scripts/protect-main.sh job check: {found_jobs} are not the jobs of the workflow")
    return errors


PIN_PATTERNS = {
    "package.blood": re.compile(r'^\s*toolchain:\s*"([^"]*)"', re.M),
    "tests/sample/package.blood": re.compile(r'^\s*toolchain:\s*"([^"]*)"', re.M),
    CI_PATH: re.compile(r"setup-blood@v(\S+)"),
    ".sandcastle/Containerfile": re.compile(r"^ARG BLOOD_VERSION=(\S+)", re.M),
}
PIN_FILES = list(PIN_PATTERNS)


def check_version_pins(texts):
    """Each manifest, each setup-blood reference and the container must pin the same Blood version."""
    found = {path: sorted(set(PIN_PATTERNS[path].findall(texts.get(path, "")))) for path in PIN_FILES}
    errors = [f"{path}: no Blood version pin" for path, pins in found.items() if not pins]
    pins = {pin for values in found.values() for pin in values}
    if len(pins) > 1:
        errors.append(f"Blood version pins differ: {', '.join(f'{path} {pins}' for path, pins in found.items() if pins)}")
    return errors


README_PLATFORMS = [
    "Linux x86-64", "macOS 15", "Apple Silicon", "Linux arm64", "install.sh", "WSL2", "native Windows",
    "--lcov FILE", "blood build crap4blood.main --release -o crap4blood.exe", "macOS on Intel",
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
    for name in sorted(f for f in files if re.fullmatch(r"scripts/bootstrap[\w.]*", f)):
        errors.append(f"{name}: the bootstrap gate is deleted")
    return errors


# Fixtures that scripts/e2e.sh must not find.
MISSING_ON_PURPOSE = {"none.lcov"}


def check_fixtures(e2e_text, files):
    """Each fixture that e2e.sh names must be a tracked or not-ignored file."""
    errors = []
    for name in sorted(set(re.findall(r'\$fixtures/([\w.-]+)', e2e_text)) - MISSING_ON_PURPOSE):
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
        if not is_test and path != "src/main.blood" and EFFECTS.search(text):
            errors.append(f"{path}: side effects are allowed only in src/main.blood")
        if not is_test and '"PWD"' in text:
            errors.append(f"{path}: production code must not read the environment variable PWD")
        if not text.lstrip().startswith("namespace crap4blood") and not re.search(r"^namespace crap4blood\b", text, re.M):
            errors.append(f"{path}: missing namespace crap4blood")
    if path.startswith("scripts/e2e") and path.endswith(".py") and re.search(r"[\"']PATH[\"']\s*:", text):
        errors.append(f"{path}: an e2e script must not set PATH, the toolchain can be in another directory")
    if path.startswith(".github/workflows/") and path.endswith((".yml", ".yaml")):
        if re.search(r"continue-on-error:\s*true", text):
            errors.append(f"{path}: continue-on-error is not allowed")
        if re.search(r"hashFiles\(", text):
            errors.append(f"{path}: conditional steps based on file existence are not allowed")
        if path == ".github/workflows/ci.yml":
            errors.extend(check_workflow(path, text))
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
        names = {Path(f).name for f in files if re.fullmatch(r"scripts/e2e[\w-]*\.sh", f)}
        errors.extend(check_e2e_wiring(names, precommit.read_text(encoding="utf-8"), ci.read_text(encoding="utf-8")))
    protect, loop, readme = (ROOT / f for f in ["scripts/protect-main.sh", ".sandcastle/main.mts", "README.md"])
    if ci.is_file() and protect.is_file() and loop.is_file():
        texts = [f.read_text(encoding="utf-8") for f in (ci, protect, loop)]
        errors.extend(check_required_checks(*texts))
    pins = {path: (ROOT / path).read_text(encoding="utf-8") for path in PIN_FILES if (ROOT / path).is_file()}
    errors.extend(check_version_pins(pins))
    if readme.is_file():
        errors.extend(check_readme(readme.read_text(encoding="utf-8")))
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
