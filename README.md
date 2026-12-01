# Ardia customization updates

The saved macOS patch contains the faster sidebar and fullscreen reveal, floating sidebar spacing, Liquid Glass, custom pinned-site symbols with neutral tile backgrounds, Ctrl+Tab switching fixes, dark app icon variants and the managed Check Now control.

**Check Ardia customization updates** runs twice daily and can also be run manually from the Actions tab. It verifies the official Ardia appcast against the GitHub release, checks the original archive hash and Sparkle signature, then fetches the native source revision from the signed archive. It applies the saved patch in a disposable checkout. A conflict causes the job to fail and leaves the saved patch intact.

The check selects the rebased patch when the official source includes the reviewed built-in renderer for pinned-site symbols. It verifies the selected patch's SHA-256 before applying it and records which patch and renderer it used. Each checkout still has to accept the entire selected patch cleanly.

A successful run produces a source patch and verification report. The MacBook and Mac mini still need the native build, signing, backup and installation workflow before either app can be updated. Browser profiles and personal files stay on the Macs. The workflow uses read-only repository access and needs no signing secrets.
