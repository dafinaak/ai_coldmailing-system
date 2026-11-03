"""Eine Sicherung, die nicht nachgerechnet ist, ist keine Sicherung.

`stamm.db` und `historie.db` sind die zwei Dateien dieses Projekts, die
sich NICHT wieder herstellen lassen. Fuer `stamm.db` steht es so in
AGENTS.md: "stamm.db duhet të ketë kopje ruajtjeje. Kjo nuk është
zgjedhje." Der Grund ist leise: `firma_uid` ist ein Hash der `kennung`,
also kaeme sie fuer eine NICHT zusammengelegte Firma auch ohne die Datei
wieder heraus. Fuer eine zusammengelegte nicht - nach `set_alias()`
traegt "8thsense" die uid von `8thsense.de`, und diese Verbindung
rechnet niemand nach. Wer die Datei verliert und die uids "wiederholt",
loest jede Zusammenlegung auf, ohne dass es auffaellt.

Darum prueft dieser Baustein die Kopie, statt sie nur anzulegen:

- `VACUUM INTO` statt `cp`: eine SQLite-Datei, die gerade geschrieben
  wird, ergibt kopiert eine kaputte Datei. VACUUM INTO schreibt eine in
  sich schluessige.
- `PRAGMA integrity_check` auf der KOPIE, nicht auf dem Original.
- Zeile fuer Zeile gezaehlt, Tabelle fuer Tabelle: gleich viele wie in
  der Quelle, sonst gilt der Lauf als gescheitert.
"""
import sqlite3

import pytest

from pipeline.db_backup import BackupFehler, pruefen, sichern, summe


def _baza(pfad, zeilen=3):
    db = sqlite3.connect(pfad)
    db.execute("CREATE TABLE firma_uid (kennung TEXT PRIMARY KEY, "
               "firma_uid TEXT, angelegt_am TEXT)")
    db.execute("CREATE TABLE alias (kennung TEXT, ziel TEXT)")
    db.executemany("INSERT INTO firma_uid VALUES (?,?,?)",
                   [(f"f{i}.example", f"f-{i:04d}", "2026-11-03")
                    for i in range(zeilen)])
    db.execute("INSERT INTO alias VALUES ('alt.example','f0.example')")
    db.commit()
    db.close()
    return pfad


def test_die_kopie_hat_dieselben_zeilen(tmp_path):
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=5)
    ziel = str(tmp_path / "kopie.db")
    bericht = sichern(quelle, ziel)
    assert bericht["tabellen"]["firma_uid"] == 5
    assert bericht["tabellen"]["alias"] == 1
    assert bericht["integritaet"] == "ok"


def test_die_kopie_ist_eine_eigene_lesbare_datei(tmp_path):
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=4)
    ziel = str(tmp_path / "kopie.db")
    sichern(quelle, ziel)
    db = sqlite3.connect(f"file:{ziel}?mode=ro", uri=True)
    try:
        assert db.execute("SELECT count(*) FROM firma_uid").fetchone()[0] == 4
    finally:
        db.close()


def test_eine_veraenderte_kopie_wird_erkannt(tmp_path):
    """Der Kern: die Pruefung muss eine Luecke finden, nicht nur die
    Datei anlegen."""
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=5)
    ziel = str(tmp_path / "kopie.db")
    sichern(quelle, ziel)

    db = sqlite3.connect(ziel)
    db.execute("DELETE FROM firma_uid WHERE kennung = 'f0.example'")
    db.commit()
    db.close()

    with pytest.raises(BackupFehler) as fehler:
        pruefen(quelle, ziel)
    assert "firma_uid" in str(fehler.value)


def test_eine_leere_kopie_wird_erkannt(tmp_path):
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=5)
    ziel = str(tmp_path / "kopie.db")
    sichern(quelle, ziel)
    open(ziel, "wb").close()          # kaputt gemacht
    with pytest.raises(BackupFehler):
        pruefen(quelle, ziel)


def test_eine_fehlende_tabelle_wird_erkannt(tmp_path):
    """Nicht nur Zeilen - auch eine Tabelle, die es nicht mehr gibt."""
    quelle = _baza(str(tmp_path / "stamm.db"))
    ziel = str(tmp_path / "kopie.db")
    sichern(quelle, ziel)
    db = sqlite3.connect(ziel)
    db.execute("DROP TABLE alias")
    db.commit()
    db.close()
    with pytest.raises(BackupFehler) as fehler:
        pruefen(quelle, ziel)
    assert "alias" in str(fehler.value)


