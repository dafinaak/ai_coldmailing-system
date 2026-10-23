"""Ist dieser KI-Fehler ein Schluessel-Problem oder nur ein Aussetzer?

Der Unterschied entscheidet, ob ein Lauf weitergehen darf. Faellt die
Antwort fuer EINE Firma aus - kaputtes JSON, ein 500er -, dann fehlt ein
Urteil und der Rest ist brauchbar. Ist der Schluessel falsch oder das
Guthaben leer, dann faellt JEDE weitere Anfrage auch aus, und ein Lauf,
der trotzdem weiterlaeuft, schreibt lauter Nicht-Urteile in die Datei.

Genau das ist am 21./22.10.2026 passiert: OpenAI hatte keine Credits
mehr, `profil_pruefen()` fing jeden Fehler ab und schrieb `passt: False`.
3.105 Firmen des dritten Profils galten als geprueft und abgelehnt, 42
von 43 Kleinstadt-Zonen kamen mit NULL brauchbaren Firmen heraus - und
nichts hat sich beschwert. Die Zahl "563 brauchbare Firmen" stimmte fuer
29 Zonen und war fuer 59 andere eine Erfindung.

Ueberlastung (500, 502, 503, 529) gilt bewusst NICHT als
Infrastruktur-Fehler: die trifft einzelne Anfragen und ist nach einer
Minute weg. Ein Lauf, der daran abbricht, waere schlimmer als einer, dem
ein paar Urteile fehlen.
"""
from __future__ import annotations

import re

# "OpenAI antwortet mit 429: ..." - so baut pipeline/ki.py die Meldung.
_STATUS = re.compile(r"antwortet mit (\d{3})")

# Statuscodes, nach denen auch jede weitere Anfrage scheitert.
_TOEDLICH = {"401": "Schluessel abgelehnt (401)",
             "403": "Zugriff verweigert (403)",
             "429": "Kein Guthaben oder Limit erreicht (429) - Credits "
                    "pruefen"}

# Textmarken, falls der Status fehlt oder anders verpackt ist.
_MARKEN = (
    ("no credits", "Kein Guthaben - Credits aufladen"),
    ("credit balance", "Kein Guthaben - Credits aufladen"),
    ("insufficient_quota", "Kontingent aufgebraucht - Credits pruefen"),
    ("insufficient quota", "Kontingent aufgebraucht - Credits pruefen"),
    ("invalid_api_key", "Schluessel ungueltig"),
    ("incorrect api key", "Schluessel ungueltig"),
    ("authentication", "Anmeldung fehlgeschlagen"),
    ("rate_limit", "Limit erreicht - Credits oder Tempo pruefen"),
)


def ist_infrastruktur_fehler(fehler) -> tuple[bool, str]:
    """(ja, Grund) - ja heisst: Lauf anhalten, nicht als Urteil speichern."""
    if fehler is None:
        return False, ""
    text = str(fehler)
    klein = text.lower()

    for marke, grund in _MARKEN:
        if marke in klein:
            return True, grund

    treffer = _STATUS.search(text)
    status = treffer.group(1) if treffer else ""
    if status in _TOEDLICH:
        return True, _TOEDLICH[status]
    # Ein 404 auf das Modell: der Name steht falsch in KI_MODELL. Jede
    # weitere Anfrage trifft denselben Namen.
    if status == "404" and "model" in klein:
        return True, "Modellname unbekannt - KI_MODELL in .env pruefen"
    return False, ""
