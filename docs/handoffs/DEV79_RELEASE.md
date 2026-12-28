# Dev79 · The first night

The launcher and title share thirty paintings, a seven-second cycle and a brass compass cursor. The launcher starts on a different scene. Reduced motion freezes the landscape. Only the current painting and the incoming one are retained at display size. The renderer reads presentation time and never samples world generation.

See [survival mode](DEV79_NIGHT.md), [fitted equipment](DEV79_GEAR.md) and [action poses](DEV79_MOTION.md) for gameplay contracts and checks. No save schema or geography change.

## Windows distribution

Keep the engineering build separate from the player download. Run the existing Windows candidate build with the exact revision, then use these commands with a clean destination. Run the smoke check on the exported files before signing.

```text
python tools/player_release.py export candidate/WORLDSEED_GPU product/WORLDSEED_GPU
python tools/smoke_gpu_bundle.py product/WORLDSEED_GPU/WORLDSEED_GPU.exe --output-dir smoke
python tools/player_release.py archive product/WORLDSEED_GPU release
python tools/player_release.py sign release/WORLDSEED-Windows-79.zip --notes "The first night"
```

The last command expects one hex-encoded Ed25519 seed through protected stdin. Never put the secret into arguments, a build, a repository or a web directory. The signing workstation stores the current private key under Windows user protection outside the checkout. Back up the signing identity separately using an approved secure vault. Only the public key is embedded. Use a unique increasing Dev number for every release. Re-sign identical bytes to renew freshness within 60 days. Key changes need a separate trusted launcher distribution.

The export excludes development launchers, reports, Markdown, loose code and test instructions. Keep third-party license notices. The site has an independent source and hosting lifecycle. A local site mirror can serve the signed product directly. Online distribution needs a configured HTTPS origin reachable by the launcher.

## Update contract

Place the ZIP and its checksum on the publisher host, then publish windows.json last. Set channel.txt beside the launcher or in the Windows runtime directory to an HTTPS base URL on port 443. Omit credentials, query strings and the manifest filename. Without an address, the launcher reads a private mirror in %LOCALAPPDATA%/WORLDSEED/Channel. Checking is explicit. No credentials, gameplay state or save identifiers are transmitted.

The launcher checks Ed25519 signatures, Windows channel, version, freshness, declared size, ZIP SHA-256, revision and both executables. The highest accepted version and digest live in Updates/latest.json. Redirects are refused. Verified downloads land in Updates for manual extraction to a fresh folder. The signature covers release metadata, including the archive digest. This is a single-key design without Authenticode, automatic installation or multi-role key recovery.

Design references include the [TUF update specification](https://theupdateframework.github.io/specification/latest/) and [Windows App Installer delivery](https://learn.microsoft.com/en-us/windows/msix/app-installer/auto-update-and-repair--overview).

## Checks

Compilation and 102 integrated tests passed, including publication, corrupted archives, signature and rollback rejection, title animation, cursor artwork, new starts, equipment and poses. A combined UI check reached its deadline during repeated world creation. Two smaller groups passed all 19 and 49 cases. This is targeted development verification. Native rendering and distribution checks are repeated on the exported revision before installation.
