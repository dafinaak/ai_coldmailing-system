-- Phase 6, Schritt 7 (05.11.2026): Freigabe und Versand.
--
-- Vorher lag dieser Zustand als Dateien IM Laufordner:
--
--     FREIGABE.txt                Texte freigegeben (pipeline/approval.py)
--     freigabe-status.json        Haken je Empfaenger und Schritt
--     abgelehnt.json              Veto - danach geht NICHTS mehr raus
--     versand-freigabe.json       Mensch gibt DEN VERSAND frei (21.08.2026)
--     versand.json                Kampagne bei Instantly angelegt
--     versand_komplett.json       Leads uebergeben - "rausgegangen"
--     versand_ausgeschlossen.json Sammeladressen, die nicht mitgingen
--     aktiviert.json              wer die Kampagne gestartet hat
--
-- Die Laufordner selbst bleiben Dateien (Entscheidung zu Schritt 5).
-- Hierher zieht nur, was entscheidet, OB etwas rausgeht.
--
-- EIN LAUF heisst hier "<kunde-slug>/<zeitstempel>" - die letzten zwei
-- Teile seines Ordners, nicht der ganze Pfad. Derselbe Lauf liegt auf dem
-- Mac und auf dem Server unter verschiedenen Pfaden; seine Freigabe muss
-- trotzdem dieselbe sein.
--
-- DREI ZUSTAENDE SIND UNVERAENDERLICH, und zwar in der Datenbank, nicht
-- nur im Code (Trigger unten):
--
--     abgelehnt         ein Veto, das man loeschen kann, ist keines
--     versand           geloescht hiesse: die naechste Uebergabe legt eine
--                       ZWEITE Kampagne an
--     versand_komplett  geloescht hiesse: der Lauf gilt als nie
--                       rausgegangen - fuer die Dublettenpruefung aller
--                       spaeteren Laeufe (pipeline/dedupe.py) und fuer die
--                       Freigabeseite, die ihn wieder anbieten wuerde
--
-- Der Trigger gilt auch fuer den Eigentuemer. Wer einen solchen Zustand
-- wirklich zuruecknehmen muss, tut das bewusst: Trigger abschalten, mit
-- Namen und Grund in project-context.md.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/15-lauf-zustand.sql
--
-- Idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS betrieb;

CREATE TABLE IF NOT EXISTS betrieb.lauf_zustand (
    lauf   text NOT NULL
           CONSTRAINT lauf_zustand_lauf_form CHECK (lauf ~ '^[^/]+/[^/]+$'),
    name   text NOT NULL
           CONSTRAINT lauf_zustand_name_bekannt CHECK (name IN (
               'freigabe', 'freigabe_status', 'abgelehnt',
               'versand_freigabe', 'versand', 'versand_komplett',
               'versand_ausgeschlossen', 'aktiviert',
               -- Dieser Lauf ist umgezogen: alte Dateien in seinem Ordner
               -- sind ab jetzt nur noch Original, nicht mehr Zustand
               -- (pipeline/lauf_zustand.py).
               '_umgezogen')),
    inhalt jsonb NOT NULL,
    geschrieben_am timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (lauf, name),

    -- Eine Versand-Freigabe ohne Kampagne oder ohne Menschen ist keine
    -- (pipeline/versand_freigabe.erteilen prueft dasselbe).
    CONSTRAINT lauf_zustand_versand_freigabe_vollstaendig CHECK (
        name <> 'versand_freigabe'
        OR (COALESCE(inhalt->>'campaign_id', '') <> ''
            AND COALESCE(inhalt->>'freigegeben_von', '') <> '')),

    -- Wer "angelegt" oder "uebergeben" sagt, nennt die Kampagne.
    CONSTRAINT lauf_zustand_versand_mit_kampagne CHECK (
        name NOT IN ('versand', 'versand_komplett')
        OR COALESCE(inhalt->>'campaign_id', '') <> '')
);

-- Fuer die Dublettenpruefung und die Wartende-Zaehlung: "welche Laeufe
-- haben diesen Zustand" in einer Abfrage.
CREATE INDEX IF NOT EXISTS lauf_zustand_name_idx
    ON betrieb.lauf_zustand(name);


CREATE OR REPLACE FUNCTION betrieb.lauf_zustand_bleibt()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'TRUNCATE' THEN
        RAISE EXCEPTION 'betrieb.lauf_zustand wird nicht geleert'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF OLD.name IN ('abgelehnt', 'versand', 'versand_komplett',
                    '_umgezogen') THEN
        RAISE EXCEPTION 'Zustand % von Lauf % ist unveraenderlich (%)',
            OLD.name, OLD.lauf, TG_OP
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS lauf_zustand_bleibt ON betrieb.lauf_zustand;
CREATE TRIGGER lauf_zustand_bleibt
    BEFORE UPDATE OR DELETE ON betrieb.lauf_zustand
    FOR EACH ROW EXECUTE FUNCTION betrieb.lauf_zustand_bleibt();

DROP TRIGGER IF EXISTS lauf_zustand_nicht_leeren ON betrieb.lauf_zustand;
CREATE TRIGGER lauf_zustand_nicht_leeren
    BEFORE TRUNCATE ON betrieb.lauf_zustand
    FOR EACH STATEMENT EXECUTE FUNCTION betrieb.lauf_zustand_bleibt();


-- Einmalige Freigaben fuer Postfach-Antworten (web/antwort_freigabe.py).
-- Vorher je Freigabe eine leere Datei postfach-antworten/<sha256>.verbraucht,
-- angelegt mit O_EXCL. Der Primaerschluessel tut hier dasselbe: dieselbe
-- Freigabe ein zweites Mal einzutragen scheitert, auch wenn zwei Anfragen
-- gleichzeitig kommen.
CREATE TABLE IF NOT EXISTS betrieb.antwort_verbraucht (
    digest        text PRIMARY KEY
                  CONSTRAINT antwort_verbraucht_sha256
                  CHECK (digest ~ '^[0-9a-f]{64}$'),
    verbraucht_am timestamptz NOT NULL DEFAULT now()
);


-- ---------------------------------------------------------------- Rechte
--
-- coldmail_read (Olivers Lese-Rolle) bekommt hier nichts: das ist
-- Versandsteuerung, kein Firmendatum.

REVOKE ALL ON betrieb.lauf_zustand, betrieb.antwort_verbraucht FROM PUBLIC;
REVOKE ALL ON betrieb.lauf_zustand, betrieb.antwort_verbraucht
    FROM coldmail_read;
GRANT USAGE ON SCHEMA betrieb TO coldmail_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON betrieb.lauf_zustand TO coldmail_sync;
-- Eine verbrauchte Freigabe wird nie wieder frei.
GRANT SELECT, INSERT ON betrieb.antwort_verbraucht TO coldmail_sync;
REVOKE UPDATE, DELETE, TRUNCATE ON betrieb.antwort_verbraucht
    FROM coldmail_sync;

INSERT INTO public.schema_version (version, notiz) VALUES
    (15, 'Phase 6 Schritt 7: betrieb.lauf_zustand (Freigabe und Versand, '
         'vorher Dateien im Laufordner) + betrieb.antwort_verbraucht')
ON CONFLICT (version) DO NOTHING;

COMMIT;
