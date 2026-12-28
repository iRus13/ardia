# Ardia for macOS · Custom Edition

[![Upstream source check](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml/badge.svg?branch=customization-updates)](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml)
[![macOS build](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml/badge.svg?branch=customization-updates)](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml)

This macOS fork of [Ardia](https://ardia.dev/) adds a floating sidebar, Liquid Glass, neutral pinned-site tiles and dark Dock icons.

> [!IMPORTANT]
> **Public custom downloads are paused.** The certificate used for earlier releases was revoked. Use [official Ardia](https://ardia.dev/) for a supported download. GitHub build artifacts are for verification only.

## What happens when Ardia releases an update

1. Every four hours, GitHub checks the latest official release against the signed custom feed. If the same build for the same source is still available as a test artifact, a scheduled build-only check can skip the Mac queue. A manual rehearsal always requests a fresh build.
2. Before requesting a Mac, the workflow checks the archive size, SHA-256 and Sparkle signature. It reads the upstream revision from that archive and applies the most recent compatible customization, including the 14 dark icons.
3. The patch must match its recorded checksum. If upstream moved files, Git tries a three-way merge using the original, reviewed revision. Conflicts or missing customization checks stop the job. A maintainer must review incompatible changes.
4. An Apple Silicon runner repeats verification, checks the toolchain, runs the sidebar, pin and Control–Tab tests and compiles an optimized binary. The build checks the processor architecture and link to the official Chromium framework. An unsigned candidate is retained for three days.
5. The separate source workflow prepares a release-specific branch under `customized/` twice a day, on relevant changes and on request. A successful source check only confirms that the patch applied. The [macOS build](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml) reports compilation and test results.

## Privacy in macOS builds from 177

The macOS patch skips the browser telemetry client and daily activity worker, blocks event and daily uploads, and prevents automatic release-notes tabs. Manual links, feedback you submit, search suggestions, sync and the separate CLI have their own network behavior. Set `ARDIA_TELEMETRY=0` for the CLI.

The build checks read the official appcast directly from GitHub Releases and still verify the archive signature and digest. GitHub receives the update requests. Each Mac must have its own approved local patch. A source branch or CI artifact alone cannot replace the installed app.

## How the two update methods differ

**Locally built copies** use their own approved patches, build tools, local certificates and install-after-quit jobs. Their **Check for Updates** command starts the local builder. Merging a change here does not replace those copies, their trusted local files or any browser data.

**Hosted releases** use a signed Sparkle feed. Publishing requires a valid Developer ID Application certificate and Apple notarization. After the first verified hosted release, each locally built copy would need a separate migration to that channel. Custom builds lack the official Apple Passwords passkey entitlement and official Keychain groups.

## Release configuration for maintainers

Keep publication off until the protected `ardia-macos-release` environment is configured. Restrict it to the `customization-updates` branch. Use a dedicated distribution identity. Keep local Apple Development keys on their Macs.

- Set `ARDIA_DEVELOPER_TEAM_ID` to the expected Apple team.
- Store the distribution credentials as environment secrets `ARDIA_DEVELOPER_ID_P12_BASE64` and `ARDIA_DEVELOPER_ID_P12_PASSWORD`.
- Store the notarization credentials as `ARDIA_NOTARY_KEY_BASE64`, `ARDIA_NOTARY_KEY_ID` and `ARDIA_NOTARY_ISSUER_ID`. The channel also needs its existing `ARDIA_SPARKLE_PRIVATE_KEY`.
- Run **Verify Ardia macOS release signing**. Only enable the repository variables `ARDIA_DEVELOPER_ID_READY` and `ARDIA_AUTOPUBLISH` after verification. Both must be `true` for a scheduled release or an explicit manual publication. Push checks cannot publish a binary.

The signing job verifies the source, signs nested components, requests Apple notarization, staples the ticket and checks Gatekeeper on the unpacked final ZIP. The publishing job verifies the publicly downloaded bytes and Sparkle signature before advancing the feed. If publication stops after the archive goes live, retry the publication job with the same signed artifact. Never replace a published archive with different bytes.

## Checks and licenses

Run `python3 tools/test-release.py` for offline tests and `python3 tools/check-release.py --output candidate` for a read-only check of the latest upstream release. The output directory must be new.

[GPL-3.0](LICENSE) · [Apache-2.0](LICENSE.Apache-2.0) · [Third-party notices](NOTICE)
