-- Phase 6, Schritt 8 (05.11.2026): die Kunden (Angebote).
--
-- Vorher je Kunde eine Datei kunden/<name>.yaml im Datenverzeichnis.
-- Geschrieben von der Oberflaeche (web/routen/kunden.py), vom Assistenten
-- (web/routen/assistent.py, auch NACH dem Start eines Laufs: Schritt 5
-- traegt Postfach und Versandmodus nach) und von pipeline/offer.py.
-- Gelesen vom Lauf, vom Laufmanager und vor jedem Versand von der
-- Freigabeseite - die liest den Kunden NEU, damit der in Schritt 5
-- gewaehlte Versandmodus gilt.
--
-- DER SCHLUESSEL BLEIBT DER DATEINAME. "kunden/acme.yaml" steht in
-- kunde_pfad.json und auftrag_meta.json jedes Laufordners, in den
-- Entwuerfen und als Argument des Unterprozesses. Hier heisst der Kunde
-- "acme"; pipeline/kunden_speicher.py uebersetzt. Diesen Bezeichner zu
-- aendern, waere ein eigener Umbau aller Laufordner gewesen - fuer nichts.
--
-- `inhalt` ist die YAML-Abbildung, unveraendert (jsonb). Felder, die das
-- Formular nicht kennt (von Hand ergaenzte Notizen), bleiben erhalten -
-- dieselbe Zusage wie in web/routen/kunden._bestehende_daten.
--
-- `datei_hash`: sha256 der Datei beim Umzug. Liegt die Datei danach noch
-- da und hat sich geaendert, hat jemand das alte Original bearbeitet -
-- und diese Aenderung wuerde sonst still ignoriert. pipeline/
-- kunden_speicher.py haelt dann an.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/16-kunde.sql
--
-- Idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS betrieb;

CREATE TABLE IF NOT EXISTS betrieb.kunde (
    name        text PRIMARY KEY
                CONSTRAINT kunde_name_dateiname
                CHECK (name ~ '^[0-9A-Za-z._-]+$' AND name !~ '^\.'),
    inhalt      jsonb NOT NULL
                CONSTRAINT kunde_inhalt_ist_objekt
                CHECK (jsonb_typeof(inhalt) = 'object'),
    datei_hash  text,
    geaendert_am timestamptz NOT NULL DEFAULT now()
);

-- Kein DELETE: Laufordner zeigen auf ihren Kunden, und die Freigabeseite
-- liest ihn vor dem Versand neu. Ein geloeschter Kunde hiesse: ein
-- freigegebener Lauf kann nicht mehr versendet - oder schlimmer, ein
-- neuer Kunde gleichen Namens wird unter ihm versendet. Die Oberflaeche
-- bietet kein Loeschen an.
-- coldmail_read bekommt nichts: Angebotstexte sind kein Firmendatum.
REVOKE ALL ON betrieb.kunde FROM PUBLIC;
REVOKE ALL ON betrieb.kunde FROM coldmail_read;
GRANT USAGE ON SCHEMA betrieb TO coldmail_sync;
GRANT SELECT, INSERT, UPDATE ON betrieb.kunde TO coldmail_sync;
REVOKE DELETE, TRUNCATE ON betrieb.kunde FROM coldmail_sync;

INSERT INTO public.schema_version (version, notiz) VALUES
    (16, 'Phase 6 Schritt 8: betrieb.kunde - vorher kunden/*.yaml; '
         'Schluessel bleibt der Dateiname')
ON CONFLICT (version) DO NOTHING;

COMMIT;
