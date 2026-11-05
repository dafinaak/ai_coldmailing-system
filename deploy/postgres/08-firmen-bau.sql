-- Phase 6, Schritt 4b (05.11.2026): welche Firmen zum LETZTEN Bau gehoeren.
--
-- Dafina: "master.db duhet ne postgres edhe kjo asnje gje sbon me u rujt
-- mo ne sqlite" - und dazu: es soll "genauso funktionieren wie in SQLite".
--
-- DAS PROBLEM
--
-- In SQLite ist bauen() ein voller Neubau: DROP TABLE und wieder anlegen.
-- Eine Firma, die aus den gesammelten Daten herausfaellt - weil eine
-- Regel sich geaendert hat, zum Beispiel die IT-Profil-Regel vom
-- 31.08.2026 - ist danach weg, und Olivers Excel zeigt sie nicht mehr.
--
-- In Postgres kann bauen() das nicht: historie.kontakt, .uebergabe und
-- .opt_out zeigen mit ON DELETE RESTRICT auf kern.firma. Firmen werden
-- hier NIE geloescht, und das ist richtig - sonst fiele mit der Firma ihr
-- Widerspruch.
--
-- Ohne weitere Regel hiesse das: eine herausgefallene Firma bleibt stehen
-- und TAUCHT IM EXPORT WIEDER AUF, als waere sie ein aktueller Lead.
-- Niemand erkennt das als Fehler - die Zeile sieht aus wie jede andere.
--
-- DIE LOESUNG
--
-- Jede Firma traegt `zuletzt_gebaut`: den Zeitstempel des Baus, der sie
-- geschrieben hat. Der Export nimmt nur die Firmen des letzten Baus. Die
-- anderen bleiben in der Tabelle - die Historie braucht sie - aber
-- ausserhalb der Liste. Genau wie in SQLite.
--
-- WARUM EIN EIGENER STEMPEL UND NICHT synced_at
--
-- synced_at wird bei jedem Schreiben neu gesetzt, auch von einem
-- Teil-Lauf. zuletzt_gebaut wird in EINER Transaktion fuer alle Firmen
-- eines Baus gesetzt: bricht der Bau ab, steht noch der Stempel des
-- vorigen, VOLLSTAENDIGEN Baus. Das ist besser als heute - in SQLite hat
-- der Neubau sein DROP schon ausgefuehrt, wenn er in der Mitte abbricht,
-- und master.db ist dann halb.
--
-- NULL ist erlaubt: eine Firma, die ueber den Phase-5-Spiegel hereinkam
-- oder aus einem aelteren Bau stammt, hat keinen Stempel. Waere die
-- Spalte NOT NULL mit Vorgabe "jetzt", gehoerte jede alte Firma zum
-- letzten Bau - also genau das Gegenteil.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/08-firmen-bau.sql
--
-- Beim ersten Start eines leeren Volumes legt 01-schema.sql die Spalte
-- schon an (die initdb-Skripte laufen in Dateinamen-Reihenfolge, und
-- 03-datawarehouse.sql kommt davor - die Ansicht zeigt sie NICHT, aber
-- der Fehler vom 03.11.2026 war genau diese Reihenfolge, also steht sie
-- vorsichtshalber trotzdem in 01). Diese Datei ist dann ein Leerlauf;
-- jeder Schritt ist idempotent.

BEGIN;

ALTER TABLE kern.firma
    ADD COLUMN IF NOT EXISTS zuletzt_gebaut text;

COMMENT ON COLUMN kern.firma.zuletzt_gebaut IS
    'Zeitstempel des Baus, der diese Zeile geschrieben hat. Der Export '
    'nimmt nur den letzten - eine herausgefallene Firma bleibt stehen, '
    'aber nicht in der Liste';

-- Der Export fragt den Stempel fuer alle 44.825 Firmen ab, bei jedem Lauf.
CREATE INDEX IF NOT EXISTS firma_zuletzt_gebaut_idx
    ON kern.firma(zuletzt_gebaut);

-- Die Rechte haengen an der TABELLE, nicht je Spalte (02-rollen.sh), neue
-- Spalten sind also mit abgedeckt. Die zwei Zeilen stehen trotzdem hier:
-- laufen sie ins Leere, kostet das nichts - waeren die Rechte doch je
-- Spalte vergeben, koennte der Bau den Stempel nicht schreiben und waere
-- er still immer leer. Dann gehoerte JEDE Firma zu keinem Bau, und der
-- Export waere leer.
GRANT SELECT, INSERT, UPDATE, DELETE ON kern.firma TO coldmail_sync;
GRANT SELECT ON kern.firma TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (8, 'Phase 6 Schritt 4b: kern.firma.zuletzt_gebaut - der Export '
        'nimmt nur die Firmen des letzten Baus')
ON CONFLICT (version) DO NOTHING;

COMMIT;
