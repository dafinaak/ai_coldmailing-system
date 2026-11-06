-- Phase 6, Schritt 6d (05.11.2026): die Entwuerfe des Kampagnen-Assistenten.
--
-- Vorher eine JSON-Datei je Entwurf unter <daten_dir>/entwuerfe/
-- (pipeline/assistent_entwurf.py). Jeder Schritt des Assistenten schreibt
-- sofort, damit ein geschlossener Tab nichts kostet.
--
-- WAS NICHT HIERHER ZIEHT: die Firmenlisten `<kennung>-firmen.json` im
-- selben Ordner. Die sind kein Entwurf, sondern die Eingabe eines Laufs
-- (`--firmen-datei` des Unterprozesses) und gehoeren damit zu den
-- Laufordnern, die als Dateien bleiben (Entscheidung zu Schritt 5).
--
-- Der Entwurf steht als ganzes Dokument in `inhalt` (jsonb): seine Form
-- waechst mit jedem Schritt des Assistenten, und eine Spalte je Feld
-- hiesse eine Migration je neuem Formularfeld. `angelegt` steht zusaetzlich
-- als Spalte, weil danach sortiert wird.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/12-entwurf.sql
--
-- Idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS betrieb;

CREATE TABLE IF NOT EXISTS betrieb.entwurf (
    -- Dieselbe Regel wie pipeline/assistent_entwurf._pfad(): die Kennung
    -- war ein Dateiname und bleibt so sauber.
    kennung  text PRIMARY KEY
             CONSTRAINT entwurf_kennung_sauber
             CHECK (kennung ~ '^[0-9A-Za-z_-]+$'),
    angelegt text  NOT NULL DEFAULT '',
    inhalt   jsonb NOT NULL,

    -- Die Kennung steht auch im Dokument. Laufen die beiden auseinander,
    -- laedt der Assistent unter der einen Kennung einen Entwurf mit der
    -- anderen - und speichert ihn dann unter der falschen.
    CONSTRAINT entwurf_kennung_gleich CHECK (inhalt->>'kennung' = kennung)
);

-- coldmail_read (Olivers DataWarehouse-Rolle) bekommt hier nichts: ein
-- Entwurf ist halbfertiger Kampagnentext, kein Firmendatum. Die
-- Standardrechte aus 09-sperrliste.sql gaeben ihm SELECT - darum
-- ausdruecklich weg.
REVOKE ALL ON betrieb.entwurf FROM PUBLIC;
REVOKE ALL ON betrieb.entwurf FROM coldmail_read;
GRANT USAGE ON SCHEMA betrieb TO coldmail_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON betrieb.entwurf TO coldmail_sync;

INSERT INTO public.schema_version (version, notiz) VALUES
    (12, 'Phase 6 Schritt 6d: betrieb.entwurf - vorher entwuerfe/*.json '
         '(ohne die Firmenlisten der Laeufe)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
