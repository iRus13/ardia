"""Publish a verified Ardia archive and then advance the existing signed appcast."""
import base64
from contextlib import closing
import hashlib
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode


PACKAGER = runpy.run_path(str(Path(__file__).with_name("package-macos-candidate.py")))
REPO = "/repos/iRus13/ardia"
BRANCH = "customization-updates"
FEED = f"{REPO}/contents/appcast.xml"
RELEASES = f"{REPO}/releases"
LIMIT = 4_000_000


class GitHubError(Exception):
    def __init__(self, status, method, path):
        super().__init__(f"GitHub returned {status} for {method} {path.split('?')[0]}")
        self.status = status


def request(method, path, token=None, value=None, *, archive=None):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Ardia Release",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = "Bearer " + token
    host = "uploads.github.com" if archive else "api.github.com"
    with closing(HTTPSConnection(host, timeout=120)) as connection:
        if archive:
            mime = "application/x-apple-diskimage" if archive.suffix == ".dmg" else "application/zip"
            headers.update({"Content-Type": mime, "Content-Length": str(archive.stat().st_size)})
            with archive.open("rb") as source:
                connection.request(method, path, source, headers)
        else:
            body = json.dumps(value).encode() if value is not None else None
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body, headers)
        response = connection.getresponse()
        if response.status not in (200, 201):
            raise GitHubError(response.status, method, path)
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("GitHub response exceeded its size limit")
        return json.loads(data)


def read_live_feed(path, token=None):
    body = request("GET", f"{FEED}?ref={BRANCH}", token)
    if body["encoding"] != "base64":
        raise ValueError("GitHub returned an unexpected feed representation")
    data = base64.b64decode("".join(body["content"].splitlines()), validate=True)
    path.write_bytes(data)
    return body["sha"], PACKAGER["read_channel"](path)[1]


def archive_matches(release, archive, expected_url, checksum):
    assets = [asset for asset in release["assets"] if asset["name"] == archive.name]
    if not assets:
        return False
    if len(assets) != 1:
        raise ValueError("The release contains duplicate assets")
    asset = assets[0]
    if (asset["state"], asset["digest"], asset["size"]) != ("uploaded", f"sha256:{checksum}", archive.stat().st_size):
        raise ValueError("The release already contains different archive bytes")
    if not release["draft"] and asset["browser_download_url"] != expected_url:
        raise ValueError("The public asset URL differs from the signed feed")
    return True


