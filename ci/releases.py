"""Check final releases, synchronize the source mirror and publish builds."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys

UPSTREAM = "LewisOrton/tailremote"


def api(path, method="GET", data=None, missing=False):
    command = ["gh", "api", path, "--method", method]
    if data is not None:
        command += ["--input", "-"]
    result = subprocess.run(command, input=json.dumps(data) if data is not None else None,
                            text=True, capture_output=True)
    if result.returncode:
        if missing and "HTTP 404" in result.stderr:
            return None
        raise RuntimeError(f"GitHub API failed for {path}: {result.stderr.strip()}")
    return json.loads(result.stdout) if result.stdout.strip() else None


def final_release(release):
    return bool(release and not release.get("draft") and not release.get("prerelease"))


def commit_of(reference):
    obj = reference["object"]
    for _ in range(5):
        if obj["type"] == "commit":
            return obj["sha"]
        if obj["type"] != "tag":
            break
        obj = api(f"repos/{UPSTREAM}/git/tags/{obj['sha']}")["object"]
    raise RuntimeError("The upstream tag does not resolve to a commit")


def output(**values):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        for key, value in values.items():
            stream.write(f"{key}={value}\n")


def check():
    repository = os.environ["GITHUB_REPOSITORY"]
    release = api(f"repos/{UPSTREAM}/releases/latest")
    if not final_release(release):
        output(build="false")
        return
    tag = release["tag_name"]
    if not re.fullmatch(r"v?[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise RuntimeError("Expected a final semantic-version release tag")
    metadata = api(f"repos/{UPSTREAM}")
    head = api(f"repos/{UPSTREAM}/git/ref/heads/{metadata['default_branch']}")["object"]["sha"]
    mirror = api(f"repos/{repository}/git/ref/heads/upstream", missing=True)
    if mirror is None:
        api(f"repos/{repository}/git/refs", "POST", {"ref": "refs/heads/upstream", "sha": head})
    else:
        api(f"repos/{repository}/git/refs/heads/upstream", "PATCH", {"sha": head, "force": True})
    own = api(f"repos/{repository}/releases/tags/{tag}", missing=True)
    if final_release(own) and os.environ.get("FORCE_BUILD", "false") != "true":
        print(f"{tag} is already published; mirror synchronized, build skipped.")
        output(build="false", tag=tag)
        return
    reference = api(f"repos/{UPSTREAM}/git/ref/tags/{tag}")
    commit = commit_of(reference)
    own_tag = api(f"repos/{repository}/git/ref/tags/{tag}", missing=True)
    if own_tag is None:
        api(f"repos/{repository}/git/refs", "POST", {"ref": f"refs/tags/{tag}", "sha": commit})
    elif commit_of(own_tag) != commit:
        raise RuntimeError("The fork has a different commit under this release tag")
    workflow = api(f"repos/{UPSTREAM}/contents/.github/workflows/build-windows.yml?ref={tag}")
    contents = base64.b64decode(workflow["content"]).decode()
    match = re.search(r"^  ESBUILD_VERSION:\s*['\"]?([0-9]+\.[0-9]+\.[0-9]+)", contents, re.M)
    if not match:
        raise RuntimeError("Cannot find upstream's esbuild pin")
    output(build="true", tag=tag, version=tag.removeprefix("v"), commit=commit, esbuild=match[1])
    print(f"Building {tag} at {commit}; mirror force-aligned to {head}.")


def publish():
    repository, tag = os.environ["GITHUB_REPOSITORY"], os.environ["RELEASE_TAG"]
    assets = Path("artifacts")
    for pattern in ("TailRemote-*-windows-x64-setup.exe", "TailRemote-*-windows-x64.zip",
                    "tailremote-*-x86_64.pkg.tar.zst"):
        if not list(assets.rglob(pattern)):
            raise RuntimeError(f"Missing release artifact: {pattern}")
    patch = Path("patches/plain-token-input.patch")
    notes = Path("release-notes.md")
    notes.write_text(
        f"TailRemote {tag} with a standard token input preserving the entered value.\n\n"
        f"Upstream source: https://github.com/{UPSTREAM}/tree/{os.environ['UPSTREAM_COMMIT']}\n"
        f"Automation and patch: https://github.com/{repository}/tree/{os.environ['AUTOMATION_COMMIT']}\n\n"
        "The attached patch is applied only during CI; upstream source remains unmodified.\n"
        "Windows packages are unsigned. Install fork updates through your deployment tools; "
        "the built-in updater still uses official upstream releases.\n", encoding="utf-8")
    release = api(f"repos/{repository}/releases/tags/{tag}", missing=True)
    env = dict(os.environ, GH_REPO=repository)
    if release is None:
        subprocess.run(["gh", "release", "create", tag, "--verify-tag", "--draft",
                        "--title", f"TailRemote {tag} - leomoon-studios",
                        "--notes-file", str(notes)], check=True, env=env)
    files = [str(path) for path in assets.rglob("*") if path.is_file()] + [str(patch)]
    subprocess.run(["gh", "release", "upload", tag, *files, "--clobber"], check=True, env=env)
    subprocess.run(["gh", "release", "edit", tag, "--draft=false", "--prerelease=false",
                    "--latest", "--notes-file", str(notes)], check=True, env=env)


if __name__ == "__main__":
    {"check": check, "publish": publish}[sys.argv[1]]()
