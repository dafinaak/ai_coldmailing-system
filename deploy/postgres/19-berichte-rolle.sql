-- Phase 8 (10.11.2026): Oliver bekommt eine Seite, und das Interface
-- bekommt endlich Rollen.
--
-- WARUM DIE ROLLE, NICHT NUR DIE SEITE
--
-- `betrieb.benutzer` hatte drei Spalten: id, name, passwort_hash. Keine
-- Rolle. Wer sich anmeldet, kommt also ueberall hin - auch an die
-- Kampagnen und an den Versand. Ein Konto fuer Oliver haette ihm das
-- mitgegeben, und das steht gegen die Regel, die ueber allem steht:
-- keine Kampagne startet ohne Dafinas Wort, jedes Mal einzeln.
--
-- Darum zuerst die Rolle, dann die Seite.
--
--   rolle = 'team'      alles wie bisher. Default, also aendert sich
--                       fuer die vorhandenen Konten nichts.
--   rolle = 'berichte'  NUR die Berichtsseite. Durchgesetzt wird das in
--                       der Middleware (web/auth.py), nicht pro Route -
--                       so ist auch jede SPAETERE Seite automatisch zu,
--                       ohne dass jemand daran denken muss.
--
-- CHECK und nicht freier Text: ein Tippfehler ('bericht') wuerde sonst
-- als unbekannte Rolle durchgehen, und unbekannt darf hier nicht
-- "irgendwie erlaubt" heissen.
--
-- WAS OLIVER SIEHT
--
-- Dafina, 10.11.2026: "vetem ato per fushate" - nur die Firmen, die
-- kampagnenfaehig sind. 1.336 von 44.825 (Stand heute).
--
-- Gefiltert wird in der DATENBANK, nicht auf der Seite. Eine eigene
-- Ansicht, und sein Lesezugriff geht auf SIE - nicht auf die grosse.
-- Ein Fehler im Seitencode kann damit keine Firma zeigen, die nicht
-- hineingehoert, weil sie in seiner Ansicht gar nicht vorkommt.
--
-- ACHTUNG, EINE FALLE
--
-- `SELECT *` friert die Spaltenliste beim ANLEGEN ein. Wer spaeter in
-- `public.datawarehouse` eine Spalte hinzufuegt oder entfernt (so wie
-- 18-datawarehouse-datum.sql es getan hat), muss DIESE Ansicht
-- mit-erneuern - sonst zeigt Oliver still die alten Spalten.
--
-- Dagegen steht ein Test:
--   tests/postgres/test_berichte_ansicht.py
--       ::test_beide_ansichten_haben_dieselben_spalten
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/19-berichte-rolle.sql
--
-- Idempotent: ADD COLUMN IF NOT EXISTS, DROP CONSTRAINT IF EXISTS vor
-- ADD, DROP VIEW IF EXISTS vor CREATE, ON CONFLICT DO NOTHING.

BEGIN;

-- 1. Die Rolle am Benutzer.
ALTER TABLE betrieb.benutzer
    ADD COLUMN IF NOT EXISTS rolle text NOT NULL DEFAULT 'team';

ALTER TABLE betrieb.benutzer
    DROP CONSTRAINT IF EXISTS benutzer_rolle_bekannt;
ALTER TABLE betrieb.benutzer
    ADD CONSTRAINT benutzer_rolle_bekannt
    CHECK (rolle IN ('team', 'berichte'));

COMMENT ON COLUMN betrieb.benutzer.rolle IS
    '''team'' = alles wie bisher; ''berichte'' = nur die Berichtsseite. '
    'Durchgesetzt in web/auth.py (Middleware), damit auch spaetere '
    'Seiten automatisch zu sind (10.11.2026)';

-- 2. Olivers Ansicht: nur die kampagnenfaehigen Firmen.
DROP VIEW IF EXISTS public.datawarehouse_kampagne;
CREATE VIEW public.datawarehouse_kampagne AS
    SELECT * FROM public.datawarehouse WHERE campaign_eligible;

COMMENT ON VIEW public.datawarehouse_kampagne IS
    'Nur kampagnenfaehige Firmen (Dafina, 10.11.2026: "vetem ato per '
    'fushate"). Die Berichtsseite liest NUR hier. Achtung: SELECT * '
    'friert die Spalten ein - wird public.datawarehouse geaendert, muss '
    'diese Ansicht mit erneuert werden.';

-- 3. Lesen darf sie coldmail_read - die Rolle gibt es schon
--    (02-rollen.sh), und POSTGRES_READ_URL steht schon in .env. Also
--    kein neues Passwort, das auf zwei Maschinen gepflegt werden muss.
--
--    Dass coldmail_read AUCH die grosse Ansicht und crm.kontakt lesen
--    darf, ist bekannt und bleibt so: das war ihr Zweck. Die Mauer fuer
--    die Seite ist die Ansicht oben plus der Umstand, dass die Seite
--    kein freies SQL anbietet - sie fragt genau eine Ansicht.
GRANT SELECT ON public.datawarehouse_kampagne TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (19, 'Phase 8: betrieb.benutzer.rolle (team/berichte) und '
         'public.datawarehouse_kampagne - nur kampagnenfaehige Firmen')
ON CONFLICT (version) DO NOTHING;

COMMIT;
