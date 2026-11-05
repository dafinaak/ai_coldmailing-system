"""Phase 6, Schritt 4b: welche Firmen zum LETZTEN Bau gehoeren.

Dafina, 03.11.2026: "master.db duhet ne postgres edhe kjo asnje gje sbon
me u rujt mo ne sqlite" - und dazu, vom 05.09./03.11.: es soll "genauso
funktionieren wie in SQLite".

## Das Problem, das diese Spalte loest

In SQLite ist `bauen()` ein voller Neubau: `DROP TABLE` und wieder
anlegen. Eine Firma, die aus den gesammelten Daten herausfaellt - weil
eine Regel sich geaendert hat, zum Beispiel die IT-Profil-Regel vom
31.08.2026 - ist danach weg, und Olivers Excel zeigt sie nicht mehr.

In Postgres kann `bauen()` das nicht: `historie.kontakt`, `.uebergabe`
und `.opt_out` zeigen mit ON DELETE RESTRICT auf `kern.firma`. Firmen
werden hier NIE geloescht, und das ist richtig - sonst fiele mit der
Firma ihr Widerspruch.

Ohne weitere Regel hiesse das aber: eine herausgefallene Firma bleibt
stehen und TAUCHT IM EXPORT WIEDER AUF, als waere sie ein aktueller
Lead. Niemand erkennt das als Fehler.

Darum traegt jede Firma `zuletzt_gebaut` - den Zeitstempel des Baus, der
sie geschrieben hat. Der Export nimmt nur die Firmen des letzten Baus.
Die anderen bleiben in der Tabelle (die Historie braucht sie), aber
ausserhalb der Liste. Genau wie in SQLite.

## Warum ein Stempel und nicht `synced_at`

`synced_at` wird bei jedem Schreiben neu gesetzt, auch von einem
Teil-Lauf. `zuletzt_gebaut` wird in EINER Transaktion fuer alle Firmen
eines Baus gesetzt: bricht der Bau ab, steht noch der Stempel des
vorigen, vollstaendigen Baus. Das ist sogar besser als heute - in SQLite
hat der Neubau sein `DROP` schon ausgefuehrt, wenn er in der Mitte
abbricht, und master.db ist dann halb.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

DEPLOY = Path(__file__).resolve().parents[2] / "deploy/postgres"


def _eine(db, sql, *args):
    with db.cursor() as c:
        c.execute(sql, args or None)
        zeile = c.fetchone()
        return zeile[0] if zeile else None


def test_kern_firma_hat_zuletzt_gebaut(admin):
    with admin.cursor() as c:
        c.execute("""SELECT data_type FROM information_schema.columns
                     WHERE table_schema='kern' AND table_name='firma'
                       AND column_name='zuletzt_gebaut'""")
        zeile = c.fetchone()
    assert zeile, "kern.firma hat keine Spalte zuletzt_gebaut"
    assert zeile[0] == "text"


def test_zuletzt_gebaut_darf_leer_sein(admin):
    """Eine Firma, die aus einem aelteren Bau stammt oder ueber den
    Phase-5-Spiegel hereinkam, hat keinen Stempel. Waere die Spalte NOT
    NULL, koennte der Spiegel sie nicht schreiben - und waere sie NOT
    NULL mit Vorgabe 'jetzt', gehoerte jede alte Firma zum letzten Bau."""
    assert _eine(admin, """
        SELECT is_nullable FROM information_schema.columns
        WHERE table_schema='kern' AND table_name='firma'
          AND column_name='zuletzt_gebaut'""") == "YES"


def test_es_gibt_einen_index_auf_dem_stempel(admin):
    """Der Export fragt ihn fuer alle 44.825 Firmen ab - bei jedem Lauf."""
    assert _eine(admin, """
        SELECT count(*) FROM pg_indexes
        WHERE schemaname='kern' AND tablename='firma'
          AND indexdef LIKE '%zuletzt_gebaut%'""") >= 1


def test_die_rollen_duerfen_den_stempel_lesen_und_schreiben(admin):
    """coldmail_sync schreibt ihn beim Bau, coldmail_read liest ihn im
    Export. Die Rechte haengen an der Tabelle (02-rollen.sh), diese
    Pruefung haelt sie fest - laeuft sie ins Leere, kostet das nichts,
    fehlten sie, waere der Stempel still immer leer."""
    assert _eine(admin, "SELECT has_column_privilege('coldmail_sync', "
                        "'kern.firma', 'zuletzt_gebaut', 'UPDATE')") is True
    assert _eine(admin, "SELECT has_column_privilege('coldmail_read', "
                        "'kern.firma', 'zuletzt_gebaut', 'SELECT')") is True


def test_schema_und_migration_sind_sich_einig():
    """Die Spalte steht an zwei Stellen: 01-schema.sql fuer ein leeres
    Volume, 08-firmen-bau.sql fuer eine Datenbank, die es schon gibt.

    Dasselbe Muster wie bei den Phasen 5 und 6 - und derselbe Grund: am
    03.11.2026 ist mir genau hier ein Fehler durchgegangen, weil zwei
    Stellen auseinandergelaufen sind.
    """
    schema = (DEPLOY / "01-schema.sql").read_text(encoding="utf-8")
    migration = (DEPLOY / "08-firmen-bau.sql").read_text(encoding="utf-8")

    im_schema = re.search(r"^\s+zuletzt_gebaut\s+(text[^,;\n]*)", schema,
                          re.M)
    in_migration = re.search(
        r"ADD COLUMN IF NOT EXISTS\s+zuletzt_gebaut\s+(text[^,;\n]*)",
        migration)
    assert im_schema, "zuletzt_gebaut fehlt in 01-schema.sql"
    assert in_migration, "zuletzt_gebaut fehlt in 08-firmen-bau.sql"
    assert im_schema.group(1).strip() == in_migration.group(1).strip(), (
        f"verschieden definiert: {im_schema.group(1)!r} vs "
        f"{in_migration.group(1)!r}")
