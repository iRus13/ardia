"""Package a verified macOS build, preserving the installed custom update channel."""
import hashlib
import json
from pathlib import Path
import plistlib
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

CHECK = runpy.run_path(str(Path(__file__).with_name("check-release.py")))
ROOT = CHECK["ROOT"]
NS = CHECK["SPARKLE"]
APPCAST = "https://raw.githubusercontent.com/iRus13/ardia/customization-updates/appcast.xml"
PUBLIC_KEY = "JwJT4FYAaLK0aGrghZkM7UKJTd0WpKoxFubJLXuuL+8="
RELEASES = "https://github.com/iRus13/ardia/releases/download"
INFO = Path("Contents/Info.plist")
EXE = Path("Contents/MacOS/Ardia")
RESOURCES = Path("Contents/Resources")
FRAMEWORKS = Path("Contents/Frameworks")


def run(*args, capture=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None,
                          timeout=240).stdout


def strict(app, team):
    run("/usr/bin/codesign", "--verify", "--deep", "--strict",
        "--requirement", f'=anchor apple generic and certificate leaf[subject.OU] = "{team}"', app)


def verify_custom(path, *args):
    run("node", ROOT / "tools/verify-custom-sparkle.mjs", path, *args)


def read_channel(feed):
    verify_custom(feed)
    items = ET.parse(feed).findall("./channel/item")
    if not items:
        raise ValueError("The signed custom feed is empty")
    item = max(items, key=lambda node: int(node.findtext(NS + "version")))
    version, build = item.findtext(NS + "shortVersionString"), int(item.findtext(NS + "version"))
    enclosure = item.find("enclosure")
    expected = f"{RELEASES}/custom-v{version}/Ardia-{version}-custom.zip"
    if not CHECK["VERSION"].fullmatch(version or "") or enclosure is None or enclosure.get("url") != expected:
        raise ValueError("Unexpected custom release metadata")
    length = int(enclosure.get("length"))
    if not 0 < length <= CHECK["ARCHIVE_MAX"]:
        raise ValueError("Unexpected custom archive size")
    return version, build, expected, length, enclosure.get(NS + "edSignature")


def sign_chromium(app, signing_files, sign):
    framework = app / FRAMEWORKS / "Chromium Framework.framework"
    current = (framework / "Versions/Current").resolve()
    if framework.resolve() not in current.parents:
        raise ValueError("Unexpected Chromium framework layout")
    for dylib in sorted((current / "Libraries").glob("*.dylib")):
        run(*sign, dylib)
    for helper in sorted((current / "Helpers").glob("*.app")):
        kind = ("renderer" if helper.name.endswith("Renderer).app") else
                "gpu" if helper.name.endswith("GPU).app") else None)
        if kind:
            run(*sign, "--options", "restrict,kill,runtime", "--entitlements",
                signing_files / f"{kind}.entitlements", helper)
        else:
            run(*sign, "--options", "restrict,library,kill,runtime", helper)
    for name in ("chrome_crashpad_handler", "app_mode_loader", "web_app_shortcut_copier"):
        path = current / "Helpers" / name
        if path.is_file():
            identifier = ["--identifier", "com.ardia.browser.web_app_shortcut_copier"] if name.startswith("web_") else []
            run(*sign, "--options", "restrict,library,kill,runtime", *identifier, path)
    run(*sign, framework)