def test_die_summe_aendert_sich_mit_dem_inhalt(tmp_path):
    """Die Summe ist das, was nach dem Hochladen verglichen wird."""
    a = _baza(str(tmp_path / "a.db"), zeilen=3)
    b = _baza(str(tmp_path / "b.db"), zeilen=4)
    assert summe(a) != summe(b)
    assert summe(a) == summe(a)
    assert len(summe(a)) == 64        # sha256 als hex


def test_die_quelle_wird_nicht_angefasst(tmp_path):
    """Eine Sicherung, die ihre Quelle aendert, ist eine Gefahr."""
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=5)
    vorher = summe(quelle)
    sichern(quelle, str(tmp_path / "kopie.db"))
    assert summe(quelle) == vorher


def test_ohne_quelle_haelt_es_an(tmp_path):
    with pytest.raises(BackupFehler):
        sichern(str(tmp_path / "gibtsnicht.db"), str(tmp_path / "k.db"))


def test_die_kopie_ist_neu_gebaut_nicht_byteweise_kopiert(tmp_path):
    """Der Beweis, dass VACUUM INTO laeuft und nicht cp.

    Warum das zaehlt: eine SQLite-Datei, die gerade geschrieben wird,
    ergibt kopiert eine kaputte Datei - die Kopie faengt mitten in einer
    Transaktion an. VACUUM INTO baut eine in sich schluessige.

    Geprueft wird am sichtbaren Unterschied: VACUUM INTO legt die Seiten
    neu und laesst freie weg, ein cp nimmt sie mit. Nach vielen
    geloeschten Zeilen ist die Kopie darum KLEINER als die Quelle; bei
    einem cp waere sie genau gleich gross.
    """
    quelle = str(tmp_path / "stamm.db")
    db = sqlite3.connect(quelle)
    db.execute("CREATE TABLE firma_uid (kennung TEXT PRIMARY KEY, "
               "firma_uid TEXT, angelegt_am TEXT)")
    db.execute("CREATE TABLE alias (kennung TEXT, ziel TEXT)")
    db.executemany("INSERT INTO firma_uid VALUES (?,?,?)",
                   [(f"f{i}.example", f"f-{i:06d}", "x" * 200)
                    for i in range(4000)])
    db.commit()
    db.execute("DELETE FROM firma_uid WHERE rowid > 20")
    db.commit()
    db.close()

    quell_bytes = (tmp_path / "stamm.db").stat().st_size
    bericht = sichern(quelle, str(tmp_path / "kopie.db"))
    assert bericht["tabellen"]["firma_uid"] == 20
    assert bericht["bytes"] < quell_bytes, (
        "die Kopie ist genauso gross wie die Quelle - sie wurde kopiert, "
        "nicht neu gebaut")


def test_eine_beschaedigte_kopie_wird_erkannt(tmp_path):
    """Eine Datei, die sich OEFFNEN laesst und trotzdem kaputt ist.

    Der gefaehrlichste Fall: der Kopf ist in Ordnung, also oeffnet
    sqlite3 die Datei ohne Murren, und erst integrity_check sieht den
    Schaden. Ohne diesen Test koennte sein Ergebnis ungelesen bleiben
    und eine kaputte Sicherung als gueltig gelten.
    """
    quelle = _baza(str(tmp_path / "stamm.db"), zeilen=500)
    ziel = tmp_path / "kopie.db"
    sichern(quelle, str(ziel))

    rohe = bytearray(ziel.read_bytes())
    # Mitten in die Datei, also in eine Daten-Seite. Die ersten 4096
    # Bytes bleiben heil: dort steht der Datei-Kopf mit dem Schema, und
    # ohne ihn liesse sich die Datei nicht mehr oeffnen - dann faenge
    # schon das Oeffnen den Schaden, nicht integrity_check, und der Test
    # prueefte etwas anderes als er soll. (Gemessen am 03.11.2026: eine
    # Aenderung bei Byte 3000 bleibt unbemerkt, weil dort freier Platz
    # der ersten Seite liegt.)
    mitte = len(rohe) // 2
    for stelle in range(mitte, min(len(rohe), mitte + 600)):
        rohe[stelle] ^= 0xFF
    ziel.write_bytes(bytes(rohe))

    with pytest.raises(BackupFehler):
        pruefen(quelle, str(ziel))
