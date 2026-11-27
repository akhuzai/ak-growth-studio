"""LAN access helpers: IP detection, QR code, mDNS advertisement, self-signed TLS, firewall guide.

The server binds to the LAN only; nothing here opens router ports or exposes services to the
public internet.
"""
from __future__ import annotations

import ipaddress
import platform
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import get_config


def lan_ips() -> list[str]:
    ips: set[str] = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no packets sent; picks the outbound interface
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    out = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.is_private and not a.is_loopback and not a.is_link_local:
            out.append(ip)
    return sorted(out)


def is_private_client(host: str | None) -> bool:
    if not host:
        return False
    try:
        a = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return host in ("localhost", "testclient")
    return a.is_private or a.is_loopback or a.is_link_local


def access_urls() -> list[str]:
    cfg = get_config()
    scheme = "https" if cfg.boot.https_enabled else "http"
    urls = [f"{scheme}://{ip}:{cfg.boot.port}" for ip in lan_ips()]
    if cfg.boot.mdns_enabled:
        urls.append(f"{scheme}://akgrowth.local:{cfg.boot.port}")
    return urls


def qr_svg(data: str) -> str:
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(data, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    return img.to_string(encoding="unicode")


class MDNS:
    def __init__(self):
        self.zc = None
        self.info = None

    def start(self, port: int) -> bool:
        try:
            from zeroconf import ServiceInfo, Zeroconf
        except ImportError:  # pragma: no cover
            return False
        ips = lan_ips()
        if not ips:
            return False
        try:
            self.zc = Zeroconf()
            self.info = ServiceInfo("_http._tcp.local.", "AK Growth Studio._http._tcp.local.",
                                    addresses=[socket.inet_aton(ip) for ip in ips], port=port,
                                    properties={"path": "/"}, server="akgrowth.local.")
            self.zc.register_service(self.info)
            return True
        except Exception:  # noqa: BLE001
            self.zc = None
            return False

    def stop(self) -> None:
        if self.zc:
            try:
                if self.info:
                    self.zc.unregister_service(self.info)
                self.zc.close()
            finally:
                self.zc = None


mdns = MDNS()


def ensure_self_signed() -> tuple[Path, Path]:
    """Create a LAN certificate (SANs: LAN IPs, akgrowth.local, localhost). Trust it once per device."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    d = get_config().sub("tls")
    cert_p, key_p = d / "akgs-lan.crt", d / "akgs-lan.key"
    if cert_p.exists() and key_p.exists():
        return cert_p, key_p
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AK Growth Studio (LAN)")])
    sans = [x509.DNSName("akgrowth.local"), x509.DNSName("localhost")]
    for ip in lan_ips() + ["127.0.0.1"]:
        sans.append(x509.IPAddress(ipaddress.ip_address(ip)))
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=825)).add_extension(x509.SubjectAlternativeName(sans), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    key_p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    try:
        key_p.chmod(0o600)
    except OSError:
        pass
    return cert_p, key_p


def firewall_instructions(port: int) -> dict:
    system = platform.system()
    return {
        "Windows": {"auto": f'netsh advfirewall firewall add rule name="AK Growth Studio" dir=in action=allow protocol=TCP localport={port} profile=private',
                    "steps": ["The installer offers to add this rule for Private networks only.",
                              "Or: Windows Security > Firewall > Allow an app > AK Growth Studio > tick Private only.",
                              "Make sure your Wi-Fi is set to 'Private network' (Settings > Network > Wi-Fi > properties)."]},
        "Darwin": {"auto": None,
                   "steps": ["System Settings > Network > Firewall > Options > allow 'AK Growth Studio' incoming connections.",
                             "macOS may also ask the first time - choose Allow."]},
        "Linux": {"auto": f"sudo ufw allow from 192.168.0.0/16 to any port {port} proto tcp",
                  "steps": ["Allow the port from your LAN range only."]},
        "current": system,
        "never": "Do not port-forward this port on your router. The dashboard is designed for your home network only.",
    }
