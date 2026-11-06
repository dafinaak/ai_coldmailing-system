from datetime import datetime

from pipeline import lauf_zustand

# Seit dem 05.11.2026 (Phase 6, Schritt 7) liegt die Freigabe der Texte
# nicht mehr zwingend als FREIGABE.txt im Laufordner: wo sie liegt,
# entscheidet pipeline.lauf_zustand (Postgres im Betrieb, die Datei in der
# Testsuite). Die Vorschau bleibt eine Datei - sie ist zum Lesen da und
# entscheidet nichts.


def write_preview(store, texte_pro_lead, nacharbeit):
    zeilen = [f"# Freigabe-Vorschau",
              f"Fertig personalisiert: {len(texte_pro_lead)} | Nacharbeit: {len(nacharbeit)}", ""]
    for eintrag in texte_pro_lead[:3]:
        zeilen += [f"## {eintrag['email']}", f"Betreff: {eintrag['betreff']}", "",
                   eintrag["mail_1"], "", f"Follow-up 1: {eintrag['follow_up_1']}",
                   f"Follow-up 2: {eintrag['follow_up_2']}", "", "---", ""]
    zeilen.append("Freigeben mit: python -m pipeline freigeben <laufordner>")
    (store.run_dir / "freigabe-vorschau.md").write_text("\n".join(zeilen), encoding="utf-8")

def is_approved(store) -> bool:
    return lauf_zustand.existiert(store.run_dir, "freigabe")

def approve(store, name: str | None = None):
    """Haelt die Freigabe der Texte fest. `name` ist optional (Standard None)
    fuer Abwaertskompatibilitaet mit dem CLI-Aufruf
    (pipeline.__main__.freigeben), der keinen angemeldeten Nutzer kennt; das
    Web-Interface (Task 5) ruft immer mit dem Namen der angemeldeten Person
    auf, damit spaeter sichtbar ist, wer freigegeben hat."""
    lauf_zustand.schreiben(store.run_dir, "freigabe", {
        "am": datetime.now().isoformat(), "von": name or None})

def freigabe_info(store) -> dict:
    """Gibt {'am': str, 'von': str|None} zurueck - fuer die Web-Anzeige
    ('Freigegeben von X am Y'). Gibt leere Werte zurueck, wenn (noch) keine
    Freigabe existiert, statt zu werfen."""
    try:
        inhalt = lauf_zustand.lesen(store.run_dir, "freigabe")
    except lauf_zustand.ZustandUnlesbar:
        inhalt = None
    if not inhalt:
        return {"am": None, "von": None}
    return {"am": inhalt.get("am"), "von": inhalt.get("von")}
