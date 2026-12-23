"""Build the customized executable from the source authenticated by Sparkle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import runpy
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


CHECK = runpy.run_path(str(Path(__file__).with_name("check-release.py")))
PACKAGING = runpy.run_path(str(Path(__file__).with_name("package-macos-candidate.py")))


def run(*args, cwd=None, env=None, timeout=300, capture=False):
    return subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def build_environment(target):
    # Keep workflow credentials, compiler overrides and user git settings out of Cargo.
    env = {key: os.environ[key] for key in (
        "PATH", "CARGO_HOME", "RUSTUP_HOME", "DEVELOPER_DIR", "USER", "LOGNAME", "HOME",
        "TMPDIR", "LANG", "LC_ALL"
    ) if key in os.environ}
    env.update(CARGO_TARGET_DIR=str(target), CARGO_BUILD_JOBS=str(min(4, os.cpu_count() or 2)),
               CARGO_INCREMENTAL="0", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    return env


def checkout(source, customized, env):
    git = ("git", "-c", "core.hooksPath=" + os.devnull, "-c", "submodule.recurse=false")
    run(*git, "checkout", "--force", "--detach", customized, cwd=source, env=env)
    head = run(*git, "rev-parse", "HEAD", cwd=source, env=env, capture=True).decode().strip()
    if head != customized:
        raise ValueError("The build checkout differs from the verified customization")
    run(*git, "diff-index", "--quiet", "HEAD", "--", cwd=source, env=env)


def prepare_toolchain(source, env):
    # Use only a fixed numeric release from the authenticated source, never a moving channel.
    pins = re.findall(r'(?m)^[ \t]*channel[ \t]*=[ \t]*"([0-9]+\.[0-9]+\.[0-9]+)"[ \t]*$',
                      (source / "rust-toolchain.toml").read_text())
    if len(pins) != 1:
        raise ValueError("The official source must pin one exact Rust release")
    rust = pins[0]
    metal = ("/usr/bin/xcrun", "metal", "--version")
    if subprocess.run(metal, env=env, capture_output=True, timeout=30).returncode:
        run("/usr/bin/xcodebuild", "-downloadComponent", "MetalToolchain", env=env, timeout=3600)
        run(*metal, env=env, timeout=30)
    run("rustup", "toolchain", "install", rust, "--profile", "minimal", "--no-self-update",
        env=env, timeout=600)
    compiler = run("rustup", "run", rust, "rustc", "-vV", env=env, capture=True).splitlines()
    if b"host: aarch64-apple-darwin" not in compiler or f"release: {rust}".encode() not in compiler:
        raise ValueError("Expected the pinned Apple Silicon Rust compiler")
    return rust


def chromium_framework(archive, vendor):
    vendor.mkdir()
    run("/usr/bin/ditto", "-x", "-k", archive, vendor)
    official = vendor / "Ardia.app"
    framework = official / "Contents/Frameworks/Chromium Framework.framework/Chromium Framework"
    if (official.is_symlink() or not framework.is_file()
            or not framework.resolve().is_relative_to(official.resolve())):
        raise ValueError("The verified app does not contain its Chromium framework")
    PACKAGING["strict"](official, "U5L5T3NGVV")
    if b"arm64" not in run("/usr/bin/lipo", "-archs", framework, capture=True).split():
        raise ValueError("The official Chromium framework lacks arm64")
    return framework


def verify_binary(binary, framework):
    if (binary.is_symlink() or not binary.is_file()
            or run("/usr/bin/lipo", "-archs", binary, capture=True).strip() != b"arm64"):
        raise ValueError("Expected an arm64 release executable")
    # Upstream silently skips the weak link if the framework path is wrong.
    names = run("/usr/bin/otool", "-D", framework, capture=True).splitlines()[1:]
    links = run("/usr/bin/otool", "-L", binary, capture=True).splitlines()[1:]
    if (len(names) != 1 or b"Chromium Framework.framework/" not in names[0]
            or not any(line.strip().startswith(names[0] + b" (") for line in links)):
        raise ValueError("The candidate is missing its official Chromium dependency")


UI_TESTS = (
    "colourful_tile_keeps_its_glyph_and_neutral_backdrop",
    "sidebar_peek_uses_custom_timing_and_honors_reduce_motion",
    "hidden_sidebar_keeps_room_for_the_page_until_it_peeks",
    "every_floating_card_rests_one_even_inset_from_the_window_with_a_concentric_corner",
    "dropping_tabs_just_below_the_docked_tile_pins_them",
    "ctrl_tab_still_steps_through_tabs_that_are_not_split",
    "strip_tiles_and_corner_radius_follow_settings",
)


def test_sidebar(source, env, rust):
    # GPUI exposes the test selectors when debug assertions are enabled.
    # Build this suite separately so the production binary keeps its release profile.
    result = run("rustup", "run", rust, "cargo", "test", "--locked", "-p", "ardia-ui",
                 "--lib", "--config", "profile.test.debug=0", "--", "--test-threads=1", *UI_TESTS,
                 cwd=source, env=env, timeout=3600, capture=True).decode()
    print(result)
    for name in UI_TESTS:
        if not re.search(rf"(?m)^test .*::{re.escape(name)} \.\.\. ok$", result):
            raise ValueError(f"Required sidebar test did not run successfully: {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rehearse-current", action="store_true")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("An Apple Silicon macOS runner is required")
    token = os.environ.pop("ARDIA_GITHUB_TOKEN", None)
    version, build, url, size, digest, signature = CHECK["discover"](token)
    CHECK["check_plan"](build, digest)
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
        target = work / "target"
        env = build_environment(target)
        checkout(source, customized, env)
        framework = chromium_framework(archive, work / "vendor")
        rust = prepare_toolchain(source, env)
        env["ARDIA_LINK_CHROMIUM_FRAMEWORK"] = str(framework)
        test_sidebar(source, env, rust)
        run("rustup", "run", rust, "cargo", "build", "--release", "--locked",
            "-p", "ardia-app", "--bin", "ardia", cwd=source, env=env, timeout=7200)
        binary = target / "release/ardia"
        verify_binary(binary, framework)
        args.output.mkdir(mode=0o700)
        executable = args.output / "Ardia"
        shutil.copyfile(binary, executable)
        (args.output / "candidate.patch").write_bytes(patch)
        (args.output / "report.json").write_text(json.dumps({
            "version": version, "build": build, "application_commit": commit,
            "customized_commit": customized, "official_archive_sha256": digest,
            "saved_patch": recipe, "saved_patch_sha256": patch_sha, "application_method": method,
            "combined_patch_sha256": hashlib.sha256(patch).hexdigest(),
            "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
            "rust_version": rust, "ui_tests": UI_TESTS,
        }, indent=2) + "\n")


if __name__ == "__main__":
    main()
