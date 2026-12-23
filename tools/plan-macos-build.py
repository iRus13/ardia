"""Avoid scheduling another Mac for the same retained, build-only candidate."""
import json
import os
from pathlib import Path
import runpy
import subprocess

PACKAGE = runpy.run_path(str(Path(__file__).with_name("package-macos-candidate.py")))
CHECK = PACKAGE["CHECK"]


def retained(name, revision):
    raw = subprocess.check_output([
        "gh", "api", "--method", "GET", "repos/iRus13/ardia/actions/artifacts",
        "-f", f"name={name}", "-f", "per_page=100",
    ], timeout=60)
    for artifact in json.loads(raw)["artifacts"]:
        run = artifact.get("workflow_run") or {}
        if (artifact["name"] == name and not artifact["expired"] and artifact["size_in_bytes"] > 0
                and run.get("head_sha") == revision and run.get("head_branch") == "customization-updates"):
            return True
    return False


def plan(build, digest, published, revision, event, rehearse, publishing):
    if not CHECK["COMMIT"].fullmatch(revision) or not CHECK["SHA"].fullmatch(digest):
        raise ValueError("Invalid workflow or archive revision")
    name = f"ardia-macos-{build}-{revision}-{digest}"
    if build <= published and not rehearse:
        return name, "The signed feed already covers this build."
    if event == "schedule" and not publishing and retained(name, revision):
        return name, "An identical candidate is still retained. No Mac runner needed."
    return name, None


if __name__ == "__main__":
    _, build, _, _, digest, _ = CHECK["discover"](os.environ["GH_TOKEN"])
    _, published, *_ = PACKAGE["read_channel"](CHECK["ROOT"] / "appcast.xml")
    name, skip = plan(build, digest, published, os.environ["GITHUB_SHA"],
                      os.environ["GITHUB_EVENT_NAME"], os.getenv("REHEARSE_CURRENT") == "true",
                      os.getenv("RELEASE_ENABLED") == "true")
    print(skip or f"Checking source before scheduling the build for Ardia {build}.")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print(f"build={build}", f"archive={digest}", f"name={name}",
              f"compile={str(skip is None).lower()}", sep="\n", file=output)
