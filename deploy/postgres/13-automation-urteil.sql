-- Phase 6, Schritt 6e (05.11.2026): die Pool-Klassifikation.
--
-- Vorher daten/automation-klassifikation.json (1,8 MB, 4.964 Firmen):
-- je Firma EIN Automatisierungs-Urteil, von der KI gegen Geld gefaellt
-- (pipeline/automation_klassifikation.py). master_db.bauen() und die
-- Pflichtpruefung im Kampagnen-Lauf lesen es und sparen sich damit jeden
-- zweiten KI-Aufruf.
--
-- WARUM NICHT IN `kern`: kern ist ein Spiegel und jederzeit neu baubar.
-- Diese Urteile sind es nicht - sie neu zu bauen heisst, sie neu zu
-- bezahlen. Darum `betrieb`, und darum darf coldmail_sync sie
-- UEBERSCHREIBEN (neu pruefen ist eine normale Entscheidung,
-- --neu-pruefen), aber nicht LOESCHEN.
--
-- Die Spalten heissen wie die Felder der Datei, und die Werte bleiben
-- Text (auch automation_checked_at): pipeline/master_db.py kopiert sie
-- unveraendert in die Firmenzeile. Gleichheit vor Eleganz.
--
-- Der Schluessel ist die Kennung, wie in der Datei - nicht firma_uid.
-- Das Urteil faellt beim Sammeln, oft bevor die Firma eine uid hat, und
-- haengt darum an nichts in `kern` oder `stamm`.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/13-automation-urteil.sql
--
-- Idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS betrieb;

CREATE TABLE IF NOT EXISTS betrieb.automation_urteil (
    kennung                    text PRIMARY KEY
                               CONSTRAINT automation_urteil_kennung_da
                               CHECK (kennung <> ''),
    name                       text NOT NULL DEFAULT '',

    -- Nur die drei Werte, die pipeline.automation_klassifikation kennt.
    -- Ein anderer Wert faellt bei urteile_je_firma() durch das Raster
    -- ("bekannt" ist er dann nicht) und wuerde still neu bezahlt.
    offers_automation_services text NOT NULL
        CONSTRAINT automation_urteil_wert
        CHECK (offers_automation_services IN ('yes', 'no', 'uncertain')),

    automation_check_reason    text NOT NULL DEFAULT '',
    automation_check_source    text NOT NULL DEFAULT '',
    automation_checked_at      text NOT NULL DEFAULT ''
);

REVOKE ALL ON betrieb.automation_urteil FROM PUBLIC;
-- 09-sperrliste.sql gibt coldmail_sync in `betrieb` standardmaessig auch
-- DELETE. Hier wird es genommen: ein bezahltes Urteil verschwindet nicht.
REVOKE DELETE, TRUNCATE ON betrieb.automation_urteil FROM coldmail_sync;
GRANT USAGE ON SCHEMA betrieb TO coldmail_sync, coldmail_read;
GRANT SELECT, INSERT, UPDATE ON betrieb.automation_urteil TO coldmail_sync;
GRANT SELECT ON betrieb.automation_urteil TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (13, 'Phase 6 Schritt 6e: betrieb.automation_urteil - vorher '
         'daten/automation-klassifikation.json')
ON CONFLICT (version) DO NOTHING;

COMMIT;
