"""Check final releases, synchronize the source mirror and publish builds."""
import base64
import hashlib
import shutil
import json
import os
from pathlib import Path
import re
import subprocess
import sys

UPSTREAM = "LewisOrton/tailremote"
FORK = "leomoon-studios/tailremote"
PATCHES = [Path("patches/plain-token-input.patch"), Path("patches/fork-updater.patch")]
FORK_ASSETS = {patch.name for patch in PATCHES} | {"latest.json"}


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
    if (final_release(own) and release_assets_complete(release, own)
            and os.environ.get("FORCE_BUILD", "false") != "true"):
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


def release_assets_complete(upstream, own):
    expected = {asset["name"] for asset in upstream.get("assets", [])}
    actual = {asset["name"] for asset in own.get("assets", [])}
    return expected | FORK_ASSETS == actual


def versioned_assets(version):
    return {f"TailRemote-{version}-{suffix}" for suffix in
            ("arm64.dmg", "arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")} | {
                f"tailremote_{version}_{arch}.deb" for arch in ("amd64", "arm64")}


def prepare_assets(assets, version, upstream_names, patches):
    aliases = {
        **{f"TailRemote-{version}-{suffix}": f"TailRemote-{suffix}"
           for suffix in ("arm64.dmg", "arm64.zip", "arm64.tar.xz", "windows-x64-setup.exe", "windows-x64.zip")},
        f"tailremote_{version}_amd64.deb": "tailremote-amd64.deb",
        f"tailremote_{version}_arm64.deb": "tailremote-arm64.deb",
    }
    arch = [path for path in assets.iterdir() if path.is_file() and re.fullmatch(
        rf"tailremote-{re.escape(version)}-[0-9]+-x86_64[.]pkg[.]tar[.]zst", path.name)]
    if len(arch) != 1:
        raise RuntimeError("Expected exactly one versioned Arch package")
    aliases[arch[0].name] = "tailremote-x86_64.pkg.tar.zst"
    originals = sorted(path for path in assets.iterdir() if path.is_file())
    expected_originals = versioned_assets(version) | {arch[0].name}
    if {path.name for path in originals} != expected_originals:
        raise RuntimeError("Build artifacts do not match the expected versioned packages")
    for original, alias in aliases.items():
        shutil.copyfile(assets / original, assets / alias)
    for original in originals:
        if original.name not in upstream_names:
            original.unlink()
    checksum = lambda path: hashlib.sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n"
    checksum_packages = sorted(path for path in assets.iterdir() if path.is_file())
    (assets / "SHA256SUMS.txt").write_text("".join(checksum(path) for path in checksum_packages), encoding="utf-8")
    for alias in aliases.values():
        (assets / (alias + ".sha256")).write_text(checksum(assets / alias), encoding="utf-8")
    actual = {path.name for path in assets.iterdir() if path.is_file()}
    expected = set(upstream_names)
    if actual != expected:
        raise RuntimeError(f"Release assets differ from expected: missing={expected-actual}, extra={actual-expected}")
    for patch in patches:
        shutil.copyfile(patch, assets / patch.name)


def write_update_manifest(assets, tag, repository):
    if repository != FORK:
        raise RuntimeError(f"Updater builds must be published in {FORK}")
    version = tag.removeprefix("v")
    base = f"https://github.com/{repository}/releases/download/{tag}/"

    def package(versioned, alias):
        return versioned if (assets / versioned).is_file() else alias

    arch = [path.name for path in assets.iterdir() if path.is_file() and re.fullmatch(
        rf"tailremote-{re.escape(version)}-[0-9]+-x86_64[.]pkg[.]tar[.]zst", path.name)]
    if len(arch) > 1:
        raise RuntimeError("Expected at most one versioned Arch update package")

    def entry(filename):
        package = assets / filename
        if not package.is_file() or package.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty update package: {filename}")
        return {"version": version, "urls": [base + filename],
                "sha256": hashlib.sha256(package.read_bytes()).hexdigest()}

    manifest = {
        "version": version,
        "releaseUrl": f"https://github.com/{repository}/releases/tag/{tag}",
        "notes": f"TailRemote {version}: standard token input and fork updates.",
        "platforms": {
            "windows-x64-setup": entry(package(f"TailRemote-{version}-windows-x64-setup.exe", "TailRemote-windows-x64-setup.exe")),
            "windows-x64": entry(package(f"TailRemote-{version}-windows-x64.zip", "TailRemote-windows-x64.zip")),
            "macos-arm64": entry(package(f"TailRemote-{version}-arm64.zip", "TailRemote-arm64.zip")),
            "linux-arch-x86_64": entry(arch[0] if arch else "tailremote-x86_64.pkg.tar.zst"),
            "linux-deb-amd64": entry(package(f"tailremote_{version}_amd64.deb", "tailremote-amd64.deb")),
            "linux-deb-arm64": entry(package(f"tailremote_{version}_arm64.deb", "tailremote-arm64.deb")),
        },
    }
    # macOS can prefer its smaller xz archive while retaining the zip fallback.
    xz = entry(package(f"TailRemote-{version}-arm64.tar.xz", "TailRemote-arm64.tar.xz"))
    manifest["platforms"]["macos-arm64"].update(xzUrls=xz["urls"], xzSha256=xz["sha256"])
    (assets / "latest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def publish():
    repository, tag = os.environ["GITHUB_REPOSITORY"], os.environ["RELEASE_TAG"]
    assets = Path("artifacts")
    upstream = api(f"repos/{UPSTREAM}/releases/tags/{tag}")
    prepare_assets(assets, tag.removeprefix("v"), [asset["name"] for asset in upstream["assets"]], PATCHES)
    write_update_manifest(assets, tag, repository)
    notes = Path("release-notes.md")
    notes.write_text(
        f"TailRemote {tag} with a standard token input preserving the entered value.\n\n"
        f"Upstream source: https://github.com/{UPSTREAM}/tree/{os.environ['UPSTREAM_COMMIT']}\n"
        f"Automation and patch: https://github.com/{repository}/tree/{os.environ['AUTOMATION_COMMIT']}\n\n"
        "The attached patches are applied only during CI; upstream source remains unmodified.\n"
        "The built-in updater uses this fork's latest.json and patched packages, retaining checksum and platform signature verification.\n"
        "Windows packages are unsigned; macOS packages are ad-hoc signed and not notarized.\n", encoding="utf-8")
    release = api(f"repos/{repository}/releases/tags/{tag}", missing=True)
    env = dict(os.environ, GH_REPO=repository)
    if release is None:
        subprocess.run(["gh", "release", "create", tag, "--verify-tag", "--draft",
                        "--title", f"TailRemote {tag} - leomoon-studios",
                        "--notes-file", str(notes)], check=True, env=env)
    elif not release.get("draft"):
        # Hide an existing release during replacement so latest.json never advertises partial uploads.
        subprocess.run(["gh", "release", "edit", tag, "--draft=true"], check=True, env=env)
    files = [str(path) for path in assets.rglob("*") if path.is_file()]
    subprocess.run(["gh", "release", "upload", tag, *files, "--clobber"], check=True, env=env)
    subprocess.run(["gh", "release", "edit", tag, "--draft=false", "--prerelease=false",
                    "--latest", "--notes-file", str(notes)], check=True, env=env)


if __name__ == "__main__":
    {"check": check, "publish": publish}[sys.argv[1]]()
