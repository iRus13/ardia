# Ardia customization updates

The saved macOS patch contains the faster sidebar and fullscreen reveal, floating sidebar spacing, Liquid Glass, custom pinned-site symbols, dark app icon variants and the managed Check Now control.

**Check Ardia customization updates** runs twice daily and can also be run manually from the Actions tab. It verifies the official Ardia appcast against the GitHub release, checks the original archive hash and Sparkle signature, then fetches the native source revision from the signed archive. It applies the saved patch in a disposable checkout. A conflict causes the job to fail and leaves the saved patch intact.

A successful run produces a source patch and verification report. The MacBook and Mac mini still need the native build, signing, backup and installation workflow before either app can be updated. Browser profiles and personal files stay on the Macs. The workflow uses read-only repository access and needs no signing secrets.
