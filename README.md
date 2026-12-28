<p align="center"><img src="docs/images/noir.png" width="88" alt="Ardia Noir icon"></p>
<h1 align="center">Ardia Custom</h1>
<p align="center">A floating glass sidebar, quiet pins and 14 dark Dock icons for Ardia on Apple silicon.</p>
<p align="center">
  <a href="https://github.com/iRus13/ardia/releases">Releases</a> ·
  <a href="#installation">Installation</a> ·
  <a href="docs/RELEASES.md">Build</a> ·
  <a href="https://ardia.dev/">Upstream</a>
</p>

![Ardia Custom with six pinned tiles and the floating glass sidebar over a sunset landscape](docs/images/floating.jpg)

## A sidebar that moves out of the way

Press **⌘S** to turn on Auto-Hide Tabs. Move the pointer to the edge of the window to reveal your tabs in a rounded glass panel. Press **⌘S** again to keep the sidebar open beside the page.

- **Pins** keep their icons on neutral tiles in the default theme.
- **Control–Tab** switches tabs even when the page has keyboard focus.
- **Noir icons** give you 14 dark variations for the Dock.

![Docked sidebar with pinned shortcuts and travel notes beside a blue mountain landscape](docs/images/journal.jpg)

## Installation

**Looking for the custom Mac app?** Check [GitHub Releases](https://github.com/iRus13/ardia/releases) for **Ardia-Custom.dmg**. If no release includes that file, public installation is paused. The earlier certificate was revoked. Avoid the old ZIPs and unsigned test builds.

1. Open the signed DMG and drag **Ardia** into **Applications**.
2. Launch Ardia from Applications. Hosted builds use a signed update feed for future releases.

Already using a locally built copy? Keep using **Check for Updates**. Replacing it would change how it updates. Custom builds lack the official Apple Passwords passkey entitlement and shared Keychain groups.

## Privacy

Starting with build 177, the macOS customization disables Ardia’s usage telemetry and daily activity ping. Update checks still contact GitHub. Sync, search suggestions, manual feedback and the CLI have separate network behavior.

## Inside the project

This independent fork tracks [upstream Ardia](https://github.com/ardia-browser/ardia). This branch holds the [customizations](patches) and [build tools](tools). The [source workflow](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml) prepares the full source on release-specific branches. The [macOS workflow](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml) tests and builds it. Conflicting changes stop publication for review.

[Release and signing guide](docs/RELEASES.md) · [GPL-3.0](LICENSE) · [Apache-2.0](LICENSE.Apache-2.0) · [Third-party notices](NOTICE)
