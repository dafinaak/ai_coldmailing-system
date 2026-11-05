-- Phase 6, Schritt 2 (03.11.2026): die Historie bekommt ihre `kennung`.
--
-- DER FUND, an der laufenden Datenbank nachgewiesen:
--
--   historie.db ist ueber `kennung` geschluesselt - eine Domain, ohne
--   Fremdschluessel, unabhaengig von master.db. Ein Widerspruch fuer eine
--   Firma, die wir nie gesammelt haben, ist dort der NORMALE Fall.
--
--   Postgres kannte nur `firma_uid`. Daraus zwei Fehler:
--
--     1. Ein Opt-Out nur mit Domain (ohne persoenliches Postfach) hat
--        firma_uid = NULL und email = '' - und lief damit in
--        opt_out_braucht_firma_oder_email. CheckViolation. Der Sync der
--        Phase 5 waere beim ersten solchen Widerspruch gescheitert.
--
--     2. Selbst wo er durchkam, war die Domain weg - es gab keine Spalte
--        dafuer. pipeline/config.py baut die Sperrliste aus `domain`:
--        eine Firma, die nein gesagt hat, waere wieder anschreibbar
--        geworden.
--
-- Das ist genau der Verlust, gegen den historie.db ueberhaupt existiert.
-- Gefunden ist er nur, weil die drei Tabellen noch LEER sind (0 Zeilen am
-- 03.11.2026) - passiert waere er beim ersten echten Widerspruch.
--
-- Was sich aendert:
--   * `kennung text NOT NULL DEFAULT ''` in allen drei Tabellen.
--   * Die Einmaligkeit haengt an der kennung, wie in SQLite.
--   * Die CHECK-Bedingung laesst die Domain als Zuordnung gelten.
--   * `firma_uid` bleibt und wird weiter gefuellt - Olivers Ansicht
--     verbindet darueber.
--
-- NACH dieser Datei gehoert 03-datawarehouse.sql noch einmal gelaufen:
-- die Ansicht bekommt dort einen dritten Weg zum Widerspruch (ueber die
-- kennung). Die Ansicht steht absichtlich nur an EINER Stelle, darum wird
-- sie dort erneuert und nicht hier kopiert.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/06-historie-kennung.sql
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/03-datawarehouse.sql
--
-- Beim ersten Start eines leeren Volumes legt 01-schema.sql alles schon
-- richtig an (die Ansicht in 03 braucht die Spalte, und die initdb-Skripte
-- laufen in Dateinamen-Reihenfolge - genau dieser Fehler ist mir am
-- 03.11.2026 bei 04 unterlaufen). Diese Datei ist dann ein Leerlauf.
-- Jeder Schritt ist darum idempotent.

BEGIN;

-- ------------------------------------------------------------ die Spalte

ALTER TABLE historie.kontakt
    ADD COLUMN IF NOT EXISTS kennung text NOT NULL DEFAULT '';
ALTER TABLE historie.uebergabe
    ADD COLUMN IF NOT EXISTS kennung text NOT NULL DEFAULT '';
ALTER TABLE historie.opt_out
    ADD COLUMN IF NOT EXISTS kennung text NOT NULL DEFAULT '';

COMMENT ON COLUMN historie.kontakt.kennung IS
    'Domain wie in historie.db - die Einmaligkeit haengt daran';
COMMENT ON COLUMN historie.uebergabe.kennung IS
    'Domain wie in historie.db - die Einmaligkeit haengt daran';
COMMENT ON COLUMN historie.opt_out.kennung IS
    'Domain wie in historie.db - ohne sie geht der Widerspruch verloren';


-- ------------------------------------------------------ was schon da war
--
-- Zeilen, die vor dieser Migration ankamen, tragen nur die uid. Die
-- Domain steht in kern.firma und wird nachgetragen - sonst haette
-- dieselbe Firma hinterher Zeilen mit und ohne kennung, und jede Abfrage
-- muesste beide Faelle treffen.

