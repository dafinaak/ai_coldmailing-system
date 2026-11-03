-- Phase 5, 03.11.2026: das IT-Profil-Urteil bekommt in kern.firma ein Zuhause.
--
-- master.db traegt seit dem 23.09.2026 zwei Spalten, die es am 08.09. noch
-- nicht gab, als dieses Schema geschrieben wurde:
--
--     it_profil        yes | no | not_checked
--     it_profil_grund  warum
--
-- Dafinas Regel dazu: kampagnenfaehig ist nur, wer ein klares "yes" hat --
-- wer nicht eindeutig geurteilt ist, kommt nicht in eine Kampagne. Ohne
-- diese zwei Spalten waere der Sync gelaufen, haette "fertig" gemeldet und
-- genau das Urteil verloren, an dem die Kampagnenfaehigkeit haengt.
--
-- Olivers Ansicht bleibt unberuehrt: public.datawarehouse hat exakt 46
-- Spalten, und test_datawarehouse.py besteht darauf. Die zwei Spalten
-- stehen in der Tabelle, nicht in der Ansicht. Wer sie Oliver zeigen will,
-- aendert die Ansicht bewusst und passt die Zusage dort an.
--
-- Diese Datei laeuft zweimal richtig: beim ersten Start eines leeren
-- Volumes (als initdb-Skript nach 03) UND von Hand auf einer Datenbank,
-- die schon Daten haelt:
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/04-it-profil.sql
--
-- Darum ist jeder Schritt idempotent. Ein Migrationslaeufer existiert in
-- diesem Projekt nicht; der Sync prueft stattdessen die schema_version,
-- bevor er schreibt, und haelt an, wenn dieser Schritt fehlt.

BEGIN;

-- "not_checked" wie bei offers_automation_services, nicht NULL: "kein
-- Urteil" und "Urteil nein" sind nicht dasselbe, und nur ein klares "yes"
-- macht kampagnenfaehig. Ein NULL wuerde beides zu einem verschmelzen.
ALTER TABLE kern.firma
    ADD COLUMN IF NOT EXISTS it_profil       text DEFAULT 'not_checked',
    ADD COLUMN IF NOT EXISTS it_profil_grund text;

COMMENT ON COLUMN kern.firma.it_profil IS
    'yes/no/not_checked - aus master.db. Kampagnenfaehig nur bei yes';
COMMENT ON COLUMN kern.firma.it_profil_grund IS
    'Begruendung des Urteils, aus master.db';

-- Die Rollen haben ihre Rechte auf der TABELLE, nicht je Spalte (siehe
-- 02-rollen.sh). Neue Spalten sind damit mit abgedeckt. Die beiden GRANTs
-- stehen trotzdem hier: laufen sie ins Leere, kostet das nichts -- fehlten
-- sie und waeren die Rechte doch je Spalte vergeben, koennte der Sync das
-- Urteil nicht schreiben und wuerde es still auslassen.
GRANT SELECT, INSERT, UPDATE, DELETE ON kern.firma TO coldmail_sync;
GRANT SELECT ON kern.firma TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (3, 'Phase 5: kern.firma.it_profil + it_profil_grund fuer den Sync')
ON CONFLICT (version) DO NOTHING;

COMMIT;
