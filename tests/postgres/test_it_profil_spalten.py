"""Das IT-Profil-Urteil gehoert nach kern.firma (Phase 5, 03.11.2026).

Das Schema wurde am 08.09.2026 geschrieben. Die Spalten `it_profil` und
`it_profil_grund` kamen spaeter nach master.db (Dafinas Regel vom
23.09.2026: kampagnenfaehig ist nur, wer ein klares "yes" hat). In
Postgres hatten sie bis heute kein Zuhause - ein Sync waere also
gelaufen, haette "fertig" gemeldet und genau das Urteil verloren, an dem
die Kampagnenfaehigkeit haengt.

Olivers Ansicht bleibt davon unberuehrt: sie hat exakt 46 Spalten, und
test_datawarehouse.py besteht darauf. Die zwei neuen Spalten stehen in
der Tabelle, nicht in der Ansicht.
"""
import pytest

psycopg = pytest.importorskip("psycopg")

pytestmark = pytest.mark.postgres

NEUE_SPALTEN = ("it_profil", "it_profil_grund")


def _eine(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        zeile = c.fetchone()
    return zeile[0] if zeile else None


@pytest.mark.parametrize("spalte", NEUE_SPALTEN)
def test_die_spalte_steht_in_kern_firma(admin, spalte):
    assert _eine(admin, """
        SELECT data_type FROM information_schema.columns
        WHERE table_schema = 'kern' AND table_name = 'firma'
          AND column_name = %s""", spalte) == "text"


def test_ungeprueft_ist_der_ausgangspunkt(admin, testfirma):
    """Wie bei offers_automation_services: niemand gilt als geprueft.

    Ein NULL waere hier gefaehrlich - "kein Urteil" und "Urteil nein"
    sind nicht dasselbe, und kampagnenfaehig ist nur ein klares yes.
    """
    assert _eine(admin, "SELECT it_profil FROM kern.firma WHERE firma_uid = %s",
                 testfirma) == "not_checked"


def test_das_urteil_laesst_sich_schreiben_und_lesen(admin, testfirma):
    with admin.cursor() as c:
        c.execute("""UPDATE kern.firma
                     SET it_profil = 'no', it_profil_grund = 'eigene Software'
                     WHERE firma_uid = %s""", (testfirma,))
    assert _eine(admin, """SELECT it_profil || ' / ' || it_profil_grund
                           FROM kern.firma WHERE firma_uid = %s""",
                 testfirma) == "no / eigene Software"


def test_die_ansicht_zeigt_das_urteil_hinter_olivers_spalten(admin):
    """Am 03.11.2026 umgedreht - auf Dafinas Wort.

    Dieser Test stand hier zuerst anders herum: die Ansicht sollte die
    zwei Spalten NICHT fuehren, weil Olivers Feldliste 46 Einträge hat.
    Dafina hat das aufgehoben: "mundesh me i shtu edhe keto dy kolona ska
    lidhje pse sjan te oliveri ... ideja eshte qe te funksionoj njesoj se
    si ka qene te SQLite". Die Datenbank soll koennen, was die
    SQLite-Datei konnte - das war der Sinn des Umzugs.
    """
    spalten = [r[0] for r in _alle(admin, """
        SELECT column_name FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name = 'datawarehouse'
        ORDER BY ordinal_position""")]
    for neu in NEUE_SPALTEN:
        assert neu in spalten
    # Hinten, nicht dazwischen: Olivers Spalten bleiben auf ihren
    # Plaetzen. Welche genau, prueft test_datawarehouse.py.
    assert spalten.index("it_profil") >= 46


def test_die_schema_version_haelt_den_schritt_fest(admin):
    """Ohne Eintrag weiss niemand, ob eine Datenbank die Spalten hat.

    Der Sync faellt genau darauf zurueck: er prueft die Version, bevor er
    schreibt, statt in ein Schema zu schreiben, dem die Spalten fehlen.
    """
    assert _eine(admin, "SELECT count(*) FROM public.schema_version "
                        "WHERE version = 3") == 1


def test_sync_darf_das_urteil_schreiben(sync):
    """Die Zeile legt der Sync selbst an, wie in test_rollen.py.

    Mit der testfirma-Zeile ginge es nicht: die haelt `admin` in einer
    offenen Transaktion, und der Sync liefe in die Zeilensperre, bis das
    statement_timeout der Verbindung zuschlaegt. Ein Test, der an einer
    Sperre scheitert, sagt nichts ueber Rechte.
    """
    with sync.cursor() as c:
        c.execute("INSERT INTO kern.firma (firma_uid, kennung, name) "
                  "VALUES ('f-itprofilprobe', 'itprofil.example', 'Probe')")
        c.execute("UPDATE kern.firma SET it_profil = 'yes', "
                  "it_profil_grund = 'reiner IT-Dienstleister' "
                  "WHERE firma_uid = 'f-itprofilprobe'")
        assert c.rowcount == 1
        c.execute("SELECT it_profil FROM kern.firma "
                  "WHERE firma_uid = 'f-itprofilprobe'")
        assert c.fetchone()[0] == "yes"
    sync.rollback()


def test_read_darf_das_urteil_nicht_aendern(leser, testfirma):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with leser.cursor() as c:
            c.execute("UPDATE kern.firma SET it_profil = 'yes' "
                      "WHERE firma_uid = %s", (testfirma,))


def _alle(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        return c.fetchall()


def test_schema_und_migration_sind_sich_einig():
    """Die zwei Spalten stehen an zwei Stellen - und muessen gleich lauten.

    `01-schema.sql` legt sie an, weil die initdb-Skripte in
    Dateinamen-Reihenfolge laufen und `03-datawarehouse.sql` sie zeigt:
    vor der Ansicht muessen sie da sein. `04-it-profil.sql` traegt
    dasselbe fuer eine Datenbank nach, die es schon gibt.

    Zwei Stellen koennen auseinanderlaufen. Dieser Test ist der Grund,
    warum das nicht still passiert - er braucht kein Postgres, er liest
    die zwei Dateien.
    """
    import re
    from pathlib import Path

    deploy = Path(__file__).resolve().parents[2] / "deploy/postgres"
    schema = (deploy / "01-schema.sql").read_text(encoding="utf-8")
    migration = (deploy / "04-it-profil.sql").read_text(encoding="utf-8")

    for spalte in NEUE_SPALTEN:
        im_schema = re.search(rf"^\s+{spalte}\s+(text[^,;\n]*)", schema, re.M)
        in_migration = re.search(
            rf"ADD COLUMN IF NOT EXISTS\s+{spalte}\s+(text[^,;\n]*)",
            migration)
        assert im_schema, f"{spalte} fehlt in 01-schema.sql"
        assert in_migration, f"{spalte} fehlt in 04-it-profil.sql"
        assert im_schema.group(1).strip() == in_migration.group(1).strip(), (
            f"{spalte} ist verschieden definiert: "
            f"Schema {im_schema.group(1)!r} vs "
            f"Migration {in_migration.group(1)!r}")
