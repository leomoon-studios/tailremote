"""Force-sync a disposable checkout, then patch the exact release source."""
import argparse
from pathlib import Path
import subprocess


def run(*arguments, cwd):
    subprocess.run(arguments, cwd=cwd, check=True)


def prepare(source, tag, commit, patches):
    source = Path(source).resolve()
    patches = [Path(patch).resolve() for patch in patches]
    run("git", "config", "core.autocrlf", "false", cwd=source)
    run("git", "fetch", "--force", "--prune", "origin",
        "+refs/heads/upstream:refs/remotes/origin/upstream", cwd=source)
    run("git", "reset", "--hard", "origin/upstream", cwd=source)
    run("git", "merge", "--ff-only", "origin/upstream", cwd=source)
    run("git", "fetch", "--force", "https://github.com/LewisOrton/tailremote.git",
        f"refs/tags/{tag}", cwd=source)
    actual = subprocess.check_output(["git", "rev-parse", "FETCH_HEAD^{commit}"], cwd=source, text=True).strip()
    if actual != commit:
        raise RuntimeError("The upstream tag moved after the release check")
    run("git", "reset", "--hard", commit, cwd=source)
    run("git", "checkout-index", "--all", "--force", cwd=source)
    run("git", "clean", "-fdx", cwd=source)
    for patch in patches:
        run("git", "apply", "--check", str(patch), cwd=source)
        run("git", "apply", str(patch), cwd=source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("source", "tag", "commit"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--patch", action="append", required=True)
    args = parser.parse_args()
    prepare(args.source, args.tag, args.commit, args.patch)
