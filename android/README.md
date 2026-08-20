# MyTransfer for Android

This app is a standalone Android file host: the selected file stays on the phone and is streamed directly to downloaders through an expiring, random-token URL. No desktop MyTransfer process is required.

## Current connectivity

The first milestone serves links to devices on the same Wi-Fi network. Keep the foreground “MyTransfer is ready” notification active while sharing. Public internet links are intentionally not advertised yet: Cloudflare distributes `cloudflared` for Linux, macOS, Windows, and Docker, but not as a supported Android application binary.

The HTTP origin is isolated in `ShareHttpServer`, so a supported outbound relay can be added without changing file selection, persistence, expiry, or UI code.

## Build

Open the `android` directory in Android Studio, or run:

```powershell
cd android
.\gradlew.bat test assembleDebug
```

The debug APK is written to `app/build/outputs/apk/debug/app-debug.apk`.

## Security model

- 192-bit random URL tokens
- automatic removal after 3 or 7 days
- immediate metadata removal and URI-permission release on revoke
- no directory listing or filename-based URL
- foreground service so Android makes ongoing hosting visible

Local HTTP is allowed because the server is reached by private Wi-Fi IP address. Public transport must use TLS at the future relay boundary.
