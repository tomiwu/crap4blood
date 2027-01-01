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


CI_PATH = ".github/workflows/ci.yml"
REQUIRED_JOBS = ["check", "lint", "test", "build", "crap"]
REQUIRED_WORKFLOW_LINES = [
    "permissions:\n  contents: read\n",
    "  workflow_dispatch:\n",
    "  pull_request:\n",
]
STEPS_IN_EVERY_JOB = [
    "uses: actions/checkout@v7",
    "uses: anomalyco/blood/.github/actions/setup-blood@v0.0.25",
    "run: sudo apt-get update && sudo apt-get install -y clang lld",
    "run: bash scripts/require-clang.sh",
]


def check_workflow(path, text):
    errors = []
    for job in REQUIRED_JOBS:
        if not re.search(rf"^  {job}:[ \t]*$", text, re.M):
            errors.append(f"{path}: job {job} is missing")
    for line in REQUIRED_WORKFLOW_LINES:
        if line not in text:
            errors.append(f"{path}: missing {line.strip()!r}")
    jobs = len(re.findall(r"^    runs-on: ubuntu-24\.04$", text, re.M))
    if jobs != len(REQUIRED_JOBS):
        errors.append(f"{path}: every job must run on ubuntu-24.04")
    for step in STEPS_IN_EVERY_JOB:
        if text.count(step) != jobs:
            errors.append(f"{path}: every job must have the step {step!r}")
    if re.search(r"^\s*(?:- )?if:|\|\| true|\bsecrets\.", text, re.M):
        errors.append(f"{path}: conditional steps, '|| true' and secrets are not allowed")
    return errors


def job_text(text, job):
    """The lines of one job in a workflow."""
    m = re.search(rf"^  {job}:[ \t]*\n(.*?)(?=^  \w[\w-]*:[ \t]*$|\Z)", text, re.M | re.S)
    return m.group(1) if m else ""


def check_e2e_wiring(scripts, precommit_text, ci_text):
    """Each e2e script must run in scripts/precommit.sh and in CI. A script that needs bloodwork needs it in its job."""
    errors = []
    for name in sorted(scripts):
        if f"scripts/{name}" not in precommit_text:
            errors.append(f"scripts/precommit.sh: does not run scripts/{name}")
        if f"scripts/{name}" not in ci_text:
            errors.append(f"{CI_PATH}: does not run scripts/{name}")
    if "e2e-bloodwork.sh" in scripts:
        test_job = job_text(ci_text, "test")
        if "scripts/e2e-bloodwork.sh" not in test_job or "scripts/install-bloodwork.sh" not in test_job:
            errors.append(f"{CI_PATH}: the test job must install bloodwork and run scripts/e2e-bloodwork.sh")
    return errors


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
    blood = {f: (ROOT / f).read_text(encoding="utf-8") for f in files if f.startswith("src/") and f.endswith(".blood")}
    errors.extend(check_env_sets(blood))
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
