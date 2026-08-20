# MyTransfer

MyTransfer is a small file-sharing app that runs on your computer. It automatically creates a temporary public HTTPS address, so you can upload a file, choose an expiry, and share a working download link. Revoking a share immediately removes both the link and the stored copy.

## Start it

1. Open PowerShell in this folder.
2. Create an isolated environment and install the one dependency:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

3. Run the desktop app:

   ```powershell
   python desktop.py
   ```

4. Use the MyTransfer window to choose files and create links.

Alternatively, after downloading the release build, run `dist\MyTransfer.exe` directly. No Python installation is needed for that executable.

## Android app

The native Android app in [`android/`](android/) hosts selected files directly on the phone. It creates expiring token links for other devices on the same Wi-Fi network and keeps sharing active through a user-visible foreground service.

Build it with Android Studio or from PowerShell:

```powershell
cd android
.\gradlew.bat lintDebug test assembleDebug
```

See [`android/README.md`](android/README.md) for the connectivity and security model. Public internet links require a supported relay and are not advertised by the current Android build.

## Sharing outside your home network

The desktop app includes Cloudflare's `cloudflared` component. On startup it creates a free, random `trycloudflare.com` address automatically; no account or router configuration is required. Wait until the **Public address** field is populated, then create and send a link. Keep MyTransfer open and your computer online while the file is being downloaded. The temporary address changes whenever MyTransfer restarts.

Cloudflare describes these Quick Tunnels as intended for testing and development, with no uptime guarantee and a 200 concurrent-request limit. For a long-term, stable address, a named Cloudflare Tunnel and your own domain would be the appropriate next step.

## Configuration

- `PORT`: server port (default `8080`)
- `MYTRANSFER_PUBLIC_URL`: the public tunnel URL used in generated links
- `MYTRANSFER_MAX_FILE_SIZE`: maximum upload size in bytes (default 5 GB)
- `MYTRANSFER_SECRET_KEY`: optional persistent secret key

When using the executable, shared files and metadata are stored under `%LOCALAPPDATA%\MyTransfer`. The source version stores them under `data/`, which is ignored by Git.

## Icon

The app mark — two opposed transfer arrows on the accent field — is specified in [`design/MyTransfer Icon.dc.html`](design/MyTransfer%20Icon.dc.html) and drawn on a 100-unit grid. It ships as:

- [`static/icon.svg`](static/icon.svg) — the master artwork, also used as the browser favicon and the dashboard's nav mark.
- [`static/icon.ico`](static/icon.ico) and [`static/apple-touch-icon.png`](static/apple-touch-icon.png) — raster sizes for legacy favicons, the Tk window, and the PyInstaller executable. Regenerate them from the master geometry rather than editing them by hand.
- [`android/app/src/main/res/drawable/ic_launcher_foreground.xml`](android/app/src/main/res/drawable/ic_launcher_foreground.xml) — the adaptive launcher foreground, scaled to sit inside the 66dp safe zone, paired with `@color/ic_launcher_background` in `mipmap-anydpi-v26/`. The same silhouette at 24dp is the foreground-service notification icon.
