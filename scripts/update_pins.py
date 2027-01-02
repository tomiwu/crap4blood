#!/usr/bin/env python3
"""Read and change the Blood and bloodwork pins. scripts/update-blood.sh runs this script."""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACTION = ".github/actions/setup-blood/action.yml"
CONTAINER = ".sandcastle/Containerfile"
INSTALL = "scripts/install-bloodwork.sh"
TOOLCHAIN = re.compile(r'^\s*toolchain:\s*"(?P<pin>[^"]*)"', re.M)

VERSION_PINS = {
    "package.blood": [TOOLCHAIN],
    "tests/sample/package.blood": [TOOLCHAIN],
    ACTION: [re.compile(r"setup-blood@v(?P<pin>\S+)"), re.compile(r"^\s*WINDOWS_BLOOD_VERSION:\s*(?P<pin>\S+)", re.M)],
    CONTAINER: [re.compile(r"^ARG BLOOD_VERSION=(?P<pin>\S+)", re.M), re.compile(r"^# Blood (?P<pin>[\w.]+), verified", re.M)],
    "README.md": [re.compile(r"^- Blood (?P<pin>\S+)$", re.M)],
}
OPTIONAL = {"tests/sample/package.blood"}
CHECKSUM_PINS = {
    CONTAINER: {
        "x86_sha": re.compile(r"^ARG BLOOD_SHA256_X86_64=(?P<pin>\S+)", re.M),
        "arm_sha": re.compile(r"^ARG BLOOD_SHA256_ARM64=(?P<pin>\S+)", re.M),
    },
}
BLOODWORK_PINS = {INSTALL: [re.compile(r"^COMMIT=(?P<pin>\S+)", re.M)]}
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}")


def version_key(version):
    """A Blood version as a tuple of numbers. A version that is not numeric is an error."""
    if not re.fullmatch(r"\d+(?:\.\d+)*", version):
        raise ValueError(f"not a release version: {version!r}")
    return tuple(int(part) for part in version.split("."))


def current_pins(texts):
    """The pinned Blood version and the pinned bloodwork commit."""
    blood = TOOLCHAIN.search(texts.get("package.blood", ""))
    commit = BLOODWORK_PINS[INSTALL][0].search(texts.get(INSTALL, ""))
    if blood is None or commit is None:
        raise ValueError("package.blood has no toolchain pin, or scripts/install-bloodwork.sh has no commit pin")
    return blood.group("pin"), commit.group("pin")


def plan(current, latest):
    """What to change, and the name of the branch. The branch name holds each new pin."""
    (blood, commit), (new_blood, new_commit) = current, latest
    blood_changed = version_key(new_blood) > version_key(blood)
    commit_changed = new_commit != commit
    if commit_changed:
        check_value(new_commit, COMMIT, "bloodwork commit")
    if not (blood_changed or commit_changed):
        return {"changed": "false"}
    blood_pin = new_blood if blood_changed else blood
    suffix = f"-bloodwork-{new_commit[:7]}" if commit_changed else ""
    return {
        "changed": "true", "blood": blood_pin, "bloodwork": new_commit if commit_changed else commit,
        "blood_changed": str(blood_changed).lower(), "bloodwork_changed": str(commit_changed).lower(),
        "branch": f"deps/blood-{blood_pin}{suffix}",
    }


def next_action(changed, open_pr, remote_branch):
    """What the update script does. An open pull request stops the run. A branch without a pull request still opens one."""
    if not changed:
        return "current"
    if open_pr:
        return "exists"
    return "open" if remote_branch else "create"


def set_pin(text, pattern, value):
    if not pattern.search(text):
        raise ValueError(f"no pin for {pattern.pattern!r}")

    def replace(match):
        whole = match.group(0)
        start, end = match.start("pin") - match.start(), match.end("pin") - match.start()
        return whole[:start] + value + whole[end:]

    return pattern.sub(replace, text)


def set_pins(texts, table, value):
    out = dict(texts)
    for path, patterns in table.items():
        for pattern in patterns:
            if path in OPTIONAL and not pattern.search(out.get(path, "")):
                continue
            out[path] = set_pin(out.get(path, ""), pattern, value)
    return out


def check_value(value, shape, name):
    if not shape.fullmatch(value):
        raise ValueError(f"{name} is not valid: {value!r}")
    return value


def apply_pins(texts, blood=None, x86_sha=None, arm_sha=None, bloodwork=None):
    """Return the new text of each file. Without an argument, the pin stays."""
    out = dict(texts)
    if blood is not None:
        version_key(blood)
        sums = {"x86_sha": x86_sha, "arm_sha": arm_sha}
        if None in sums.values():
            raise ValueError("a new Blood version needs both release checksums")
        out = set_pins(out, VERSION_PINS, blood)
        for path, patterns in CHECKSUM_PINS.items():
            for name, pattern in patterns.items():
                out[path] = set_pin(out[path], pattern, check_value(sums[name], SHA256, name))
    if bloodwork is not None:
        out = set_pins(out, BLOODWORK_PINS, check_value(bloodwork, COMMIT, "bloodwork commit"))
    return out


def read_all():
    paths = {*VERSION_PINS, *CHECKSUM_PINS, *BLOODWORK_PINS}
    return {path: (ROOT / path).read_text(encoding="utf-8") for path in paths if (ROOT / path).is_file()}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    plan_parser = sub.add_parser("plan", help="print key=value lines")
    plan_parser.add_argument("blood")
    plan_parser.add_argument("bloodwork")
    next_parser = sub.add_parser("next", help="print current, exists, open or create")
    next_parser.add_argument("changed")
    next_parser.add_argument("open_pr")
    next_parser.add_argument("remote_branch")
    apply_parser = sub.add_parser("apply", help="change the pins in the files")
    for name in ["blood", "x86-sha", "arm-sha", "bloodwork"]:
        apply_parser.add_argument(f"--{name}")
    args = parser.parse_args(argv)
    if args.command == "next":
        print(next_action(args.changed == "true", args.open_pr == "true", args.remote_branch == "true"))
        return 0
    texts = read_all()
    if args.command == "plan":
        result = plan(current_pins(texts), (args.blood, args.bloodwork))
        print("\n".join(f"{key}={value}" for key, value in result.items()))
        return 0
    new = apply_pins(texts, args.blood, args.x86_sha, args.arm_sha, args.bloodwork)
    for path in sorted(new):
        if new[path] != texts[path]:
            (ROOT / path).write_text(new[path], encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
