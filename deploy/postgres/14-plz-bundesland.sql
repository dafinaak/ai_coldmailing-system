-- Phase 6, Schritt 6f (05.11.2026): Postleitzahl -> Bundesland.
--
-- Vorher daten/plz-bundesland.json (1.614 Postleitzahlen): einmal beim
-- oeffentlichen PLZ-Register nachgefragt (werkzeuge/bundesland-fuellen.py),
-- danach ein Nachschlag ohne Netz beim Bau der Firmenliste
-- (pipeline/master_db.py -> pipeline/bundesland.py).
--
-- Neben "alles in Postgres" gibt es dafuer einen eigenen Grund: auf dem
-- Server musste diese Datei unter <DATEN_DIR>/daten/ liegen, und am
-- 05.11.2026 fehlte genau dieser Ordner dort (deploy/DEPLOY.md). Ohne die
-- Datei bleibt das Bundesland jeder Firma leer - kein Fehler, nur ein
-- leeres Feld in Olivers Liste. In Postgres reist der Nachschlag mit der
-- Datenbank.
--
-- Ein leeres `bundesland` ist ein ECHTER Wert: die Postleitzahl liegt in
-- zwei Bundeslaendern, und es wird nichts behauptet (bundesland.aus_orten).
-- Eine fehlgeschlagene Abfrage dagegen steht gar nicht hier.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/14-plz-bundesland.sql
--
-- Idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS betrieb;

CREATE TABLE IF NOT EXISTS betrieb.plz_bundesland (
    plz        text PRIMARY KEY
               CONSTRAINT plz_bundesland_fuenf_ziffern
               CHECK (plz ~ '^[0-9]{5}$'),
    bundesland text NOT NULL DEFAULT ''
);

REVOKE ALL ON betrieb.plz_bundesland FROM PUBLIC;
GRANT USAGE ON SCHEMA betrieb TO coldmail_sync, coldmail_read;
GRANT SELECT, INSERT, UPDATE, DELETE ON betrieb.plz_bundesland
    TO coldmail_sync;
GRANT SELECT ON betrieb.plz_bundesland TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (14, 'Phase 6 Schritt 6f: betrieb.plz_bundesland - vorher '
         'daten/plz-bundesland.json')
ON CONFLICT (version) DO NOTHING;

COMMIT;
