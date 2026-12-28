"""Package a Developer ID release for the custom Sparkle channel without running candidate code."""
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
CHANNEL = {
    "CFBundleIconFile": "AppIcon.icns", "ACStaticBundleIcons": "noir-flat",
    "SUFeedURL": APPCAST, "SUPublicEDKey": PUBLIC_KEY, "SURequireSignedFeed": True,
    "SUVerifyUpdateBeforeExtraction": True, "SUSignedFeedFailureExpirationInterval": 0,
    "SUEnableAutomaticChecks": True, "SUAutomaticallyUpdate": True,
}
# These are reviewed, unrestricted capabilities. Never reuse another team's
# provisioning profile, keychain groups, or signed application identifier.
APP_ENTITLEMENTS = {"com.apple.security." + name: True for name in (
    "automation.apple-events", "device.audio-input", "device.bluetooth", "device.camera",
    "device.usb", "personal-information.location",
)}
JIT_ENTITLEMENTS = {"com.apple.security.cs.allow-jit": True}
SPARKLE_ENTITLEMENTS = {"com.apple.application-identifier": "org.sparkle-project.Sparkle.Autoupdate"}


def run(*args, capture=False, timeout=240, quiet=False):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.DEVNULL if quiet else None, timeout=timeout).stdout


def strict(app, team):
    if not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Invalid Developer ID team")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict",
        "--requirement", f'=anchor apple generic and certificate leaf[subject.OU] = "{team}" '
        'and certificate 1[field.1.2.840.113635.100.6.2.6] exists '
        'and certificate leaf[field.1.2.840.113635.100.6.1.13] exists', app)


def verify_custom(path, *args):
    run("node", ROOT / "tools/verify-custom-sparkle.mjs", path, *args)


def read_channel(feed):
    verify_custom(feed)
    items = ET.parse(feed).findall("./channel/item")
    if len(items) != 1 or not CHECK["BUILD"].fullmatch(items[0].findtext(NS + "version") or ""):
        raise ValueError("Expected one signed custom release")
    item = items[0]
    version, build = item.findtext(NS + "shortVersionString"), int(item.findtext(NS + "version"))
    enclosure = item.find("enclosure")
    expected = f"{RELEASES}/custom-v{version}/Ardia-{version}-custom.zip"
    if (not CHECK["VERSION"].fullmatch(version or "") or len(item.findall("enclosure")) != 1
            or enclosure.get("url") != expected
            or not re.fullmatch(r"[A-Za-z0-9+/]{86}==", enclosure.get(NS + "edSignature", ""))):
        raise ValueError("Unexpected custom release metadata")
    length = int(enclosure.get("length"))
    if not 0 < length <= CHECK["ARCHIVE_MAX"]:
        raise ValueError("Unexpected custom archive size")
    return version, build, expected, length, enclosure.get(NS + "edSignature")


def reviewed_file(root, relative):
    path = root / relative
    if not path.is_file() or path.resolve() != root.resolve() / relative:
        raise ValueError(f"Expected regular file at {relative}")
    return path


def signing_inputs(source, work):
    # Compare authenticated source to the allowlist and generate clean plists.
    # Only these generated copies are ever passed to codesign.
    helpers = Path("packages/ardiacore/scripts/signing")
    for path, expected in (
        (Path("crates/ardia-app/resources/Ardia.entitlements"), APP_ENTITLEMENTS),
        (helpers / "renderer.entitlements", JIT_ENTITLEMENTS),
        (helpers / "gpu.entitlements", JIT_ENTITLEMENTS),
    ):
        actual = plistlib.loads(reviewed_file(source, path).read_bytes())
        if actual != expected or any(value is not True for value in actual.values()):
            raise ValueError(f"Review changed entitlements in {path}")
        (work / path.name).write_bytes(plistlib.dumps(expected))
    (work / "Autoupdate.entitlements").write_bytes(plistlib.dumps(SPARKLE_ENTITLEMENTS))


def require_entitlements(code, expected):
    data = run("/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", code, capture=True, quiet=True)
    if (plistlib.loads(data) if data else {}) != expected:
        raise ValueError(f"Unexpected signed entitlements on {code.name}")


def install_artwork(source, app, work):
    assets = Path("apps/browser/macos/Ardia-macOS/Assets.xcassets")
    icons = sorted((source / assets).glob("AppIcon-*-dark.imageset/icon.png"))
    if len(icons) != 14:
        raise ValueError("Expected all 14 reviewed dark icon variants")
    resources = app / RESOURCES
    for icon in icons:
        reviewed_file(source, icon.relative_to(source))
        shutil.copyfile(icon, resources / f"{icon.parent.stem}.png")
    iconset = work / "Noir.iconset"
    iconset.mkdir()
    png = resources / "AppIcon-noir-flat-dark.png"
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            suffix = "@2x" if scale == 2 else ""
            run("/usr/bin/sips", "-z", str(size * scale), str(size * scale), png, "--out",
                iconset / f"icon_{size}x{size}{suffix}.png", capture=True)
    run("/usr/bin/iconutil", "-c", "icns", iconset, "-o", resources / "AppIcon.icns")