def archive_digest(archive):
    with archive.open("rb") as data:
        digest = hashlib.sha256()
        for chunk in iter(lambda: data.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def require_current_revision(token, commit):
    head = request("GET", f"{REPO}/git/ref/heads/{BRANCH}", token)
    if head["object"]["sha"] != commit:
        raise ValueError("The customization branch advanced. Run the latest workflow before publishing.")


def verify_public_archive(tag_path, archive, url, length, checksum, signature):
    # A newly published asset can take a few seconds to reach the public download service.
    # No workflow token is sent to the download URL. Never retry a verification mismatch.
    for delay in (0, 3, 10, 30):
        time.sleep(delay)
        try:
            public = request("GET", tag_path)
            if public["draft"] or not archive_matches(public, archive, url, checksum):
                continue
            with tempfile.TemporaryDirectory(prefix="ardia-public-") as folder:
                downloaded = Path(folder) / archive.name
                PACKAGER["CHECK"]["download"](url, downloaded, length)
                if downloaded.stat().st_size != length or archive_digest(downloaded) != checksum:
                    raise ValueError("The public download differs from the verified archive")
                PACKAGER["verify_custom"](downloaded, signature)
                return
        except (GitHubError, HTTPError) as error:
            status = error.status if isinstance(error, GitHubError) else error.code
            if status not in (404, 429, 500, 502, 503, 504):
                raise
        except (URLError, TimeoutError, ConnectionError):
            continue
    raise ValueError("Unable to verify the public download. The update feed was left unchanged.")


def publish(folder, token, commit):
    feed = folder / "appcast.xml"
    version, build, url, length, signature = PACKAGER["read_channel"](feed)
    archive = folder / f"Ardia-{version}-custom.zip"
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size != length:
        raise ValueError("The archive does not match its signed feed")
    PACKAGER["verify_custom"](archive, signature)
    image = folder / "Ardia-Custom.dmg"
    if image.is_symlink() or not image.is_file() or not 0 < image.stat().st_size <= 512 * 1024 * 1024:
        raise ValueError("Missing or invalid disk image")
    image_signature = (folder / "installer.sig").read_text(encoding="ascii").strip()
    PACKAGER["verify_custom"](image, image_signature)
    image_url = url.rsplit("/", 1)[0] + "/" + image.name
    assets = [(archive, url, length, archive_digest(archive), signature),
              (image, image_url, image.stat().st_size, archive_digest(image), image_signature)]
    live = folder / "current-appcast.xml"
    original_sha, current = read_live_feed(live, token)
    if current > build:
        print(f"Build {current} is already published. No changes.")
        return

    tag = f"custom-v{version}"
    tag_path = f"{RELEASES}/tags/{tag}"
    if current == build:
        if live.read_bytes() != feed.read_bytes():
            raise ValueError("A different signed feed already uses this build number")
        for asset in assets:
            verify_public_archive(tag_path, *asset)
        print(f"Build {build} is already published and verified.")
        return
    require_current_revision(token, commit)
    prerelease = "-nightly." in version
    marker = f"Verified Ardia custom macOS build {build}."
    try:
        release = request("GET", tag_path, token)
    except GitHubError as error:
        if error.status != 404:
            raise
        drafts = request("GET", RELEASES + "?per_page=50", token)
        matches = [entry for entry in drafts if entry["tag_name"] == tag]
        if len(matches) > 1:
            raise ValueError("More than one release has the candidate tag")
        release = matches[0] if matches else request("POST", RELEASES, token, {
            "tag_name": tag, "target_commitish": commit, "name": f"Ardia {version} · macOS Custom Edition",
            "body": (f"{marker}\n\n[Download Ardia Custom for Apple silicon]({image_url})\n\n"
                     "Open the DMG and drag Ardia into Applications. The ZIP is for automatic updates.\n\n"
                     f"[Upstream notes](https://github.com/ardia-browser/ardia/releases/tag/v{version})"),
            "draft": True, "prerelease": prerelease, "make_latest": "false",
        })
    if release["tag_name"] != tag or release["prerelease"] is not prerelease:
        raise ValueError("The release metadata disagrees with the candidate")
    release_path = f"{RELEASES}/{int(release['id'])}"
    if release["draft"]:
        if not (release["body"] or "").startswith(marker):
            raise ValueError("Existing draft belongs to another release process")
        for file, link, _, digest, _ in assets:
            if not archive_matches(release, file, link, digest):
                request("POST", release_path + "/assets?" + urlencode({"name": file.name}), token, archive=file)
        draft = request("GET", release_path, token)
        if not all(archive_matches(draft, file, link, digest) for file, link, _, digest, _ in assets):
            raise ValueError("GitHub did not confirm both release files")
        require_current_revision(token, commit)
        request("PATCH", release_path, token, {"draft": False, "make_latest": "false"})
    for asset in assets:
        verify_public_archive(tag_path, *asset)

    current_sha, current = read_live_feed(live, token)
    if current > build or (current == build and live.read_bytes() == feed.read_bytes()):
        return
    if current_sha != original_sha:
        raise ValueError("The live feed changed while publishing. Keeping the newer feed.")
    require_current_revision(token, commit)
    request("PUT", FEED, token, {
        "branch": BRANCH, "sha": current_sha, "message": f"Publish signed macOS Ardia build {build}",
        "content": base64.b64encode(feed.read_bytes()).decode("ascii"),
    })
    _, verified = read_live_feed(live)
    if verified != build or live.read_bytes() != feed.read_bytes():
        raise ValueError("The public feed has not confirmed the new signed build")
    print(f"Published and verified custom Ardia build {build}.")


if __name__ == "__main__":
    if (os.environ.get("GITHUB_ACTIONS"), os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_REF")) != (
        "true", "iRus13/ardia", f"refs/heads/{BRANCH}"
    ):
        sys.exit("Publishing is restricted to GitHub Actions on the customization branch.")
    publish(Path(sys.argv[1]), os.environ["GH_TOKEN"], os.environ["GITHUB_SHA"])
