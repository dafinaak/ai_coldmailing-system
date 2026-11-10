"""Phase 7: was von hier auf den Server geht - und was dort in Ruhe bleibt.

Dafina, 06.11.2026, und diese eine Regel bestimmt alles andere:

    "te dhenat ne server nuk duhet prekur, vetem kto lokalisht
     shtohen atje"

**Nichts drueben wird geaendert oder geloescht. Es kommt nur dazu, was
dort fehlt.** Der Preis ist ihr genannt worden und sie hat ihn genommen:
eine Firma, die hier besser wird, behaelt drueben ihren alten Stand. Der
Server wird vollstaendiger, nicht aktueller. Der Test dazu steht unten
und sagt genau das - damit niemand ihn spaeter fuer einen Fehler haelt
und "repariert".

Geprobt wird gegen ZWEI Schemata derselben Datenbank, eines als
Zwischenlager ("hier") und eines als Server ("drueben"). Dieselbe Art
Probe wie am 05.11.2026 fuer den Umzug - und die hat dort den Fehler
gefunden, bevor er den Betrieb gekostet hat.
"""
from __future__ import annotations

import re

import pytest

psycopg = pytest.importorskip("psycopg")

TABELLEN = ("kern.firma", "kern.entscheider", "betrieb.sperrliste",
            "betrieb.benutzer", "stamm.firma_uid")


def _eine(db, sql, *a):
    with db.cursor() as c:
        c.execute(sql, a or None)
        z = c.fetchone()
        return z[0] if z else None


@pytest.fixture
def zwei_seiten(admin):
    """('hier' = Zwischenlager, 'drueben' = Server) mit echten Tabellen."""
    from pipeline import server_sync

    nr = re.sub(r"[^a-z0-9]+", "", str(id(admin)))[-8:]
    hier, drueben = f"synchier{nr}", f"syndrue{nr}"
    with admin.cursor() as c:
        for s in (hier, drueben):
            c.execute(f"DROP SCHEMA IF EXISTS {s} CASCADE")
            c.execute(f"CREATE SCHEMA {s}")
            for voll in TABELLEN:
                name = (voll.split(".", 1)[1] if s == drueben
                        else server_sync.zwischenname(voll))
                c.execute(f"CREATE TABLE {s}.{name} "
                          f"(LIKE {voll} INCLUDING ALL)")
    admin.commit()
    try:
        yield server_sync, admin, hier, drueben
    finally:
        with admin.cursor() as c:
            for s in (hier, drueben):
                c.execute(f"DROP SCHEMA IF EXISTS {s} CASCADE")
        admin.commit()


def _firma(db, schema, uid, kennung, name, server=False):
    tab = "firma" if server else "kern__firma"
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} "
                  f"(firma_uid, kennung, name, zuletzt_gebaut) "
                  f"VALUES (%s,%s,%s,%s)",
                  (uid, kennung, name, "2026-11-06T10:00:00"))
    db.commit()


def _person(db, schema, uid, name, server=False):
    tab = "entscheider" if server else "kern__entscheider"
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} (firma_uid, name) "
                  f"VALUES (%s,%s)", (uid, name))
    db.commit()


def _sperr(db, schema, domain, server=False):
    tab = "sperrliste" if server else "betrieb__sperrliste"
    with db.cursor() as c:
        c.execute(f"INSERT INTO {schema}.{tab} (domain) VALUES (%s)",
                  (domain,))
    db.commit()


def _lauf(sync, db, hier, drueben, tabellen=("kern.firma",)):
    return sync.uebertragen(db, hier, list(tabellen), ziel=drueben)


# ------------------------------------------------- was dazukommen soll

def test_eine_neue_firma_kommt_drueben_an(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, hier, "f-neu", "neu.example", "Neu GmbH")
    _lauf(sync, db, hier, drueben)
    assert _eine(db, f"SELECT name FROM {drueben}.firma "
                     f"WHERE firma_uid='f-neu'") == "Neu GmbH"


def test_die_sperrliste_verliert_keinen_eintrag_von_keiner_seite(zwei_seiten):
    """Beide Seiten duerfen eintragen. Der Preis, den Dafina kennt: ein
    hier entfernter Eintrag kommt von drueben zurueck - Entfernen muss
    auf beiden Seiten passieren."""
    sync, db, hier, drueben = zwei_seiten
    _sperr(db, hier, "nur-hier.de")
    _sperr(db, drueben, "nur-drueben.de", server=True)
    _sperr(db, hier, "beide.de")
    _sperr(db, drueben, "beide.de", server=True)

    _lauf(sync, db, hier, drueben, ["betrieb.sperrliste"])

    with db.cursor() as c:
        c.execute(f"SELECT domain FROM {drueben}.sperrliste ORDER BY domain")
        assert [r[0] for r in c.fetchall()] == [
            "beide.de", "nur-drueben.de", "nur-hier.de"]


