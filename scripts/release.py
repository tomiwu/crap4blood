#!/usr/bin/env python3
"""Check, package and publish a release. .github/workflows/release.yml runs this script in the repository root."""
import argparse
import gzip
import hashlib
import io
import json
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from datetime import date
from pathlib import Path

NUMBER = "(0|[1-9][0-9]*)"
TAG = re.compile(rf"v{NUMBER}\.{NUMBER}\.{NUMBER}")
WINDOWS = "windows-x86_64"
TARGETS = ["linux-x86_64", "macos-arm64", WINDOWS]
SUMS = "SHA256SUMS.txt"
API = "repos/{owner}/{repo}"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def run(*args):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, encoding="utf-8").stdout


def version_key(tag):
    match = TAG.fullmatch(tag)
    require(match, f"the tag {tag!r} does not have the format vX.Y.Z")
    return tuple(int(number) for number in match.groups())


def changelog_entry(text, version):
    """The text of the only entry for `version`, without the heading and without link definitions."""
    entries = [part for part in re.split(r"^(?=## )", text, flags=re.M) if part.startswith(f"## [{version}]")]
    require(len(entries) == 1, f"CHANGELOG.md has {len(entries)} entries for {version}, expected 1")
    heading, _, body = entries[0].partition("\n")
    day = re.fullmatch(r"## \[[^\]]+\] - ([0-9]{4}-[0-9]{2}-[0-9]{2})", heading)
    require(day, f"CHANGELOG.md: the heading {heading!r} must be '## [{version}] - YYYY-MM-DD'")
    date.fromisoformat(day[1])
    notes = re.sub(r"^\[[^\]]+\]: .*$", "", body, flags=re.M).strip()
    require(re.search(r"^[^#\s]", notes, re.M), f"CHANGELOG.md: the entry for {version} is empty")
    return notes


def remote_tags():
    """The commit of each tag on origin. The line `TAG^{}` has the commit of an annotated tag and follows the line `TAG`."""
    lines = [line.split("\t") for line in run("git", "ls-remote", "--tags", "origin").splitlines()]
    return {ref.removeprefix("refs/tags/").removesuffix("^{}"): commit for commit, ref in lines}


def check(tag, dry_run):
    version_key(tag)
    version = tag[1:]
    tagged = remote_tags().get(tag)
    require(tagged or dry_run, f"the tag {tag} does not exist")
    commit = tagged or run("git", "rev-parse", "HEAD").strip()
    found = re.search(r'^\s*version:\s*"([^"]*)"', run("git", "show", f"{commit}:package.blood"), re.M)
    require(found and found[1] == version, f"package.blood has version {found and found[1]}, the tag {tag} needs {version}")
    changelog_entry(run("git", "show", f"{commit}:CHANGELOG.md"), version)
    on_main = dry_run or subprocess.run(["git", "merge-base", "--is-ancestor", commit, "origin/main"]).returncode == 0
    require(on_main, f"the commit {commit} of {tag} is not on main")
    print(f"commit={commit}\npublish={str(not dry_run).lower()}")


def archive_name(tag, target):
    return f"crap4blood-{tag}-{target}.{'zip' if target == WINDOWS else 'tar.gz'}"


def binary_name(target):
    return "crap4blood.exe" if target == WINDOWS else "crap4blood"


def archives(directory):
    return sorted(path for path in Path(directory).rglob("*") if path.name.endswith((".tar.gz", ".zip")))


def digests(directory):
    return {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in archives(directory)}


def sums_text(sums):
    return "".join(f"{digest}  {name}\n" for name, digest in sorted(sums.items()))


def parse_sums(text):
    lines = [re.fullmatch(r"([0-9a-f]{64})  (\S+)", line) for line in text.splitlines()]
    require(all(lines), f"{SUMS} is not valid")
    return {line[2]: line[1] for line in lines}


def write_tar(path, files):
    with gzip.GzipFile(path, "wb", mtime=0) as packed, tarfile.open(fileobj=packed, mode="w") as tar:
        for name, data, mode in files:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(data), mode
            tar.addfile(info, io.BytesIO(data))


def write_zip(path, files):
    with zipfile.ZipFile(path, "w") as packed:
        for name, data, mode in files:
            info = zipfile.ZipInfo(name)
            info.create_system, info.external_attr = 3, (stat.S_IFREG | mode) << 16
            packed.writestr(info, data, zipfile.ZIP_DEFLATED)


def package(tag, target, binary, directory):
    """Write the archive and the checksums. The same input gives the same bytes."""
    printed = run(binary, "--version")
    require(printed == f"crap4blood {tag[1:]}\n", f"the binary prints {printed!r}, the tag is {tag}")
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    files = [(binary_name(target), Path(binary).read_bytes(), 0o755), ("LICENSE", Path("LICENSE").read_bytes(), 0o644)]
    (write_zip if target == WINDOWS else write_tar)(out / archive_name(tag, target), files)
    (out / SUMS).write_bytes(sums_text(digests(out)).encode())


