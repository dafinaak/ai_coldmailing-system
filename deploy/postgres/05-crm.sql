-- Phase 6, Schritt 1 (03.11.2026): die CRM-Kontakte nach Postgres.
--
-- Dafina: "postgras duhet me qene baza e vertet dhe atje duhet me shku te
-- dhenat" - alle Daten gehoeren in die Datenbank, nicht in Dateien neben
-- der Anwendung. Dieser Schritt ist der kleinste mit echten Daten
-- (kontakte.db: eine Tabelle, drei Zeilen) und darum der erste: er
-- beweist das Muster, bevor es die 44.825 Firmen trifft.
--
-- Die Spalten sind EXAKT die von kontakte.db. Das ist der Punkt: die
-- bestehenden Vertragstests laufen gegen BEIDE Speicher, SQLite und
-- Postgres, und muessen sich gleich verhalten. Weicht eines ab, faellt
-- der Test - nicht der Betrieb.
--
-- Darum auch `text` fuer die zwei Zeitstempel und NICHT timestamptz,
-- obwohl das hier die schoenere Wahl waere: kontakte.db speichert
-- ISO-Text ohne Zone, und die Tests pruefen die Zeichenkette genau
-- ("2026-07-29T12:00:00"). Ein timestamptz gaebe ein datetime-Objekt
-- zurueck und braeche den Vertrag. Gleichheit zuerst; eine Umstellung
-- auf echte Zeitstempel ist ein eigener, bewusster Schritt.
--
-- Ein CHECK auf die Stufe gibt es trotzdem - den konnte SQLite nicht
-- halten. kontakt_anlegen() setzte 'neuer_lead' fest und stufe_setzen()
-- prueefte in Python; ein direkter Schreibzugriff haette jeden Unsinn
-- hineinschreiben koennen.

BEGIN;

CREATE SCHEMA IF NOT EXISTS crm;

COMMENT ON SCHEMA crm IS
    'CRM-Kontakte des Team-Interface (Phase 6, Schritt 1) - fruehere kontakte.db';

CREATE TABLE IF NOT EXISTS crm.kontakt (
    email              text PRIMARY KEY,
    name               text NOT NULL DEFAULT '',
    firma              text NOT NULL DEFAULT '',
    kampagne           text NOT NULL DEFAULT '',
    stufe              text NOT NULL DEFAULT 'neuer_lead',
    -- ISO-Text ohne Zone, wie in kontakte.db - siehe Kopf.
    angelegt_am        text NOT NULL,
    stufe_geaendert_am text NOT NULL,

    CONSTRAINT kontakt_stufe_bekannt CHECK (stufe IN (
        'neuer_lead', 'demo_termin', 'nachfassen',
        'angebot', 'gewonnen', 'verloren'))
);

COMMENT ON TABLE crm.kontakt IS
    'Je E-Mail genau ein Kontakt. Duplikate werden abgewiesen, nichts '
    'wird still ueberschrieben (Entscheidung 29.07.2026).';

-- Die zwei Filter, die die CRM-Seite stellt: je Kampagne und je Stufe.
CREATE INDEX IF NOT EXISTS kontakt_kampagne_idx ON crm.kontakt (kampagne);
CREATE INDEX IF NOT EXISTS kontakt_stufe_idx    ON crm.kontakt (stufe);

-- Das Interface schreibt hier - anders als in kern, wo es nur der Sync
-- tut. Es verbindet sich darum als coldmail_sync. coldmail_read bleibt
-- lesend: Oliver sieht das CRM nicht, aber eine Rolle, die irgendwo
-- schreiben darf, wo sie nur lesen soll, ist schwerer zu bemerken als
-- eine, die zu wenig darf.
GRANT USAGE ON SCHEMA crm TO coldmail_sync, coldmail_read;
GRANT SELECT, INSERT, UPDATE, DELETE ON crm.kontakt TO coldmail_sync;
GRANT SELECT ON crm.kontakt TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (5, 'Phase 6 Schritt 1: crm.kontakt (fruehere kontakte.db)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
