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
            headers.update({"Content-Type": "application/zip", "Content-Length": str(archive.stat().st_size)})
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


def publish(folder, token, commit):
    feed = folder / "appcast.xml"
    version, build, url, length, signature = PACKAGER["read_channel"](feed)
    archive = folder / f"Ardia-{version}-custom.zip"
    if archive.is_symlink() or archive.stat().st_size != length:
        raise ValueError("The archive does not match its signed feed")
    PACKAGER["verify_custom"](archive, signature)
    with archive.open("rb") as data:
        digest = hashlib.sha256()
        for chunk in iter(lambda: data.read(1024 * 1024), b""):
            digest.update(chunk)
    checksum = digest.hexdigest()
    live = folder / "current-appcast.xml"
    original_sha, current = read_live_feed(live, token)
    if current >= build:
        print(f"Build {current} is already published. No changes.")
        return

    tag = f"custom-v{version}"
    tag_path = f"{RELEASES}/tags/{tag}"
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
            "body": f"{marker}\n\n[Upstream notes](https://github.com/ardia-browser/ardia/releases/tag/v{version})",
            "draft": True, "prerelease": prerelease, "make_latest": "false",
        })
    if release["tag_name"] != tag or release["prerelease"] is not prerelease:
        raise ValueError("The release metadata disagrees with the candidate")
    release_path = f"{RELEASES}/{int(release['id'])}"
    if release["draft"]:
        if not (release["body"] or "").startswith(marker):
            raise ValueError("Existing draft belongs to another release process")
        if not archive_matches(release, archive, url, checksum):
            request("POST", release_path + "/assets?" + urlencode({"name": archive.name}), token, archive=archive)
        draft = request("GET", release_path, token)
        if not archive_matches(draft, archive, url, checksum):
            raise ValueError("GitHub did not confirm the uploaded archive")
        request("PATCH", release_path, token, {"draft": False, "make_latest": "false"})
    public = request("GET", tag_path)
    if public["draft"] or not archive_matches(public, archive, url, checksum):
        raise ValueError("The update archive is not publicly available")

    current_sha, current = read_live_feed(live, token)
    if current >= build:
        return
    if current_sha != original_sha:
        raise ValueError("The live feed changed while publishing. Keeping the newer feed.")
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