def sign_sparkle(app, signing_files, sign):
    framework = app / FRAMEWORKS / "Sparkle.framework"
    current = (framework / "Versions/Current").resolve()
    if framework.resolve() not in current.parents:
        raise ValueError("Unexpected Sparkle framework layout")
    for relative in ("XPCServices/Downloader.xpc", "XPCServices/Installer.xpc", "Updater.app", "Autoupdate"):
        code = current / relative
        expected = SPARKLE_ENTITLEMENTS if relative == "Autoupdate" else {}
        require_entitlements(code, expected)
        extra = ["--entitlements", signing_files / "Autoupdate.entitlements"] if expected else []
        run(*sign, "--options", "runtime", "--preserve-metadata=identifier", *extra, code)
        require_entitlements(code, expected)
    run(*sign, "--options", "runtime", framework)


def sign_chromium(app, signing_files, sign):
    framework = app / FRAMEWORKS / "Chromium Framework.framework"
    current = (framework / "Versions/Current").resolve()
    if framework.resolve() not in current.parents:
        raise ValueError("Unexpected Chromium framework layout")
    for dylib in sorted((current / "Libraries").glob("*.dylib")):
        run(*sign, "--options", "runtime", dylib)
    for helper in sorted((current / "Helpers").glob("*.app")):
        kind = ("renderer" if helper.name.endswith("Renderer).app") else
                "gpu" if helper.name.endswith("GPU).app") else None)
        if kind:
            run(*sign, "--options", "restrict,kill,runtime", "--entitlements",
                signing_files / f"{kind}.entitlements", helper)
        else:
            run(*sign, "--options", "restrict,library,kill,runtime", helper)
        require_entitlements(helper, JIT_ENTITLEMENTS if kind else {})
    for name in ("chrome_crashpad_handler", "app_mode_loader", "web_app_shortcut_copier"):
        path = current / "Helpers" / name
        if path.is_file():
            identifier = ["--identifier", "com.ardia.browser.web_app_shortcut_copier"] if name.startswith("web_") else []
            run(*sign, "--options", "restrict,library,kill,runtime", *identifier, path)
    run(*sign, "--options", "runtime", framework)


