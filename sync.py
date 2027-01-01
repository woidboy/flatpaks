#!/usr/bin/env python3
"""Update this repository to the newest version of every app.

BUILT apps: copy the Flatpak manifest from the app's main branch into
apps/<id>/ and pin it to the newest commit.
RELEASED apps: point aetherpak.yaml at the bundles of the newest vX.Y.Z release.
"""
import hashlib
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

OWNER = "https://github.com/woidboy"
BUILT = {
    "paperlight": "io.github.woidboy.Paperlight",
    "cardholder": "io.github.woidboy.Cardholder",
    "morsel": "io.github.woidboy.Morsel",
    "trippurse": "io.github.woidboy.TripPurse",
}
RELEASED = ["tododay", "stave", "pitchfork", "robuddy", "shoebox", "docpaid",
            "dicepad", "owed", "hafenkino", "klangzimmer"]

ROOT = Path(__file__).resolve().parent
YAML_DIR = re.compile(r"^( *)- type: dir\n +path: \.\./\.\.[ \t]*$", re.M)
JSON_DIR = re.compile(r'"type": "dir",(\s*)"path": "\.\./\.\."')


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE).stdout.strip()


def sync_built(repo, app_id):
    url = f"{OWNER}/{repo}.git"
    with tempfile.TemporaryDirectory() as tmp:
        git("clone", "--quiet", "--depth=1", url, tmp)
        commit = git("rev-parse", "HEAD", cwd=tmp)
        source = Path(tmp, "build-aux/flatpak")
        manifest = next(p for ext in ("yml", "yaml", "json")
                        if (p := source / f"{app_id}.{ext}").exists())
        text = manifest.read_text()
        if manifest.suffix == ".json":
            text, count = JSON_DIR.subn(
                rf'"type": "git",\1"url": "{url}",\1"commit": "{commit}"', text)
        else:
            text, count = YAML_DIR.subn(
                rf"\1- type: git\n\1  url: {url}\n\1  commit: {commit}", text)
        if count != 1:
            raise SystemExit(f"{repo}: expected one '../..' dir source, found {count}")
        manifest.write_text(text)
        target = ROOT / "apps" / app_id
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("flathub.json"))
    print(f"{repo}: {commit[:7]}")


def download(repo, tag, name):
    with urllib.request.urlopen(f"{OWNER}/{repo}/releases/download/{tag}/{name}") as f:
        return f.read()


def new_entry(repo, tag):
    """Return the aetherpak.yaml entry for an app that isn't listed yet."""
    app_id = f"io.github.woidboy.{repo.capitalize()}"
    entry = ""
    for arch in ("x86_64", "aarch64"):
        for name in (f"{repo}-{arch}", f"{repo}-{tag}-{arch}", f"{repo}-{tag[1:]}-{arch}"):
            try:
                data = download(repo, tag, f"{name}.flatpak")
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                continue
            if app_id.encode() not in data:
                raise SystemExit(f"{repo}: {name}.flatpak doesn't contain {app_id}")
            entry += (f"      {arch}:\n"
                      f"        url: {OWNER}/{repo}/releases/download/{tag}/{name}.flatpak\n"
                      f'        sha256: "{hashlib.sha256(data).hexdigest()}"\n')
            break
    return entry and f"\n  - id: {app_id}\n    bundles:\n{entry}"


def sync_released(repo):
    refs = git("ls-remote", "--tags", "--refs", f"{OWNER}/{repo}.git")
    versions = re.findall(r"refs/tags/v(\d+)\.(\d+)\.(\d+)$", refs, re.M)
    if not versions:
        print(f"{repo}: no release yet, trying again next time")
        return
    tag = "v" + ".".join(map(str, max(tuple(map(int, v)) for v in versions)))
    config = ROOT / "aetherpak.yaml"
    pattern = re.compile(
        rf"(url: {re.escape(OWNER)}/{repo}/releases/download/)([^/\s]+)/(\S+)"
        r'(\n +sha256: )"[0-9a-f]{64}"')

    def update(match):
        prefix, old_tag, name, middle = match.groups()
        if old_tag == tag:
            return match.group(0)
        name = name.replace(old_tag[1:], tag[1:])  # some file names contain the version
        digest = hashlib.sha256(download(repo, tag, name)).hexdigest()
        return f'{prefix}{tag}/{name}{middle}"{digest}"'

    try:
        text, count = pattern.subn(update, config.read_text())
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        print(f"{repo}: {tag} has no bundles yet, trying again next time")
        return
    if not count:
        entry = new_entry(repo, tag)
        if not entry:
            print(f"{repo}: {tag} has no bundles yet, trying again next time")
            return
        text = text.rstrip("\n") + "\n" + entry
    config.write_text(text)
    print(f"{repo}: {tag}")


for repo, app_id in BUILT.items():
    sync_built(repo, app_id)
for repo in RELEASED:
    sync_released(repo)
