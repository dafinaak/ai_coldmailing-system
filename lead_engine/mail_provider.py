"""Who runs a domain's mailboxes, read from its mail server (MX) host name
(Lead Engine, phase 0 step 0.3; 15.12.2026).

Only well-known German and global providers are named; everything else is
"other". The test output also lists the raw MX domains, so a big provider
missing here shows up there instead of hiding in "other".

Phase 6 (21.12.2026, docs/lead-engine-faza6-plan-2026-12-21.md):

- FREE_MAIL: the domains of free and private mailboxes (gmail.com, web.de,
  t-online.de ...). A firm that writes from one of them has no format of
  its own there, and "hans.mueller@t-online.de" would be somebody else's
  mailbox: no address is ever built on them (V2). The list is not complete;
  what is on it is never a firm's mail domain.
- BIG: the providers whose mail servers see the checks of many of our firms
  together; each has a limit of its own (V7).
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


# Free and private mailboxes, Germany first (21.12.2026).
FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "web.de", "gmx.de", "gmx.net", "gmx.at",
    "gmx.ch", "gmx.com", "gmx.eu", "t-online.de", "freenet.de", "online.de",
    "yahoo.com", "yahoo.de", "ymail.com", "rocketmail.com", "outlook.com",
    "outlook.de", "hotmail.com", "hotmail.de", "live.com", "live.de",
    "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "aol.de",
    "arcor.de", "posteo.de", "posteo.net", "mailbox.org", "mail.de",
    "email.de", "vodafonemail.de", "kabelmail.de", "unitybox.de",
    "kabelbw.de", "netcologne.de", "ewetel.net", "htp-tel.de", "osnanet.de",
    "proton.me", "protonmail.com", "protonmail.ch", "tutanota.com",
    "tutanota.de", "tuta.io", "mail.ru", "yandex.com", "yandex.ru",
    "zoho.com",
})

# Providers with a limit of their own on the checks (V7): their servers
# answer for many of our firms at once.
BIG = ("Microsoft 365", "Google", "IONOS", "Strato")


def is_free_mail(domain) -> bool:
    """A domain of free or private mailboxes, never a firm's own."""
    return _clean(domain) in FREE_MAIL
