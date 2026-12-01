# Ardia for macOS · Custom Edition

[![Source update checks](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml/badge.svg?branch=customization-updates)](https://github.com/iRus13/ardia/actions/workflows/ardia-custom-check.yml)
[Upstream releases](https://github.com/ardia-browser/ardia/releases) · [Custom source branches](https://github.com/iRus13/ardia/branches) · [Custom releases](https://github.com/iRus13/ardia/releases)

A macOS fork of [Ardia](https://github.com/ardia-browser/ardia) with a fast floating sidebar, Liquid Glass, neutral pinned-site tiles, and dark app icons. It uses Ardia's native browser engine and follows upstream Nightly builds.

| Customization | Behavior |
| --- | --- |
| Sidebar | Fast slide, immediate response, compact spacing, and edge reveal in fullscreen |
| Appearance | Liquid Glass sidebar and address panel, dark icon variants, and a Noir Flat Dock icon |
| Keyboard | Recent-tab switching with page previews and native Control–Tab handling |
| Pinned sites | Custom symbols with a neutral backdrop that stays consistent across sites |

## How updates are prepared

1. **GitHub checks upstream twice daily.** The workflow validates the official archive hash and Sparkle signature, then applies the saved patch to the native source revision from that archive.
2. **Clean results get their own source branch.** A successful run publishes a source snapshot under `customized/` and attaches a patch and report identifying the official base commit. The snapshot omits the upstream CI workflow files. A conflict fails the check before publishing a branch.
3. **Building and installing are separate steps.** Only a separately signed macOS build can be installed. The published source branch and workflow artifact are for inspection and building.

The MacBook and Mac mini currently use the managed **Ardia → Check for Updates** action. It checks for a new upstream release and prepares source for a compatible update. Automatic installation from GitHub is still pending production verification. The installed custom signing identity lacks the official Apple entitlement for macOS Passwords passkeys and the official Keychain groups.

## Source and licenses

The default branch holds the customization recipe. The generated branches pair each eligible upstream release with the customization applied. See [LICENSE](LICENSE), [Apache-2.0](LICENSE.Apache-2.0), and [NOTICE](NOTICE).