def zip_app(app, target):
    run("/usr/bin/ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, target)


def verify_distribution(app, team, info):
    strict(app, team)
    require_entitlements(app, APP_ENTITLEMENTS)
    if plistlib.loads((app / INFO).read_bytes()) != info:
        raise ValueError("The packaged app's metadata changed")
    run("/usr/bin/xcrun", "stapler", "validate", app)
    run("/usr/sbin/spctl", "--assess", "--type", "execute", "--verbose=4", app)


def create_image(app, work, image):
    contents = work / "installer"
    contents.mkdir()
    run("/usr/bin/ditto", app, contents / "Ardia.app")
    (contents / "Applications").symlink_to("/Applications")
    run("/usr/bin/hdiutil", "create", "-volname", "Ardia Custom", "-fs", "HFS+",
        "-format", "UDZO", "-srcfolder", contents, image, timeout=600)


def check_image(image, work, check_app):
    run("/usr/bin/hdiutil", "verify", image)
    mount = work / "mounted"
    mount.mkdir()
    run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-mountpoint", mount, image)
    try:
        if (mount / "Applications").readlink() != Path("/Applications"):
            raise ValueError("Incorrect Applications shortcut")
        check_app(mount / "Ardia.app")
    finally:
        run("/usr/bin/hdiutil", "detach", mount)


def submit_for_notarization(submission, notary_key, key_id, issuer):
    result = json.loads(run("/usr/bin/xcrun", "notarytool", "submit", submission, "--key", notary_key,
                            "--key-id", key_id, "--issuer", issuer, "--wait", "--timeout", "30m",
                            "--output-format", "json", capture=True, timeout=2100))
    if result.get("status") != "Accepted":
        raise ValueError("Apple did not accept the notarization submission")


def notarize(app, work, team, info, notary_key, key_id, issuer):
    submission = work / "notarize.zip"
    zip_app(app, submission)
    submit_for_notarization(submission, notary_key, key_id, issuer)
    run("/usr/bin/xcrun", "stapler", "staple", app)
    verify_distribution(app, team, info)


def package(candidate, output, sparkle, sparkle_key, keychain, identity, team, notary_key, key_id, issuer):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", identity) or not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Expected a pinned Developer ID certificate and team")
    report = json.loads(reviewed_file(candidate, "report.json").read_text())
    version, build, url, size, digest, signature = CHECK["discover"]()
    if (version, build, digest) != (report["version"], report["build"], report["official_archive_sha256"]):
        raise ValueError("Upstream changed after the build. Start a fresh workflow run.")
    executable = reviewed_file(candidate, "Ardia")
    if (hashlib.sha256(executable.read_bytes()).hexdigest() != report["executable_sha256"]
            or run("/usr/bin/lipo", "-archs", executable, capture=True).strip() != b"arm64"):
        raise ValueError("Unexpected candidate executable")
    with tempfile.TemporaryDirectory(prefix="ardia-packaging-") as folder:
        work = Path(folder)
        official = work / "official.zip"
        CHECK["download"](url, official, size)
        commit = CHECK["app_commit"](official, version, build, size, digest, signature)
        patch, recipe, patch_sha, _, customized, _, method = CHECK["apply_patch"](work, commit, version, build)
        if (commit != report["application_commit"] or customized != report["customized_commit"]
                or (recipe, patch_sha, method) != (report["saved_patch"], report["saved_patch_sha256"],
                                                   report["application_method"])
                or hashlib.sha256(patch).hexdigest() != report["combined_patch_sha256"]
                or patch != reviewed_file(candidate, "candidate.patch").read_bytes()):
            raise ValueError("Build source evidence does not match the verified customization")
        baseline = work / "appcast.xml"
        baseline.write_bytes(CHECK["document"](APPCAST))
        if build <= max(read_channel(baseline)[1], read_channel(ROOT / "appcast.xml")[1]):
            raise ValueError("The candidate must advance the signed custom feed")

        # Start only from the authenticated official archive. Never copy an
        # earlier custom binary, Sparkle framework, icon, or signing privilege.
        run("/usr/bin/ditto", "-x", "-k", official, work / "package")
        app = work / "package/Ardia.app"
        if app.is_symlink() or any(not link.resolve().is_relative_to(app.resolve())
                                   for link in app.rglob("*") if link.is_symlink()):
            raise ValueError("Bundle link escapes the official app")
        strict(app, "U5L5T3NGVV")
        info_path = reviewed_file(app, INFO)
        info = plistlib.loads(info_path.read_bytes())
        if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"], str(info["CFBundleVersion"]),
                info["ArdiaGpuiCommit"]) != ("com.ardia.browser", version, str(build), commit):
            raise ValueError("Extracted app differs from the verified official metadata")
        (app / "Contents/embedded.provisionprofile").unlink(missing_ok=True)
        shutil.copyfile(executable, reviewed_file(app, EXE))
        (app / EXE).chmod(0o755)
        if b"path @executable_path/../Frameworks " not in run("/usr/bin/otool", "-l", app / EXE, capture=True):
            run("/usr/bin/install_name_tool", "-add_rpath", "@executable_path/../Frameworks", app / EXE)
        source = work / "source"
        signing_inputs(source, work)
        install_artwork(source, app, work)
        info.update(CHANNEL)
        for key in ("CFBundleIconName", "ACCustomUpdateMode", "ACLocalBuildDigest"):
            info.pop(key, None)
        info_path.write_bytes(plistlib.dumps(info))
        sign = ["/usr/bin/codesign", "--force", "--keychain", keychain, "--sign", identity, "--timestamp"]
        sign_chromium(app, work, sign)
        sign_sparkle(app, work, sign)
        for name in ("libardia_translate.dylib", "libardia_popovers.dylib"):
            run(*sign, "--options", "runtime", reviewed_file(app, FRAMEWORKS / name))
        run(*sign, "--options", "runtime", "--entitlements", work / "Ardia.entitlements", app)
        strict(app, team)
        require_entitlements(app, APP_ENTITLEMENTS)
        notarize(app, work, team, info, notary_key, key_id, issuer)

        # A notarized ZIP cannot be stapled. Create a fresh ZIP from the
        # stapled app, then assess exactly what the end user would unpack.
        output.mkdir()
        image = output / "Ardia-Custom.dmg"
        create_image(app, work, image)
        run(*sign, image)
        submit_for_notarization(image, notary_key, key_id, issuer)
        run("/usr/bin/xcrun", "stapler", "staple", image)
        run("/usr/bin/xcrun", "stapler", "validate", image)
        run("/usr/bin/codesign", "--verify", "--strict", image)
        run("/usr/sbin/spctl", "--assess", "--type", "open", "--context", "context:primary-signature", image)
        check_image(image, work, lambda mounted: verify_distribution(mounted, team, info))

        archive = output / f"Ardia-{version}-custom.zip"
        zip_app(app, archive)
        run("/usr/bin/ditto", "-x", "-k", archive, work / "verified")
        verify_distribution(work / "verified/Ardia.app", team, info)
        signer = [sparkle, "--ed-key-file", sparkle_key]
        image_signature = run(*signer, "-p", image, capture=True, quiet=True).decode().strip()
        verify_custom(image, image_signature)
        (output / "installer.sig").write_text(image_signature, encoding="ascii")
        signature = run(*signer, "-p", archive, capture=True, quiet=True).decode().strip()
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
        run(*signer, feed_path, capture=True, quiet=True)
        if read_channel(feed_path) != (version, build, f"{RELEASES}/custom-v{version}/{archive.name}",
                                       archive.stat().st_size, signature):
            raise ValueError("The signed appcast differs from the verified archive")


if __name__ == "__main__":
    candidate, output, sparkle, sparkle_key, keychain = map(Path, sys.argv[1:6])
    package(candidate, output, sparkle, sparkle_key, keychain, *sys.argv[6:])
