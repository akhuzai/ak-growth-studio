# Using it from your phone (home Wi-Fi)

1. On the host computer, open **System → Network Access**. You'll see the LAN address (for example `http://192.168.1.20:8765`), the name `http://akgrowth.local:8765` (via mDNS) and a QR code.
2. With your phone on the **same Wi-Fi**, scan the QR code and sign in with the app password. Name the device, for example "iPhone".
3. Add to Home Screen:
   - **iPhone/iPad (Safari):** Share → Add to Home Screen.
   - **Android (Chrome):** ⋮ → Add to Home screen / Install app.

## HTTPS (needed for the full PWA offline shell)
Browsers only enable service workers on secure origins. To turn HTTPS on:
1. Network Access → enable **HTTPS (self-signed LAN certificate)**, then Restart service from the tray. Your bookmarks change to `https://…`.
2. Download the certificate from the same page and trust it once per device:
   - **iOS:** open the `.crt` → Settings → *Profile Downloaded* → Install. Then General → About → Certificate Trust Settings → enable full trust.
   - **Android:** Settings → Security → Encryption & credentials → Install a certificate → CA certificate.
   - **macOS/Windows:** double-click the file → Always Trust / place it in *Trusted Root Certification Authorities*.

The app still works over plain HTTP on your LAN; only the offline shell needs HTTPS.

## Firewall
- **Windows:** the installer adds a Private-network-only rule. Make sure your Wi-Fi profile is set to **Private**.
- **macOS:** allow incoming connections when prompted (System Settings → Network → Firewall → Options).

## Devices
**Security → Authorized devices** lists every signed-in browser or phone, with its last IP and when it was last seen. Revoke anything you don't recognise. Changing the password signs out all other devices.

## Never expose it to the internet
Don't port-forward 8765 on your router. The server refuses requests from public IP addresses. If you want real-time comment webhooks, use the relay ([RELAY.md](RELAY.md)), which never exposes the dashboard.
