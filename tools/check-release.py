"""Apply the saved macOS customization to the latest authenticated Ardia nightly."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import subprocess
import tempfile
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parent.parent
PATCH = ROOT / "patches/native-macos.patch"
PATCH_SHA = "d0c14f582c364590bcaa5eb896ea82f0a058774ee7dc6da5ebd3e3be2fb72c76"
REBASED_PATCH = ROOT / "patches/native-macos-with-upstream-pin-icons.patch"
REBASED_PATCH_SHA = "93ae4cd3b07a4aa7a3c3ab4e27ec09e7203482f265e6d52fd3a670399cb94a46"
# The rebased recipe leaves pinned-site symbols to this reviewed upstream renderer.
PIN_ICON_RENDERER = "crates/ardia-ui/src/primitives/favicon.rs"
UPSTREAM_PIN_ICON_BLOB = "09dc7fef142c350bfc303b9300f8e82609a42546"
REPO = "https://github.com/ardia-browser/ardia"
API = "https://api.github.com/repos/ardia-browser/ardia"
APPCAST = "https://ardia.dev/appcast.xml"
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


def apply_patch(work, commit):
    source = work / "source"
    source.mkdir()
    env = {
        "PATH": os.environ["PATH"], "HOME": str(work), "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull, "GIT_TERMINAL_PROMPT": "0",
    }
    base = ["git", "-c", "core.hooksPath=" + os.devnull, "-c", "submodule.recurse=false"]

    def git(*args, capture=False):
        return subprocess.run([*base, *map(str, args)], cwd=source, env=env, timeout=180,
                              check=True, stdout=subprocess.PIPE if capture else None).stdout

    git("init", "-q")
    git("fetch", "--quiet", "--depth=1", "--no-tags", REPO + ".git", commit)
    if git("rev-parse", "FETCH_HEAD", capture=True).decode("ascii").strip() != commit:
        raise ValueError("The checked-out source did not match the official signed revision")
    git("checkout", "--quiet", "--detach", commit)
    renderer = git("rev-parse", "--verify", f"HEAD:{PIN_ICON_RENDERER}", capture=True).decode("ascii").strip()
    if renderer == UPSTREAM_PIN_ICON_BLOB:
        patch, expected = REBASED_PATCH, REBASED_PATCH_SHA
    else:
        patch, expected = PATCH, PATCH_SHA
    if not patch.is_file() or patch.is_symlink() or hashlib.sha256(patch.read_bytes()).hexdigest() != expected:
        raise ValueError(f"The saved customization {patch.name} has an unexpected SHA-256 or path")
    git("apply", "--check", "--index", patch)
    git("apply", "--index", patch)
    diff = git("diff", "--cached", "--binary", "--full-index", "--no-ext-diff",
               "--no-textconv", capture=True)
    if not diff:
        raise ValueError("The customization produced an empty source patch")
    return diff, patch.name, expected, renderer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--official-archive", type=Path, help="use an already downloaded official ZIP")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="ardia-source-check-") as temp:
        work = Path(temp)
        version, build, url, size, digest, signature = discover(os.environ.pop("ARDIA_GITHUB_TOKEN", None))
        archive = args.official_archive or work / "official.zip"
        if args.official_archive is None:
            download(url, archive, size)
        source = app_commit(archive, version, build, size, digest, signature)
        patch, recipe, recipe_sha, renderer = apply_patch(work, source)
    args.output.mkdir(mode=0o700)
    (args.output / "candidate.patch").write_bytes(patch)
    report = {
        "version": version, "build": build, "official_archive_sha256": digest,
        "official_sparkle_signature": "verified", "application_commit": source,
        "saved_patch": recipe, "saved_patch_sha256": recipe_sha,
        "pin_icon_renderer_blob": renderer, "candidate_patch_sha256": hashlib.sha256(patch).hexdigest(),
        "patch_application": "passed",
    }
    (args.output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"Applied {recipe} to official Ardia {version} (build {build}, source {source}).")


if __name__ == "__main__":
    main()