def package(candidate, output, sparkle, sparkle_key, keychain, identity):
    report = json.loads((candidate / "report.json").read_text())
    version, build, url, size, digest, signature = CHECK["discover"]()
    if (version, build, digest) != (report["version"], report["build"], report["official_archive_sha256"]):
        raise ValueError("Upstream changed after the build. Start a fresh workflow run.")
    executable = candidate / "Ardia"
    if executable.is_symlink() or run("/usr/bin/lipo", "-archs", executable, capture=True).strip() != b"arm64":
        raise ValueError("Unexpected candidate executable")
    with tempfile.TemporaryDirectory(prefix="ardia-packaging-") as folder:
        work = Path(folder)
        official = work / "official.zip"
        CHECK["download"](url, official, size)
        commit = CHECK["app_commit"](official, version, build, size, digest, signature)
        patch, _, _, _, customized, _, _ = CHECK["apply_patch"](work, commit, version, build)
        if (commit != report["application_commit"] or customized != report["customized_commit"]
                or patch != (candidate / "candidate.patch").read_bytes()):
            raise ValueError("Build source evidence does not match the verified customization")
        baseline = work / "appcast.xml"
        baseline.write_bytes(CHECK["document"](APPCAST))
        _, old_build, old_url, old_size, old_signature = read_channel(baseline)
        if old_build > build:
            raise ValueError("The custom feed advanced during the build")
        previous = work / "previous.zip"
        CHECK["download"](old_url, previous, old_size)
        if previous.stat().st_size != old_size:
            raise ValueError("Incorrect custom archive size")
        verify_custom(previous, old_signature)

        run("/usr/bin/ditto", "-x", "-k", previous, work / "baseline")
        prior = work / "baseline/Ardia.app"
        strict(prior, "427N5X4FWU")
        run("/usr/bin/ditto", "-x", "-k", official, work / "package")
        app = work / "package/Ardia.app"
        strict(app, "U5L5T3NGVV")
        prior_info = plistlib.loads((prior / INFO).read_bytes())
        if (prior_info["CFBundleIdentifier"], prior_info["SUFeedURL"], prior_info["SUPublicEDKey"]) != (
            "com.ardia.browser", APPCAST, PUBLIC_KEY
        ):
            raise ValueError("The previous release uses different updater trust")
        (app / "Contents/embedded.provisionprofile").unlink(missing_ok=True)
        shutil.copyfile(executable, app / EXE)
        if b"path @executable_path/../Frameworks " not in run("/usr/bin/otool", "-l", app / EXE, capture=True):
            run("/usr/bin/install_name_tool", "-add_rpath", "@executable_path/../Frameworks", app / EXE)
        source = work / "source"
        icons = sorted((source / "apps/browser/macos/Ardia-macOS/Assets.xcassets").glob("AppIcon-*-dark.imageset/icon.png"))
        if len(icons) != 14:
            raise ValueError("The custom dark artwork is incomplete")
        for icon in icons:
            name = icon.parent.stem + ".png"
            if icon.read_bytes() != (prior / RESOURCES / name).read_bytes():
                raise ValueError(f"Custom artwork changed: {name}")
            shutil.copyfile(icon, app / RESOURCES / name)
        shutil.copyfile(prior / RESOURCES / "AppIcon.icns", app / RESOURCES / "AppIcon.icns")
        shutil.rmtree(app / FRAMEWORKS / "Sparkle.framework")
        run("/usr/bin/ditto", prior / FRAMEWORKS / "Sparkle.framework", app / FRAMEWORKS / "Sparkle.framework")

        info = plistlib.loads((app / INFO).read_bytes())
        for key in ("CFBundleIconFile", "ACStaticBundleIcons", "SUFeedURL", "SUPublicEDKey",
                    "SURequireSignedFeed", "SUVerifyUpdateBeforeExtraction",
                    "SUEnableAutomaticChecks", "SUAutomaticallyUpdate"):
            info[key] = prior_info[key]
        info.pop("CFBundleIconName", None)
        info.pop("ACCustomUpdateMode", None)
        (app / INFO).write_bytes(plistlib.dumps(info))
        entitlements = work / "Ardia.entitlements"
        entitlements.write_bytes(run("/usr/bin/codesign", "-d", "--entitlements", ":-", prior, capture=True))
        sign = ["/usr/bin/codesign", "--force", "--keychain", keychain, "--sign", identity, "--timestamp=none"]
        sign_chromium(app, source / "packages/ardiacore/scripts/signing", sign)
        run(*sign, "--options", "runtime", "--entitlements", entitlements, app)
        strict(app, "427N5X4FWU")
        if run("/usr/bin/codesign", "-d", "--entitlements", ":-", app, capture=True) != entitlements.read_bytes():
            raise ValueError("The new app's entitlements differ from the installed channel")

        output.mkdir()
        archive = output / f"Ardia-{version}-custom.zip"
        run("/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, archive)
        run("/usr/bin/ditto", "-x", "-k", archive, work / "verified")
        strict(work / "verified/Ardia.app", "427N5X4FWU")
        signer = [sparkle, "--ed-key-file", sparkle_key]
        signature = run(*signer, "-p", archive, capture=True).decode().strip()
        if not re.fullmatch(r"[A-Za-z0-9+/]{86}==", signature):
            raise ValueError("Sparkle returned an invalid archive signature")
        verify_custom(archive, signature)
        ET.register_namespace("sparkle", NS[1:-1])
        feed = ET.Element("rss", version="2.0")
        channel = ET.SubElement(feed, "channel")
        ET.SubElement(channel, "title").text = "Customized Ardia Nightly"
        ET.SubElement(channel, "link").text = "https://github.com/iRus13/ardia"
        ET.SubElement(channel, "description").text = "Signed updates for the customized macOS build."
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = f"Ardia {version}"
        ET.SubElement(item, NS + "version").text = str(build)
        ET.SubElement(item, NS + "shortVersionString").text = version
        ET.SubElement(item, NS + "minimumSystemVersion").text = info["LSMinimumSystemVersion"]
        if "-nightly." in version:
            ET.SubElement(item, NS + "channel").text = "nightly"
        ET.SubElement(item, "enclosure", {"url": f"{RELEASES}/custom-v{version}/{archive.name}",
                                         "length": str(archive.stat().st_size),
                                         "type": "application/octet-stream", NS + "edSignature": signature})
        feed_path = output / "appcast.xml"
        ET.ElementTree(feed).write(feed_path, encoding="utf-8", xml_declaration=True)
        run(*signer, feed_path)
        read_channel(feed_path)


if __name__ == "__main__":
    candidate, output, sparkle, sparkle_key, keychain = map(Path, sys.argv[1:6])
    package(candidate, output, sparkle, sparkle_key, keychain, sys.argv[6])