# ---------------------------------------- was drueben NICHT passieren darf

def test_eine_geaenderte_firma_bleibt_drueben_wie_sie_war(zwei_seiten):
    """DIE Entscheidung vom 06.11.2026, und sie sieht aus wie ein Fehler.

    Hier heisst die Firma neu, drueben alt - und drueben bleibt der alte
    Name stehen. Das ist gewollt: "te dhenat ne server nuk duhet
    prekur". Der Server wird vollstaendiger, nicht aktueller.

    Wer das spaeter fuer einen Bug haelt und ein UPDATE einbaut, aendert
    eine Entscheidung, keine Kleinigkeit - dann gehoert sie neu
    besprochen und dieser Test mit.
    """
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", "a.example", "Alter Name", server=True)
    _firma(db, hier, "f-a", "a.example", "Neuer Name")
    _lauf(sync, db, hier, drueben)
    assert _eine(db, f"SELECT name FROM {drueben}.firma "
                     f"WHERE firma_uid='f-a'") == "Alter Name"
    assert _eine(db, f"SELECT count(*) FROM {drueben}.firma") == 1


def test_eine_firma_die_hier_wegfiel_bleibt_drueben_stehen(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-weg", "weg.example", "Weggefallen", server=True)
    _firma(db, hier, "f-a", "a.example", "Firma A")
    _lauf(sync, db, hier, drueben)
    assert _eine(db, f"SELECT count(*) FROM {drueben}.firma") == 2


def test_die_identitaet_wird_nie_ueberschrieben(zwei_seiten):
    """Eine kennung behaelt ihre Nummer UND ihr Datum - 'seit wann
    kennen wir diese Firma' darf kein Sync zuruecksetzen."""
    sync, db, hier, drueben = zwei_seiten
    with db.cursor() as c:
        c.execute(f"INSERT INTO {drueben}.firma_uid "
                  f"(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s)",
                  ("alt.de", "f-alt", "2026-01-01T00:00:00"))
        c.execute(f"INSERT INTO {hier}.stamm__firma_uid "
                  f"(kennung, firma_uid, angelegt_am) VALUES (%s,%s,%s)",
                  ("alt.de", "f-alt", "2026-11-06T10:00:00"))
    db.commit()
    _lauf(sync, db, hier, drueben, ["stamm.firma_uid"])
    assert _eine(db, f"SELECT angelegt_am FROM {drueben}.firma_uid "
                     f"WHERE kennung='alt.de'") == "2026-01-01T00:00:00"


# -------------------------------------- die Kinder gehen mit ihrer Firma

def test_entscheider_einer_neuen_firma_kommen_mit(zwei_seiten):
    sync, db, hier, drueben = zwei_seiten
    _firma(db, hier, "f-neu", "neu.example", "Neu GmbH")
    _person(db, hier, "f-neu", "Nora Neu")
    _lauf(sync, db, hier, drueben, ["kern.firma", "kern.entscheider"])
    assert _eine(db, f"SELECT name FROM {drueben}.entscheider "
                     f"WHERE firma_uid='f-neu'") == "Nora Neu"


def test_entscheider_einer_bekannten_firma_kommen_nicht_dazu(zwei_seiten):
    """Der Fall, der sonst still ins Unendliche waechst.

    kern.entscheider hat keinen eigenen Schluessel - ein ON CONFLICT
    faengt dort nichts ab. Ginge jeder Lauf einfach INSERT, stuenden
    dieselben Leute drueben nach fuenf Laeufen fuenfmal. Eine Zahl, die
    nur steigt, sieht nicht nach Fehler aus.

    Also: Kinder gehen NUR mit einer Firma mit, die in diesem Lauf
    wirklich neu angelegt wurde.
    """
    sync, db, hier, drueben = zwei_seiten
    _firma(db, drueben, "f-a", "a.example", "Firma A", server=True)
    _person(db, drueben, "f-a", "Alte Person", server=True)
    _firma(db, hier, "f-a", "a.example", "Firma A")
    _person(db, hier, "f-a", "Neue Person")

    for _ in range(3):                      # dreimal laufen lassen
        _lauf(sync, db, hier, drueben, ["kern.firma", "kern.entscheider"])

    with db.cursor() as c:
        c.execute(f"SELECT name FROM {drueben}.entscheider")
        assert [r[0] for r in c.fetchall()] == ["Alte Person"]


def test_kinder_ohne_ihre_firma_werden_abgelehnt(zwei_seiten):
    """Ohne kern.firma im selben Lauf ist nicht bekannt, welche Firmen
    neu sind - dann bliebe nur, alles einzufuegen, und das ist genau
    die Vervielfachung von oben."""
    sync, db, hier, drueben = zwei_seiten
    with pytest.raises(ValueError):
        _lauf(sync, db, hier, drueben, ["kern.entscheider"])


# ------------------------------------------------------ NICHT ANFASSEN

def test_die_benutzer_des_servers_werden_nicht_angefasst(zwei_seiten):
    """DER gefaehrliche Fall: die zwei Team-Konten durch das eine
    hiesige zu ersetzen - dann kaeme niemand mehr in die Oberflaeche."""
    sync, db, hier, drueben = zwei_seiten
    with db.cursor() as c:
        for n in ("admin", "dafina"):
            c.execute(f"INSERT INTO {drueben}.benutzer "
                      f"(name, passwort_hash) VALUES (%s,%s)",
                      (n, "$2b$12$hash"))
    db.commit()

    with pytest.raises(ValueError) as fehler:
        _lauf(sync, db, hier, drueben, ["betrieb.benutzer"])
    # Der GRUND zaehlt, nicht nur dass es knallt: ein "keine Regel
    # gefunden" waere eine andere Lage. (Am 06.11.2026 bestand dieser
    # Test genau deshalb zu Unrecht, als die Zeile versuchsweise aus
    # der Liste genommen wurde.)
    assert "Server" in str(fehler.value)
    with db.cursor() as c:
        c.execute(f"SELECT name FROM {drueben}.benutzer ORDER BY name")
        assert [r[0] for r in c.fetchall()] == ["admin", "dafina"]


def test_geschuetzte_tabellen_haben_die_richtige_regel():
    """Der realistische Fehlgriff ist nicht, eine Zeile zu loeschen -
    sondern eine Tabelle in die uebertragene Gruppe zu schieben, weil
    "es soll ja alles synchron sein"."""
    from pipeline import server_sync

    for t in ("betrieb.benutzer", "betrieb.kunde", "betrieb.entwurf",
              "betrieb.lauf_zustand", "crm.kontakt"):
        assert server_sync.regel(t) == "nicht", t
        assert t not in server_sync.NUR_NEUE, t
        assert t not in server_sync.zu_uebertragen(), t


def test_kein_befehl_aendert_oder_loescht_etwas(zwei_seiten):
    """Die Regel in einem Satz, gegen den erzeugten SQL geprueft:
    kein UPDATE, kein DELETE, kein TRUNCATE.

    Das DELETE je Firma, das es bis zum 06.11.2026 mittags gab, ist mit
    der Entscheidung weggefallen - und darf nicht zurueckkommen.
    """
    sync, db, hier, drueben = zwei_seiten
    befehle = sync.anweisungen(db, hier, ["kern.firma", "kern.entscheider",
                                          "betrieb.sperrliste",
                                          "stamm.firma_uid"],
                               ziel=drueben)
    for b in befehle:
        oben = b.upper()
        assert " DO UPDATE" not in oben, b[:90]
        assert not oben.startswith("DELETE"), b[:90]
        assert not oben.startswith("TRUNCATE"), b[:90]
        assert not oben.startswith("UPDATE"), b[:90]


def test_die_regeln_decken_jede_tabelle_ab():
    """Eine Tabelle ohne Regel waere eine, bei der jemand raet."""
    from pipeline import server_sync

    gruppen = {
        "NUR_NEUE": set(server_sync.NUR_NEUE),
        "BLEIBT_HIER": set(server_sync.BLEIBT_HIER),
        "NICHT_ANFASSEN": set(server_sync.NICHT_ANFASSEN),
    }
    namen = list(gruppen)
    for i, a in enumerate(namen):
        for b in namen[i + 1:]:
            doppelt = gruppen[a] & gruppen[b]
            assert not doppelt, f"in {a} UND {b}: {doppelt}"

    assert len(server_sync.zu_uebertragen()) == 12
    alle = set().union(*gruppen.values())
    assert len(alle) == 19, f"19 Tabellen erwartet, {len(alle)} eingeteilt"


def test_das_guthaben_bleibt_hier():
    """Dafina, 10.11.2026: "credits ske nevoj me i rujt ne server".

    Das Guthaben-Buch ist Buchhaltung dieser Maschine. Es ging bis zum
    10.11. mit und war genau die Tabelle, die am 06.11. auf dem Server
    verdoppelt wurde - jetzt geht sie gar nicht mehr.

    Geprueft wird dreifach, weil drei verschiedene Fehler moeglich
    sind: aus der Liste gefallen aber noch in NUR_NEUE, in der falschen
    Gruppe, oder von Hand doch uebergeben.
    """
    import pytest as _pytest

    from pipeline import server_sync

    GUTHABEN = "betrieb.dropcontact_guthaben"

    assert GUTHABEN not in server_sync.zu_uebertragen()
    assert GUTHABEN not in server_sync.NUR_NEUE
    assert server_sync.regel(GUTHABEN) == "hier"

    # Und wer sie trotzdem uebergibt, bekommt einen Fehler mit dem
    # richtigen Grund - nicht den von NICHT_ANFASSEN. Die zwei Gruppen
    # heissen beide "geht nicht", aber aus entgegengesetzten Gruenden.
    with _pytest.raises(ValueError) as fehler:
        server_sync.anweisungen(None, "zw", [GUTHABEN])
    text = str(fehler.value)
    assert "bleibt auf dieser Maschine" in text
    assert "Arbeit des Teams" not in text


def test_jede_tabelle_hat_einen_schluessel_der_wirklich_greift(admin):
    """Der Fehler vom 06.11.2026, der in den Betrieb durchgeschlagen ist.

    `betrieb.dropcontact_guthaben` stand mit Schluessel None in der
    Liste. Ihr Primaerschluessel ist aber `id` - eine Zeilennummer, die
    der Sync mit Absicht weglaesst. Also konnte `ON CONFLICT DO NOTHING`
    nie greifen, und beim ersten echten Lauf standen drueben 356 statt
    178 Zeilen: alles doppelt.

    Aufgefallen ist es nur, weil 356 genau 2 x 178 ist. Beim naechsten
    Lauf waeren es 534 gewesen - und eine Zahl, die nur steigt, sieht
    nicht nach Fehler aus.

    Dieser Test prueft darum nicht die Liste, sondern die DATENBANK: hat
    jede uebertragene Tabelle einen eindeutigen Schluessel ueber genau
    die Spalten, die der Sync benutzt? Nur die Kinder duerfen keinen
    haben - die gehen ihren eigenen Weg.
    """
    from pipeline import server_sync

    fehlt = []
    for tabelle in server_sync.zu_uebertragen():
        schluessel = server_sync.NUR_NEUE[tabelle]
        if tabelle in server_sync.KINDER_NEUER_FIRMEN:
            assert schluessel is None, (
                f"{tabelle} ist ein Kind und braucht keinen Schluessel")
            continue
        if schluessel is None:
            fehlt.append(f"{tabelle}: kein Schluessel angegeben")
            continue
        # Gibt es drueben wirklich einen UNIQUE/PK ueber genau diese
        # Spalten? Ohne ihn laeuft ON CONFLICT ins Leere.
        with admin.cursor() as c:
            c.execute("""
                SELECT count(*) FROM pg_index i
                WHERE i.indrelid = %s::regclass AND i.indisunique
                  AND (SELECT array_agg(a.attname::text
                                        ORDER BY a.attname::text)
                       FROM pg_attribute a
                       WHERE a.attrelid = i.indrelid
                         AND a.attnum = ANY(i.indkey)) = %s::text[]
            """, (tabelle, sorted(schluessel)))
            if not c.fetchone()[0]:
                fehlt.append(
                    f"{tabelle}: kein UNIQUE ueber {sorted(schluessel)}")
    assert not fehlt, "ON CONFLICT wuerde ins Leere laufen:\n  " + \
        "\n  ".join(fehlt)


def test_zweimal_laufen_aendert_nichts(zwei_seiten):
    """Die Eigenschaft, die am 06.11.2026 fehlte - und das hat man erst
    an der Zahl 356 gesehen, die genau 2 x 178 war.

    Ein Sync, der zweimal laufen darf, ist einer, den man nach einem
    Abbruch einfach wiederholt. Einer, der dabei verdoppelt, baut bei
    jedem Versuch mehr Schaden auf.
    """
    sync, db, hier, drueben = zwei_seiten
    _firma(db, hier, "f-a", "a.example", "Firma A")
    _person(db, hier, "f-a", "Anna A")
    _sperr(db, hier, "gesperrt.de")

    tabellen = ["kern.firma", "kern.entscheider", "betrieb.sperrliste"]
    _lauf(sync, db, hier, drueben, tabellen)
    nachher = {t: _eine(db, f"SELECT count(*) FROM {drueben}."
                            f"{t.split('.', 1)[1]}") for t in tabellen}

    for _ in range(3):
        _lauf(sync, db, hier, drueben, tabellen)

    for t in tabellen:
        jetzt = _eine(db, f"SELECT count(*) FROM {drueben}."
                          f"{t.split('.', 1)[1]}")
        assert jetzt == nachher[t], (
            f"{t} ist von {nachher[t]} auf {jetzt} gewachsen - der Sync "
            f"verdoppelt")
