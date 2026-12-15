# Ardia for macOS · Custom Edition

[![Upstream source check](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml/badge.svg?branch=customization-updates)](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml)
[![macOS build](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml/badge.svg?branch=customization-updates)](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml)

**A macOS fork of Ardia with a floating sidebar, Liquid Glass, neutral pinned-site tiles, and the Noir Flat Dock icon.**

[Custom releases](https://github.com/iRus13/ardia/releases) · [macOS builds](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml) · [Upstream Ardia](https://github.com/ardia-browser/ardia)

> [!IMPORTANT]
> Custom downloads are paused. Apple revoked the certificate used for earlier custom releases. The current build workflow prepares candidates for local development. For everyday use, get Ardia from the [official site](https://ardia.dev/).

## Update on the MacBook or Mac mini

When a trusted custom release is available, open an enrolled copy and choose **Ardia → Check for Updates**, then follow the update prompt. Enrolled copies use the same signed update feed. The updater verifies the feed and the download before installing, and the update replaces the app bundle while using the existing local browser profiles.

If Ardia says it is up to date, you are current on the **custom channel**. Compare [Custom releases](https://github.com/iRus13/ardia/releases) with [Upstream releases](https://github.com/ardia-browser/ardia/releases) to see whether a newer upstream version is waiting for a custom build.

| What’s customized | What you get |
| --- | --- |
| Floating sidebar | Compact spacing and edge reveal in fullscreen |
| Liquid Glass | Translucent sidebar and address panel |
| Pinned sites | Custom symbols and a neutral background that stays consistent across sites |
| Tab switching | Control–Tab with recent-tab order and page previews |
| Dock appearance | Dark icon variants and a Noir Flat fallback when the app is closed |

## How a release gets to both Macs

1. **Check upstream.** GitHub Actions checks twice daily and on demand. It verifies the official macOS archive against its published SHA-256 and Sparkle signature, then selects the source revision recorded in that archive.
2. **Prepare customized source.** The workflow applies the saved customization and publishes a release-specific source snapshot under `customized/` when it applies cleanly. A conflict is visible in Actions and stops publication of that candidate.
3. **Build, test, and sign.** Patch and build workflow changes trigger a build-only run. A distributable update requires a valid Developer ID signature and notarization. Release checks cover startup, existing profiles and pins, Control–Tab, and the Noir Flat icon after quitting.
4. **Publish.** The signed archive goes to GitHub Releases and the verified signed feed advertises it to both Macs.

A green source check means a source snapshot is ready. Check **Releases** for an installable build. The custom signing identity lacks the upstream Apple Passwords passkey entitlement and official Keychain groups.

## Development and licenses

The default branch holds the patches, source and build workflows, and signed update feed. The generated branches contain the customized application source. A Codex cloud workspace can help with source changes and CI, and the macOS release path handles signing and live app tests.

[GPL-3.0](LICENSE) · [Apache-2.0](LICENSE.Apache-2.0) · [Third-party notices](NOTICE)
