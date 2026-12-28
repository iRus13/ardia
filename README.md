<p align="center"><img src="docs/images/noir.png" width="92" alt="Ardia Noir"></p>
<h1 align="center">Ardia Custom</h1>
<p align="center">A floating glass sidebar for Ardia.<br>macOS · Apple silicon</p>

<p align="center">
  <a href="#installation">Install</a> ·
  <a href="#privacy">Privacy</a> ·
  <a href="docs/RELEASES.md">Build guide</a> ·
  <a href="https://github.com/iRus13/ardia/releases">Releases</a>
</p>

![Ardia Custom with the floating glass sidebar over the winter homepage on ardia.dev](docs/images/sidebar.jpg)

<p align="center"><sub>Ardia Custom on macOS · Winter artwork by <a href="https://ardia.dev/">Ardia</a></sub></p>

## Keep tabs close

With Auto-Hide on, move the pointer to the window’s edge to reveal the floating glass sidebar. Move away to hide it. Press **⌘S** to switch between floating and docked tabs.

- **Pinned sites** keep their icons on neutral tiles in the default theme.
- **Control–Tab** switches tabs even when the page has keyboard focus.
- **14 dark Dock icons** let you choose a look that fits your desktop.

<details>
<summary>See the same window with Auto-Hide on</summary>

![The winter homepage fills the same Ardia window with the sidebar hidden](docs/images/auto-hide.jpg)

</details>

## Installation

**New to Ardia Custom?** Look for `Ardia-Custom.dmg` in [Releases](https://github.com/iRus13/ardia/releases). If there’s no DMG, public installation is paused. The Download button pictured above installs official Ardia. Avoid the older ZIPs because their signing certificate was revoked.

**Installing a signed release** · Open the DMG and drag Ardia into Applications. Hosted builds use a signed feed for automatic updates.

**Already using a local build?** Keep using **Check for Updates**. Your Mac builds compatible updates locally and installs them after you quit. Switching to a hosted release changes how you receive updates.

Custom builds lack the official Apple Passwords passkey entitlement and shared Keychain groups.

## Privacy

Starting with build 177, the macOS customization disables Ardia’s usage telemetry and daily activity ping. Update checks still contact GitHub. Sync, search suggestions, manual feedback and the CLI have separate network behavior.

## Inside the project

This independent fork tracks [upstream Ardia](https://github.com/ardia-browser/ardia). This branch holds the [customizations](patches) and [build tools](tools). The [source workflow](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml) prepares the full source on release-specific branches. The [macOS workflow](https://github.com/iRus13/ardia/actions/workflows/ardia-macos-build.yml) tests and builds it. Conflicting changes stop publication for review.

[Release and signing guide](docs/RELEASES.md) · [GPL-3.0](LICENSE) · [Apache-2.0](LICENSE.Apache-2.0) · [Third-party notices](NOTICE)
