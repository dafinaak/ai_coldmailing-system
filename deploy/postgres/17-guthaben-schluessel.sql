-- Phase 7 (06.11.2026): betrieb.dropcontact_guthaben bekommt einen
-- Schluessel, der wirklich greift - und die Dubletten gehen weg.
--
-- WAS PASSIERT IST
--
-- Der erste echte Lauf von werkzeuge/ne-server.py hat die Tabelle auf
-- dem Server VERDOPPELT: 178 Zeilen hier, 356 drueben.
--
-- Der Grund: ihr Primaerschluessel ist `id` - eine Zeilennummer. Der
-- Sync laesst `id` mit Absicht weg (drueben hat die Tabelle ihre
-- eigenen), also konnte `ON CONFLICT DO NOTHING` nie greifen und jede
-- Zeile galt als neu.
--
-- Aufgefallen ist es nur, weil 356 genau 2 x 178 ist. Beim naechsten
-- Lauf waeren es 534 gewesen, dann 712 - und eine Zahl, die nur
-- steigt, sieht nicht nach Fehler aus. Genau dieselbe Falle wie bei
-- kern.entscheider, nur eine Tabelle weiter.
--
-- WAS DIESE DATEI TUT
--
--   1. Dubletten entfernen - je request_id bleibt die aelteste Zeile.
--   2. UNIQUE auf request_id. Danach kann der Sync darauf aufsetzen,
--      und ein zweiter Lauf aendert nichts mehr.
--
-- Punkt 1 ist das einzige DELETE in dieser ganzen Reihe von Skripten.
-- Es loescht nur, was durch den Fehler doppelt entstanden ist: bei
-- gleicher request_id ist die zweite Zeile dieselbe Antwort von
-- Dropcontact, nicht eine zweite Abfrage. Am 06.11.2026 nachgezaehlt:
-- 178 Zeilen, 178 verschiedene request_id, keine ohne.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/17-guthaben-schluessel.sql
--
-- Idempotent: ein zweiter Durchlauf findet keine Dubletten mehr und
-- legt die Bedingung nicht zweimal an.

BEGIN;

-- 1. Dubletten weg - die aelteste Zeile je request_id bleibt stehen.
DELETE FROM betrieb.dropcontact_guthaben a
 USING betrieb.dropcontact_guthaben b
 WHERE a.request_id = b.request_id
   AND a.request_id IS NOT NULL
   AND a.id > b.id;

-- 2. Der Schluessel, an dem der Sync kuenftig erkennt "kenne ich schon".
--    NULL waere hier erlaubt (UNIQUE laesst mehrere NULL zu) - am
--    06.11.2026 hatte keine Zeile eine leere request_id, und eine
--    Antwort von Dropcontact ohne request_id gibt es nicht.
ALTER TABLE betrieb.dropcontact_guthaben
    DROP CONSTRAINT IF EXISTS guthaben_request_einmalig;
ALTER TABLE betrieb.dropcontact_guthaben
    ADD CONSTRAINT guthaben_request_einmalig UNIQUE (request_id);

COMMENT ON CONSTRAINT guthaben_request_einmalig
    ON betrieb.dropcontact_guthaben IS
    'Damit der Server-Sync erkennt, was er schon hat - ohne ihn kam '
    'jede Zeile bei jedem Lauf noch einmal dazu (06.11.2026)';

INSERT INTO public.schema_version (version, notiz) VALUES
    (17, 'Phase 7: UNIQUE auf dropcontact_guthaben.request_id - ohne '
         'ihn verdoppelte der Server-Sync die Tabelle')
ON CONFLICT (version) DO NOTHING;

COMMIT;
