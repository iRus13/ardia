"""Build the customized executable from the source authenticated by Sparkle."""
import argparse
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


CHECK = runpy.run_path(str(Path(__file__).with_name("check-release.py")))


def run(*args, cwd=None, env=None, timeout=300, capture=False):
    return subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rehearse-current", action="store_true")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("An Apple Silicon macOS runner is required")
    token = os.environ.pop("ARDIA_GITHUB_TOKEN", None)
    version, build, url, size, digest, signature = CHECK["discover"](token)
    feed = ET.parse(CHECK["ROOT"] / "appcast.xml")
    published = [item.findtext(CHECK["SPARKLE"] + "version") for item in feed.findall("./channel/item")]
    if not published or any(not CHECK["BUILD"].fullmatch(value or "") for value in published):
        raise ValueError("The checked-in custom feed has invalid build numbers")
    if build <= max(map(int, published)) and not args.rehearse_current:
        print(f"No newer official macOS build. Latest official build is {build}.")
        return

    with tempfile.TemporaryDirectory(prefix="ardia-macos-build-") as temporary:
        work = Path(temporary)
        archive = work / "official.zip"
        CHECK["download"](url, archive, size)
        commit = CHECK["app_commit"](archive, version, build, size, digest, signature)
        patch, recipe, patch_sha, _, customized, _, method = CHECK["apply_patch"](work, commit, version, build)
        source = work / "source"
        run("git", "checkout", "--force", "--detach", customized, cwd=source)
        vendor = work / "vendor"
        vendor.mkdir()
        run("/usr/bin/ditto", "-x", "-k", archive, vendor)
        framework = vendor / "Ardia.app/Contents/Frameworks/Chromium Framework.framework/Chromium Framework"
        if not framework.resolve().is_relative_to(vendor.resolve()) or not framework.is_file():
            raise ValueError("The verified app does not contain its Chromium framework")
        target = work / "target"
        env = {key: os.environ[key] for key in (
            "PATH", "CARGO_HOME", "RUSTUP_HOME", "DEVELOPER_DIR", "USER", "LOGNAME", "HOME",
            "TMPDIR", "LANG", "LC_ALL"
        ) if key in os.environ}
        env.update(CARGO_TARGET_DIR=str(target), ARDIA_LINK_CHROMIUM_FRAMEWORK=str(framework),
                   CARGO_BUILD_JOBS="2", CARGO_INCREMENTAL="0")
        run("rustup", "toolchain", "install", "1.100.0", "--profile", "minimal", timeout=600)
        run("cargo", "+1.100.0", "build", "--release", "--locked", "-p", "ardia-app", "--bin", "ardia",
            cwd=source, env=env, timeout=7200)
        binary = target / "release/ardia"
        if run("/usr/bin/lipo", "-archs", binary, capture=True).strip() != b"arm64":
            raise ValueError("The candidate executable is not arm64")
        args.output.mkdir(mode=0o700)
        shutil.copyfile(binary, args.output / "Ardia")
        (args.output / "candidate.patch").write_bytes(patch)
        (args.output / "report.json").write_text(json.dumps({
            "version": version, "build": build, "application_commit": commit,
            "customized_commit": customized, "official_archive_sha256": digest,
            "saved_patch": recipe, "saved_patch_sha256": patch_sha, "application_method": method,
        }, indent=2) + "\n")


if __name__ == "__main__":
    main()
