"""Who runs a domain's mailboxes, read from its mail server (MX) host name
(Lead Engine, phase 0 step 0.3; 15.12.2026).

Only well-known German and global providers are named; everything else is
"other". The test output also lists the raw MX domains, so a big provider
missing here shows up there instead of hiding in "other".
"""
from __future__ import annotations

PROVIDERS = (
    ("mail.protection.outlook.com", "Microsoft 365"),
    ("mx.microsoft", "Microsoft 365"),
    ("google.com", "Google"),
    ("googlemail.com", "Google"),
    ("ionos.de", "IONOS"),
    ("ionos.com", "IONOS"),
    ("kundenserver.de", "IONOS"),
    ("rzone.de", "Strato"),
    ("kasserver.com", "All-Inkl"),
    ("your-server.de", "Hetzner"),
    ("hornetsecurity.com", "Hornetsecurity"),
    ("antispameurope.com", "Hornetsecurity"),
)


def _clean(host: str) -> str:
    return (host or "").strip().rstrip(".").casefold()


def provider_of(mx_host: str) -> str:
    host = _clean(mx_host)
    if not host:
        return "no MX"
    for suffix, name in PROVIDERS:
        if host == suffix or host.endswith("." + suffix):
            return name
    return "other"


def mx_domain(mx_host: str) -> str:
    """The last two labels of the host: groups 'mx00.ionos.de' and
    'mx01.ionos.de' as 'ionos.de'."""
    host = _clean(mx_host)
    return ".".join(host.split(".")[-2:]) if host else ""