def releases():
    fields = ".[] | {tag_name, draft, prerelease, assets: [.assets[] | {id, name, state, digest}]}"
    lines = run("gh", "api", "--paginate", f"{API}/releases?per_page=100", "--jq", fields).splitlines()
    return [json.loads(line) for line in lines]


def stable_tags(found):
    return [r["tag_name"] for r in found if not r["draft"] and not r["prerelease"] and TAG.fullmatch(r["tag_name"])]


def merged_sums(tag, published, recorded, local):
    """The checksums of the complete release. `published` has the digests of its files, `recorded` the lines of its checksum file."""
    sums = {**local, **recorded}
    unknown = (published.keys() | sums.keys()) - {archive_name(tag, target) for target in TARGETS}
    require(not unknown, f"unexpected files in the release {tag}: {sorted(unknown)}")
    wrong = [name for name, digest in sums.items() if published.get(name, local.get(name)) != digest]
    require(not wrong, f"the release {tag} does not agree with the expected checksums of {wrong}")
    linux = archive_name(tag, TARGETS[0])
    require(linux in sums, f"{linux} is missing")
    return sums


def publish(tag, commit, directory):
    """Add the missing files to the release. Create it as a draft and publish it when it is complete."""
    notes = changelog_entry(Path("CHANGELOG.md").read_text(encoding="utf-8"), tag[1:])
    require(remote_tags().get(tag) == commit, f"the tag {tag} does not point to {commit}")
    found = releases()
    same = [release for release in found if release["tag_name"] == tag]
    require(len(same) < 2, f"there are {len(same)} releases for {tag}")
    assets = {a["name"]: a for release in same for a in release["assets"] if a["state"] == "uploaded"}
    sums_asset = assets.pop(SUMS, None)
    published = {name: (asset["digest"] or "").removeprefix("sha256:") for name, asset in assets.items()}
    recorded = parse_sums(run("gh", "api", "-H", "Accept: application/octet-stream",
                              f"{API}/releases/assets/{sums_asset['id']}")) if sums_asset else {}
    sums = merged_sums(tag, published, recorded, digests(directory))
    if not same:
        run("gh", "release", "create", tag, "--draft", "--verify-tag", "--title", f"crap4blood {tag}", "--notes", notes)
    with tempfile.TemporaryDirectory() as tmp:
        sums_file = Path(tmp) / SUMS
        sums_file.write_text(sums_text(sums), encoding="utf-8")
        missing = [path for path in archives(directory) if path.name not in published]
        # Only an incomplete upload or the checksum file can have the same name, so --clobber replaces no archive.
        for path in [*missing, *([sums_file] if sums != recorded else [])]:
            run("gh", "release", "upload", tag, str(path), "--clobber")
    if not same or same[0]["draft"]:
        latest = all(version_key(tag) > version_key(other) for other in stable_tags(found))
        run("gh", "release", "edit", tag, "--draft=false", f"--latest={str(latest).lower()}")


def next_v0(tags, stable):
    """The release tag that v0 must point to, or None when v0 does not move. `tags` has the commit of each tag."""
    zero = [tag for tag in stable if version_key(tag)[0] == 0 and tag in tags]
    newest = max(zero, key=version_key, default=None)
    if newest is None or "v0" not in tags:
        return newest
    require(tags["v0"] in [tags[tag] for tag in zero], "v0 does not point to a published 0.x release. Correct it by hand")
    return None if tags[newest] == tags["v0"] else newest


def move_v0(tag):
    stable, tags = stable_tags(releases()), remote_tags()
    require(tag in stable, f"{tag} is not published")
    newest = next_v0(tags, stable)
    if newest and "v0" in tags:
        run("gh", "api", "-X", "PATCH", f"{API}/git/refs/tags/v0", "-f", f"sha={tags[newest]}", "-F", "force=true")
    elif newest:
        run("gh", "api", "-X", "POST", f"{API}/git/refs", "-f", "ref=refs/tags/v0", "-f", f"sha={tags[newest]}")


COMMANDS = {
    "check": (lambda tag, dry_run: check(tag, dry_run == "true"), ["tag", "dry_run"]),
    "package": (package, ["tag", "target", "binary", "directory"]),
    "publish": (publish, ["tag", "commit", "directory"]),
    "move-v0": (move_v0, ["tag"]),
}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    choices = {"dry_run": ["true", "false"], "target": TARGETS}
    for command, (_, names) in COMMANDS.items():
        command_parser = sub.add_parser(command)
        for name in names:
            command_parser.add_argument(name, choices=choices.get(name))
    args = parser.parse_args(argv)
    function, names = COMMANDS[args.command]
    try:
        function(*(getattr(args, name) for name in names))
    except (ValueError, subprocess.CalledProcessError) as error:
        print(f"release: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