UPDATE historie.kontakt h SET kennung = f.kennung
  FROM kern.firma f
 WHERE h.firma_uid = f.firma_uid AND h.kennung = '' AND f.kennung <> '';
UPDATE historie.uebergabe h SET kennung = f.kennung
  FROM kern.firma f
 WHERE h.firma_uid = f.firma_uid AND h.kennung = '' AND f.kennung <> '';
UPDATE historie.opt_out h SET kennung = f.kennung
  FROM kern.firma f
 WHERE h.firma_uid = f.firma_uid AND h.kennung = '' AND f.kennung <> '';


-- ------------------------------------------------------- die Einmaligkeit
--
-- DROP IF EXISTS + ADD als Paar: zusammen sind die zwei idempotent, ein
-- blankes ADD CONSTRAINT waere es nicht. Fallen beim ADD Zeilen auf, die
-- sich doppeln, bricht die Migration ab - und das soll sie: zwei Zeilen,
-- die nach SQLite-Regel eine waeren, muss ein Mensch ansehen.

ALTER TABLE historie.kontakt
    DROP CONSTRAINT IF EXISTS kontakt_einmalig;
ALTER TABLE historie.kontakt
    ADD CONSTRAINT kontakt_einmalig
        UNIQUE NULLS NOT DISTINCT (kennung, person_email, nummer);

ALTER TABLE historie.uebergabe
    DROP CONSTRAINT IF EXISTS uebergabe_einmalig;
ALTER TABLE historie.uebergabe
    ADD CONSTRAINT uebergabe_einmalig
        UNIQUE NULLS NOT DISTINCT (kennung, name, datum);

ALTER TABLE historie.opt_out
    DROP CONSTRAINT IF EXISTS opt_out_einmalig;
ALTER TABLE historie.opt_out
    ADD CONSTRAINT opt_out_einmalig
        UNIQUE NULLS NOT DISTINCT (kennung, email);


-- --------------------------------------------------------- die Bedingung
--
-- Erweitert, nicht gelockert: ein Eintrag ohne alle drei bleibt
-- verboten. Nur die Domain zaehlt jetzt als Zuordnung mit - und sie IST
-- eine, denn die Sperrliste sperrt ueber sie.

ALTER TABLE historie.opt_out
    DROP CONSTRAINT IF EXISTS opt_out_braucht_firma_oder_email;
ALTER TABLE historie.opt_out
    ADD CONSTRAINT opt_out_braucht_firma_oder_email
        CHECK (firma_uid IS NOT NULL OR kennung <> '' OR email <> '');


-- ------------------------------------------------------------- Nachschlag

CREATE INDEX IF NOT EXISTS kontakt_kennung_idx
    ON historie.kontakt(kennung) WHERE kennung <> '';
CREATE INDEX IF NOT EXISTS uebergabe_kennung_idx
    ON historie.uebergabe(kennung) WHERE kennung <> '';
CREATE INDEX IF NOT EXISTS opt_out_kennung_idx
    ON historie.opt_out(kennung) WHERE kennung <> '';


-- Die Rechte haengen an der TABELLE, nicht je Spalte (02-rollen.sh), neue
-- Spalten sind also mit abgedeckt. Die Zeilen stehen trotzdem hier: laufen
-- sie ins Leere, kostet das nichts - waeren die Rechte doch je Spalte
-- vergeben, koennte der Sync die kennung nicht schreiben und wuerde sie
-- still auslassen. Historie bleibt NUR-ANHAENGEN fuer coldmail_sync: kein
-- UPDATE, kein DELETE.
GRANT SELECT, INSERT ON historie.kontakt   TO coldmail_sync;
GRANT SELECT, INSERT ON historie.uebergabe TO coldmail_sync;
GRANT SELECT, INSERT ON historie.opt_out   TO coldmail_sync;
GRANT SELECT ON historie.kontakt, historie.uebergabe, historie.opt_out
    TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (6, 'Phase 6 Schritt 2: historie.kennung - ohne sie ging der '
        'Widerspruch beim Umzug verloren')
ON CONFLICT (version) DO NOTHING;

COMMIT;
