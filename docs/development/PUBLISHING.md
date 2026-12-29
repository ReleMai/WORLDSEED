# Shipping a WORLDSEED update

Installed Windows copies check GitHub Releases by default. A static HTTPS directory can replace GitHub. For Steam, start the game directly and let Steam update the depot. Pushing source code alone never deploys executables.

## Prepare each Windows version

1. Change `__version__` in `worldseed/__init__.py`. Use **major.minor.patch** with three integers from 0 to 999. Use 1.0.1 for a fix, 1.1.0 for compatible features and 2.0.0 for a breaking release. Keep save format and geography versions independent. Update the changelog and the launcher entries in `worldseed/ui/launcher_view.py`. Test and commit.
2. Start from a clean Windows x64 checkout with Python 3.11+, the project's GPU dependencies, PyInstaller and [Inno Setup 6](https://jrsoftware.org/isinfo.php). Use fresh work and output directories. Adjust the compiler location and version in this example.

```powershell
$compiler = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
$work = "dist\build-1.0.1"
$out = "dist\1.0.1"
python tools/run_ci_check.py --name setup --timeout 600 -- python tools/windows_setup.py --iscc $compiler --work $work --output $out
```

3. Check install, launch, save, resume, upgrade and uninstall on a test account. If using Windows code signing, sign the game and launcher before compiling setup and sign setup before the next step. Windows publisher identification and the update manifest signature are separate.
4. On the publishing account, sign the exact final installer. The script uses the locally protected key and verifies the result against the public key trusted by the launcher. Keep publisher secrets off the server and out of source control.

```powershell
.\tools\sign_windows_setup.ps1 -OutputDirectory $out -PlayerDirectory "$work\Player" -Notes "Fixes the innkeeper's missing keys."
```

Release the setup EXE, its `.exe.sha256` checksum and `windows.json`. Keep the original installer and matching Player metadata. Once published, never change the bytes for that version. Ship a higher patch number to correct a faulty build. The signed manifest expires after **60 days**. Re-sign the same installer with its original metadata before expiry if no newer build has shipped. Replace only the manifest on the host. Offline play remains available after expiry.

## GitHub Releases

Create a draft release in ReleMai/WORLDSEED for the built commit. Use a tag like `v1.0.1`. Attach the three files under their exact names. Publish as the latest stable release when ready. Anyone can download assets from a public repository. The launcher reads [the latest windows.json](https://github.com/ReleMai/WORLDSEED/releases/latest/download/windows.json). Until a release exists this address can return 404. [GitHub release links](https://docs.github.com/en/repositories/releasing-projects-on-github/linking-to-releases) · [Managing releases](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository)

## Your own HTTPS server

1. Use a static host or object store with HTTPS on port 443. Serve a folder such as `windows/stable`. Allow direct anonymous file reads without login, HTML pages or redirects. Restrict uploads to publishers.
2. Upload the installer and checksum first. Verify a direct download. Upload `windows.json` last, with a short cache lifetime or revalidation. Keep old installers available while earlier manifests might be cached.
3. Put a single line such as `https://updates.example.com/windows/stable` with your real host in `channel.txt` beside the installed launcher. For new customers, bundle that file in the Player export before compiling setup. A local override in `%LOCALAPPDATA%\WORLDSEED\channel.txt` takes precedence. Remove the override to restore the bundled host.
4. Launch an older installed copy. Check that the signed notes appear, the transfer can be cancelled, the new launcher opens at the expected version and an existing character still loads. Test offline play too.

The client downloads the full installer when a newer signed build appears. It checks the signature, file length, digest, version history and expiry. Players can start during the initial check or cancel a download. Setup waits for the launcher and refuses to replace a running game. Starting `WORLDSEED_GPU.exe` directly bypasses this update channel.

## Steam

1. Configure the Windows depot and select `WORLDSEED_GPU.exe` as the launch executable. Supply the contents of the clean Player export, including `_internal` and `GPU_BUILD.json`. Exclude the standalone launcher, installer, channel files, local saves and publisher keys.
2. In the Steamworks SDK ContentBuilder, copy the sample build VDF. Set your AppID, Windows DepotID, content root and output directory. Map files recursively. Sign in to SteamCMD with a build account and run `run_app_build` with the path to the VDF. Keep credentials out of scripts. [Valve's SteamPipe upload guide](https://partner.steamgames.com/doc/sdk/uploading)
3. Make the resulting BuildID live on a password-protected test branch. Install through Steam, create a world, deploy the next build to the same branch and check resume. When accepted, make that tested build live on the default branch. Steam handles subsequent downloads. Keep the previous BuildID for recovery and check save compatibility before rolling back. [Valve's branch guide](https://partner.steamgames.com/doc/store/application/branches)
