"""Apply the saved macOS customization to the latest authenticated Ardia nightly."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parent.parent
PATCH = ROOT / "patches/native-macos.patch"
PATCH_SHA = "7059180abb25b85e633e0b2ff1b04da5f63731a3ace6b94e3ea3a40807f37910"
REBASED_PATCH = ROOT / "patches/native-macos-with-upstream-pin-icons.patch"
REBASED_PATCH_SHA = "e47a1419947c6ee0a25a6783316864d0a928fc7b4f6d1b9742f2904816b47347"
# The rebased recipe leaves pinned-site symbols to this reviewed upstream renderer.
PIN_ICON_RENDERER = "crates/ardia-ui/src/primitives/favicon.rs"
UPSTREAM_PIN_ICON_BLOB = "09dc7fef142c350bfc303b9300f8e82609a42546"
NATIVE_143_PATCH = ROOT / "patches/native-macos-nightly2.patch"
NATIVE_143_BASE = "19f4890dd47ea99c92759b9f7d45001eca982aae"
NATIVE_143_PATCH_SHA = "583df5f4f1da044354ff657a2826f35ce603670a444453d6296862a38560ff60"
NATIVE_151_PATCH = ROOT / "patches/native-macos-nightly4.patch"
NATIVE_151_BASE = "bfc998b08c7f164129b939d65ab91cfff480a2f8"
NATIVE_151_PATCH_SHA = "6502e0f2d6af424dbd72efafe25e78253cf6774fdd6b5542bafbdb4ab029e136"
NATIVE_152_PATCH = ROOT / "patches/native-macos-nightly5.patch"
NATIVE_152_BASE = "9d0bc14f571e5c8dd22257de967ff108adaa12b8"
NATIVE_152_PATCH_SHA = "d81ffd4dc92e116c330c8737e14e4789f63f434d1d35cfe1eae5a0bd2bcef32f"
NATIVE_175_PATCH = ROOT / "patches/native-macos-nightly175.patch"
NATIVE_175_BASE = "661f67b83886cb5c3740c2d1ede2c940f5c71d68"
NATIVE_175_PATCH_SHA = "0f534d656cb6713295cb71a9641dfa4461259c6f6ecb71786040ff7f0455c554"
NATIVE_169_PATCH = ROOT / "patches/native-macos-nightly169.patch"
NATIVE_169_BASE = "40babe126aaa6ce2751a057d080ae99fdd188141"
NATIVE_169_PATCH_SHA = "9fc744401c644f2a2aa820b902986ae27e4729d3e29c7d3e3b08db3551178434"
NATIVE_164_PATCH = ROOT / "patches/native-macos-nightly164.patch"
NATIVE_164_BASE = "fc7aab2e8b4941bce9fd8c241f64105211dbc71f"
NATIVE_164_PATCH_SHA = "a0f5e2947d6a48e56826d921721aaceb08b3cc456d3d05254f28e3c8c92dfb69"
NATIVE_157_PATCH = ROOT / "patches/native-macos-nightly157.patch"
NATIVE_157_BASE = "5aebff850ad824418ba232077328db091833d89e"
NATIVE_157_PATCH_SHA = "e83e04e938ae5e8c829ddc4d7cf02b05d177692861676fe4d3cc574b7423b25a"
FORK = "https://github.com/iRus13/ardia.git"
REPO = "https://github.com/ardia-browser/ardia"
API = "https://api.github.com/repos/ardia-browser/ardia"
APPCAST = REPO + "/releases/latest/download/appcast.xml"
PRIVACY_PATCH = ROOT / "patches/private-macos.patch"
PRIVACY_SHA = "886df67806bc705dca59855173a1fee81e8cef564695aab529a46b3515b82eb5"
SPARKLE = "{http://www.andymatuschak.org/xml-namespaces/sparkle}"
VERSION = re.compile(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}(?:-nightly\.(?:0|[1-9][0-9]{0,5}))?")
BUILD = re.compile(r"[1-9][0-9]{0,8}")
COMMIT = re.compile(r"[0-9a-f]{40}")
SHA = re.compile(r"[0-9a-f]{64}")
ARCHIVE_MAX = 512 * 1024 * 1024


def request(url, github_token=None):
    req = Request(url, headers={"User-Agent": "Ardia-custom-source-check/1"})
    if github_token:
        if not url.startswith(f"{API}/releases/tags/"):
            raise ValueError("GitHub authentication is only used for the upstream release API")
        req.add_unredirected_header("Authorization", f"Bearer {github_token}")
    return urlopen(req, timeout=60)


def document(url, github_token=None):
    with request(url, github_token) as response:
        data = response.read(4_000_001)
    if len(data) > 4_000_000:
        raise ValueError("Release metadata exceeds its size limit")
    return data


def discover(github_token=None):
    entries = []
    for item in ET.fromstring(document(APPCAST)).findall("./channel/item"):
        version = (item.findtext("title") or "").strip()
        build = (item.findtext(SPARKLE + "version") or "").strip()
        channel = (item.findtext(SPARKLE + "channel") or "stable").strip()
        if VERSION.fullmatch(version) and BUILD.fullmatch(build) and channel in ("stable", "nightly"):
            entries.append((int(build), version, channel, item))
    if not entries:
        raise ValueError("The appcast has no releases for the Nightly update channel")
    newest = max(entry[0] for entry in entries)
    chosen = [entry for entry in entries if entry[0] == newest]
    if len(chosen) != 1:
        raise ValueError("The appcast repeats the highest build number")
    build, version, channel, item = chosen[0]
    tag = "v" + version
    name = f"Ardia-{version}.zip"
    url = f"{REPO}/releases/download/{tag}/{name}"
    enclosures = [element for element in item.findall("enclosure") if element.get("url") == url]
    if len(enclosures) != 1:
        raise ValueError("The release has no unique official macOS ZIP")
    enclosure = enclosures[0]
    length = enclosure.get("length", "")
    signature = enclosure.get(SPARKLE + "edSignature", "")
    if not BUILD.fullmatch(length) or int(length) > ARCHIVE_MAX or not re.fullmatch(r"[A-Za-z0-9+/]{86}==", signature):
        raise ValueError("Invalid official archive length or signature")

    release = json.loads(document(f"{API}/releases/tags/{tag}", github_token))
    if (release.get("tag_name") != tag or release.get("draft") is not False
            or release.get("prerelease") is not (channel == "nightly")):
        raise ValueError("GitHub and the official Ardia appcast disagree")
    assets = [asset for asset in release["assets"] if asset.get("name") == name]
    if len(assets) != 1:
        raise ValueError("GitHub has no unique matching archive")
    asset = assets[0]
    digest = (asset.get("digest") or "").removeprefix("sha256:")
    if asset.get("digest") != "sha256:" + digest or not SHA.fullmatch(digest):
        raise ValueError("The GitHub archive has no valid SHA-256")
    if asset.get("browser_download_url") != url or asset.get("size") != int(length):
        raise ValueError("The GitHub archive URL or size differs from the appcast")
    return (version, build, url, int(length), digest, signature)


def check_plan(build, digest):
    if (os.environ.get("ARDIA_EXPECTED_BUILD", str(build)) != str(build)
            or os.environ.get("ARDIA_EXPECTED_ARCHIVE", digest) != digest):
        raise ValueError("The upstream build changed after preflight. Run a fresh check.")


def download(url, archive, size):
    received = 0
    with request(url) as response, archive.open("xb") as output:
        for block in iter(lambda: response.read(1024 * 1024), b""):
            received += len(block)
            if received > size:
                raise ValueError("The official download exceeded its declared size")
            output.write(block)


def app_commit(archive, version, build, size, expected_sha, signature):
    digest = hashlib.sha256()
    if archive.stat().st_size != size:
        raise ValueError("The downloaded archive size differs from the official release")
    with archive.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_sha:
        raise ValueError("The downloaded archive hash differs from the official release")
    subprocess.run(["node", str(ROOT / "tools/verify-sparkle.mjs"), str(archive), signature],
                   check=True, timeout=60)
    with zipfile.ZipFile(archive) as zip_file:
        entries = [item for item in zip_file.infolist() if item.filename == "Ardia.app/Contents/Info.plist"]
        if len(entries) != 1 or not 0 < entries[0].file_size <= 1_048_576:
            raise ValueError("The signed ZIP has no unique bounded Info.plist")
        signed = plistlib.loads(zip_file.read(entries[0]))
    commit = signed.get("ArdiaGpuiCommit", "")
    if (signed.get("CFBundleIdentifier") != "com.ardia.browser"
            or signed.get("CFBundleShortVersionString") != version
            or str(signed.get("CFBundleVersion")) != str(build)
            or signed.get("ArdiaMacApp") != "gpui"
            or not isinstance(commit, str) or not COMMIT.fullmatch(commit)):
        raise ValueError("The signed ZIP has an incompatible version or native source revision")
    return commit


def check_customization(git):
    # Inspect the staged tree that will actually be built, including moved files.
    checks = {
        # A borderless page still needs a floating sidebar. Check the consumers
        # as well as the theme, since the tab strip also reads the peek gap.
        "crates/ardia-theme/src": (
            "MIN_PEEK_GAP: f32 = 4.0", "inset.max(MIN_PEEK_GAP)",
        ),
        "crates/ardia-ui/src/window": (
            "width - gap.left - sidebar_width",
            "Rect::new(x, gap.top, sidebar_width, height - gap.top - gap.bottom)",
            "gap.radius.max(ardia_theme::tokens::radius::CONTROL)",
        ),
        "crates/ardia-ui/src/sidebar": ("let radius = c.layout.sidebar_peek_radius();",),
        "crates/ardia-ui/src/live": ("layout.frame.peek.left + peek.w",),
        "crates/ardia-ui/src": (
            'id("docked-sidebar-glass")', 'id("peek-sidebar-glass")',
            "sidebar_peek_motion(reduce)", "Duration::from_millis(100)", "Curve::DockSlide",
            "self.theme != IconTheme::Default", "Settle::Glass(IconTheme::Default) => None",
            "colourful_tile_keeps_its_glyph_and_neutral_backdrop",
        ),
        "crates/ardia-app/src": (
            'info_string("ACStaticBundleIcons").as_deref() == Some("noir-flat")',
            "!platform::static_bundle_icons()", "if !super::changes_the_bundle()",
        ),
    }
    for directory, markers in checks.items():
        for marker in markers:
            try:
                git("grep", "--cached", "-q", "-F", "-e", marker, "--", directory)
            except subprocess.CalledProcessError as error:
                raise ValueError(f"Missing customization in {directory}: {marker}") from error
    assets = "apps/browser/macos/Ardia-macOS/Assets.xcassets"
    icons = git("ls-files", "--stage", "--", f"{assets}/AppIcon-*-dark.imageset/icon.png",
                capture=True).splitlines()
    if (len(icons) != 14 or any(not entry.startswith(b"100644 ") for entry in icons)
            or len({entry.split()[1] for entry in icons}) != 14
            or not any(entry.endswith(b"/AppIcon-noir-flat-dark.imageset/icon.png") for entry in icons)):
        raise ValueError("Expected 14 distinct dark icons including Noir Flat")


def merge_port_across_renames(git, patch, base, release):
    git("checkout", "--quiet", "--detach", base)
    git("apply", "--index", patch)
    tree = git("write-tree", capture=True).decode("ascii").strip()
    revision = git("-c", "user.name=Ardia Release Builder", "-c", "user.email=local@localhost",
                   "commit-tree", tree, "-p", base, "-m", "Apply the approved customization",
                   capture=True).decode("ascii").strip()
    git("restore", "--source=HEAD", "--staged", "--worktree", "--", ".")
    git("checkout", "--quiet", "--detach", release)
    git("-c", "rerere.enabled=false", "cherry-pick", "--no-commit", "--strategy=ort", revision)


def apply_privacy(git):
    if (PRIVACY_PATCH.is_symlink() or not PRIVACY_PATCH.is_file()
            or hashlib.sha256(PRIVACY_PATCH.read_bytes()).hexdigest() != PRIVACY_SHA):
        raise ValueError("Unexpected macOS privacy patch")
    git("apply", "--index", "--3way", PRIVACY_PATCH)
    for path, marker in (
        ("crates/ardia-app/src/telemetry/mod.rs", "crate::webkit::telemetry::set_allowed(false);"),
        ("crates/ardia-telemetry/src/client.rs", "events: false, daily: false"),
        ("crates/ardia-app/src/app_commands.rs", 'if cfg!(target_os = "macos") || !plan.updated'),
    ):
        git("grep", "--cached", "-q", "-F", "-e", marker, "--", path)


def apply_patch(work, commit, version, build, *, publish_token=None):
    source = work / "source"
    source.mkdir()
    env = {
        "PATH": os.environ["PATH"], "HOME": str(work), "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
    }
    base = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "submodule.recurse=false"]

    def git(*args, capture=False, extra_env=None, timeout=300):
        return subprocess.run([*base, *map(str, args)], cwd=source, env={**env, **(extra_env or {})}, timeout=timeout,
                              check=True, stdout=subprocess.PIPE if capture else None).stdout

    def fetch(revision):
        for attempt in range(3):
            try:
                git("-c", "http.version=HTTP/1.1", "fetch", "--quiet", "--depth=1",
                    "--no-tags", REPO + ".git", revision, timeout=720)
                return
            except subprocess.CalledProcessError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)

    git("init", "-q")
    fetch(commit)
    if git("rev-parse", "FETCH_HEAD", capture=True).decode("ascii").strip() != commit:
        raise ValueError("The checked-out source did not match the official signed revision")
    git("checkout", "--quiet", "--detach", commit)
    # Only pre-143 recipes depend on the old favicon.rs filename.
    entry = git("ls-tree", "HEAD", "--", PIN_ICON_RENDERER, capture=True)
    renderer = entry.split()[2].decode("ascii") if entry else None
    if build < 143 and not renderer:
        raise ValueError("Missing legacy pin icon renderer")
    merge_base = None
    recipes = (
        (175, NATIVE_175_PATCH, NATIVE_175_PATCH_SHA, NATIVE_175_BASE),
        (169, NATIVE_169_PATCH, NATIVE_169_PATCH_SHA, NATIVE_169_BASE),
        (164, NATIVE_164_PATCH, NATIVE_164_PATCH_SHA, NATIVE_164_BASE),
        (157, NATIVE_157_PATCH, NATIVE_157_PATCH_SHA, NATIVE_157_BASE),
        (152, NATIVE_152_PATCH, NATIVE_152_PATCH_SHA, NATIVE_152_BASE),
        (151, NATIVE_151_PATCH, NATIVE_151_PATCH_SHA, NATIVE_151_BASE),
        (143, NATIVE_143_PATCH, NATIVE_143_PATCH_SHA, NATIVE_143_BASE),
    )
    if build >= 143:
        pinned, patch, expected, previous = next(row for row in recipes if row[0] <= build)
        if build == pinned and commit != previous:
            raise ValueError("The signed source revision for a reviewed build has changed")
        if build > pinned:
            merge_base = previous
    elif renderer == UPSTREAM_PIN_ICON_BLOB:
        patch, expected = REBASED_PATCH, REBASED_PATCH_SHA
    else:
        patch, expected = PATCH, PATCH_SHA
    if not patch.is_file() or patch.is_symlink() or hashlib.sha256(patch.read_bytes()).hexdigest() != expected:
        raise ValueError(f"The saved customization {patch.name} has an unexpected SHA-256 or path")
    application_method = "exact"
    try:
        git("apply", "--check", "--index", patch)
    except subprocess.CalledProcessError:
        if merge_base is None:
            raise
        fetch(merge_base)
        if git("rev-parse", "FETCH_HEAD", capture=True).decode("ascii").strip() != merge_base:
            raise ValueError("The patch base did not match its pinned upstream revision")
        try:
            if build > 164:
                merge_port_across_renames(git, patch, merge_base, commit)
            else:
                git("apply", "--3way", "--index", patch)
        except subprocess.CalledProcessError as error:
            conflicts = git("diff", "--name-only", "--diff-filter=U", capture=True)
            if conflicts:
                raise ValueError(
                    f"Customizations need a port for Ardia {version} build {build}:\n"
                    + conflicts.decode("utf-8").rstrip()
                ) from error
            raise
        if git("ls-files", "--unmerged", capture=True):
            raise ValueError("The three-way customization merge still has unresolved files")
        application_method = "rename-aware-three-way" if build > 164 else "three-way"
    else:
        git("apply", "--index", patch)
    if build >= 151:
        if (not NATIVE_143_PATCH.is_file() or NATIVE_143_PATCH.is_symlink()
                or hashlib.sha256(NATIVE_143_PATCH.read_bytes()).hexdigest() != NATIVE_143_PATCH_SHA):
            raise ValueError("The shared dark icon patch has an unexpected SHA-256 or path")
        artwork = "--include=apps/browser/macos/Ardia-macOS/Assets.xcassets/AppIcon-*-dark.imageset/*"
        git("apply", "--check", "--index", artwork, NATIVE_143_PATCH)
        git("apply", "--index", artwork, NATIVE_143_PATCH)
    if build >= 177:
        apply_privacy(git)
    git("diff", "--cached", "--check")
    if build >= 175:
        check_customization(git)
    diff = git("diff", "--cached", "--binary", "--full-index", "--no-ext-diff",
               "--no-textconv", capture=True)
    if not diff:
        raise ValueError("The customization produced an empty source patch")
    commit_time = git("show", "-s", "--format=%ct", commit, capture=True).decode("ascii").strip()
    if not re.fullmatch(r"[0-9]{1,12}", commit_time):
        raise ValueError("Invalid official commit timestamp")
    identity = {
        f"GIT_{kind}_{field}": value
        for kind in ("AUTHOR", "COMMITTER")
        for field, value in (
            ("NAME", "github-actions[bot]"),
            ("EMAIL", "41898282+github-actions[bot]@users.noreply.github.com"),
            ("DATE", f"@{commit_time} +0000"),
        )
    }
    # Publish a standalone source snapshot. The shallow official checkout
    # has no history to push, and a release snapshot doesn't run upstream CI.
    git("rm", "-q", "-r", "--cached", "--ignore-unmatch", "--", ".github/workflows")
    tree = git("write-tree", capture=True).decode("ascii").strip()
    revision = git("commit-tree", tree, "-m",
                   f"Ardia {version} build {build} with macOS customizations",
                   "-m", f"Upstream application commit {commit}\nCustomization SHA-256 {expected}",
                   capture=True, extra_env=identity).decode("ascii").strip()
    branch = f"customized/v{version}-{build}-{revision[:12]}"
    if publish_token:
        # An ordinary, non-forced push is idempotent for the same tree. It
        # cannot replace an unrelated commit at this release-specific ref.
        value = base64.b64encode(f"x-access-token:{publish_token}".encode()).decode()
        git("push", "--no-verify", FORK, f"{revision}:refs/heads/{branch}", extra_env={
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{FORK}.extraheader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {value}",
        })
    return diff, patch.name, expected, renderer, revision, branch, application_method


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--official-archive", type=Path, help="use an already downloaded official ZIP")
    parser.add_argument("--publish-source", action="store_true",
                        help="push a validated release-specific source branch from GitHub Actions")
    args = parser.parse_args()
    token = os.environ.pop("ARDIA_GITHUB_TOKEN", None)
    if args.publish_source and (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("GITHUB_REPOSITORY", "").casefold() != "irus13/ardia"
        or os.environ.get("GITHUB_REF") != "refs/heads/customization-updates"
        or not token
    ):
        parser.error("Source publication requires the customization-updates workflow on iRus13/ardia")
    with tempfile.TemporaryDirectory(prefix="ardia-source-check-") as temp:
        work = Path(temp)
        version, build, url, size, digest, signature = discover(token)
        check_plan(build, digest)
        archive = args.official_archive or work / "official.zip"
        if args.official_archive is None:
            download(url, archive, size)
        source = app_commit(archive, version, build, size, digest, signature)
        patch, recipe, recipe_sha, renderer, revision, branch, application_method = apply_patch(
            work, source, version, build, publish_token=token if args.publish_source else None,
        )
    args.output.mkdir(mode=0o700)
    (args.output / "candidate.patch").write_bytes(patch)
    report = {
        "version": version, "build": build, "official_archive_sha256": digest,
        "official_sparkle_signature": "verified", "application_commit": source,
        "saved_patch": recipe, "saved_patch_sha256": recipe_sha,
        "pin_icon_renderer_blob": renderer, "candidate_patch_sha256": hashlib.sha256(patch).hexdigest(),
        "patch_application": "passed", "application_method": application_method,
        "customized_commit": revision,
        "source_branch": branch if args.publish_source else None,
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Applied {recipe} to official Ardia {version} (build {build}, source {source}).")


if __name__ == "__main__":
    main()
