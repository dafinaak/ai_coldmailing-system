-- Phase 6, Schritt 3 (03.11.2026): die Identitaet zieht nach Postgres.
--
-- Dafina: "master.db duhet ne postgres edhe kjo asnje gje sbon me u rujt
-- mo ne sqlite". Die Firmen koennen aber nicht vor der Identitaet gehen:
-- jede Firmenzeile traegt eine `firma_uid`, und die kommt aus stamm.db.
-- Lagen die Firmen hier und die Nummern weiter in einer SQLite-Datei,
-- waere "nichts mehr in SQLite" nicht wahr.
--
-- Die Regeln von Dafina (08.09.2026) gelten unveraendert:
--
--     eine kennung = eine firma_uid
--     KEIN automatisches Zusammenlegen - nicht nach Name, nicht nach
--     Name + PLZ
--     zusammengelegt wird nur von Hand, ueber set_alias()
--
-- EIGENES SCHEMA, keine Tabelle in `kern`. `kern` ist der Spiegel von
-- master.db und jederzeit neu baubar; die Identitaet ist es nicht. Genau
-- dieselbe Begruendung wie bei den drei getrennten SQLite-Dateien: die
-- Trennung soll nicht davon abhaengen, dass jemand beim naechsten Umbau
-- an etwas denkt.
--
-- DIE NUMMERN BLEIBEN IN PYTHON BERECHNET ("f-" + sha256(kennung)[:12]).
-- Postgres vergibt hier NIE selbst eine Id - dieselbe Zusage wie in
-- 01-schema.sql fuer kern.firma. Darum gibt es in diesem Skript keine
-- Identity, keinen Default und keine Sequenz auf firma_uid. Zwei
-- Stellen, die Ids erzeugen, heissen nach der ersten Wiederherstellung
-- zwei Wahrheiten darueber, welche Firma welche ist.
--
-- Gemessen am 03.11.2026, VOR dem Umzug: 44.825 Zeilen, 0 Aliase, und
-- 0 Nummern, die sich nicht aus ihrer kennung nachrechnen lassen. Dieser
-- Umzug ist deshalb vollstaendig pruefbar, ohne der Datei zu glauben -
-- nach dem ersten Alias ginge das nie wieder.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/07-stamm.sql
--
-- Keine Ansicht haengt an diesem Schema, darum steht es nur HIER und
-- nicht zusaetzlich in 01-schema.sql - anders als bei den Spalten der
-- Phasen 5 und 6, wo die Reihenfolge der initdb-Skripte eine Rolle
-- spielte. Jeder Schritt ist trotzdem idempotent.

BEGIN;

CREATE SCHEMA IF NOT EXISTS stamm;

COMMENT ON SCHEMA stamm IS
    'Identitaet der Firmen - wird NIE geloescht, nicht neu baubar';


-- ----------------------------------------------------------- firma_uid
--
-- firma_uid ist ABSICHTLICH nicht unique. Ein UNIQUE saehe sauber aus
-- und machte set_alias() unmoeglich: nach einer Zusammenlegung zeigen
-- zwei kennungen auf dieselbe uid, und die alte Zeile traegt die des
-- ueberlebenden Satzes.

CREATE TABLE IF NOT EXISTS stamm.firma_uid (
    kennung     text PRIMARY KEY,
    firma_uid   text NOT NULL,
    angelegt_am text NOT NULL
);

CREATE INDEX IF NOT EXISTS stamm_uid_idx ON stamm.firma_uid(firma_uid);

COMMENT ON TABLE stamm.firma_uid IS
    'eine kennung = eine firma_uid. Nummer in Python berechnet, nie hier';
COMMENT ON COLUMN stamm.firma_uid.firma_uid IS
    'Absichtlich NICHT unique - sonst waere set_alias unmoeglich';


-- --------------------------------------------------------------- alias
--
-- Jede Zusammenlegung, die ein Mensch gemacht hat. `notiz` ist das, was
-- sie Monate spaeter erklaerbar macht - wer sie entschieden hat und
-- warum.

CREATE TABLE IF NOT EXISTS stamm.alias (
    kennung    text PRIMARY KEY,
    ziel       text NOT NULL,
    notiz      text NOT NULL DEFAULT '',
    gesetzt_am text NOT NULL,

    -- 'a' -> 'a' waere eine Zusammenlegung ohne Ziel. In SQLite faengt
    -- set_alias() das ab; hier faengt es zusaetzlich die Datenbank, denn
    -- eine solche Zeile wuerde beim Aufloesen endlos kreisen.
    CONSTRAINT alias_nicht_auf_sich_selbst CHECK (kennung <> ziel)
);

COMMENT ON TABLE stamm.alias IS
    'Von Hand gemachte Zusammenlegungen - umkehrbar mit alias_loesen()';


-- ---------------------------------------------------------------- Rechte
--
-- HIER wird eine Zusage aus einem Kommentar ein RECHT.
--
-- "stamm.db wird nie geloescht" stand bisher im Kopf von
-- pipeline/stamm_db.py, und ein Test liest den Schema-TEXT auf DROP und
-- DELETE. Ein Satz haelt niemanden auf, ein fehlendes Recht schon:
-- coldmail_sync bekommt auf firma_uid KEIN DELETE.
--
-- Warum das der eine Schaden ist, den man nicht zuruecknehmen kann:
-- geht die Identitaet verloren und rechnet jemand die Nummern neu, dann
-- sind alle von Hand gemachten Zusammenlegungen lautlos aufgeloest, und
-- kern.firma zeigt auf Nummern, die keine Rechnung mehr erzeugt. Der
-- Schaden ist still und teilweise falsch - schlimmer als ein lauter.
--
-- Auf `alias` steht das Verbot NICHT: "eine Zusammenlegung, die niemand
-- zurueckdrehen kann, ist eine, die niemand zu machen wagt."
-- alias_loesen() braucht das DELETE, und die zwei Tabellen haben darum
-- verschiedene Zusagen.

REVOKE ALL ON SCHEMA stamm FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA stamm FROM PUBLIC;

GRANT USAGE ON SCHEMA stamm TO coldmail_sync, coldmail_read;

GRANT SELECT, INSERT, UPDATE         ON stamm.firma_uid TO coldmail_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON stamm.alias     TO coldmail_sync;
GRANT SELECT ON stamm.firma_uid, stamm.alias TO coldmail_read;

-- Eine Tabelle, die SPAETER in diesem Schema entsteht, soll nicht
-- rechtlos sein - sonst reicht jemand im Eifer ein breites GRANT nach
-- und das DELETE-Verbot oben ist still wieder da. Dieselbe Vorsorge wie
-- in 02-rollen.sh fuer kern und historie.
ALTER DEFAULT PRIVILEGES IN SCHEMA stamm
    GRANT SELECT, INSERT, UPDATE ON TABLES TO coldmail_sync;
ALTER DEFAULT PRIVILEGES IN SCHEMA stamm
    GRANT SELECT ON TABLES TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (7, 'Phase 6 Schritt 3: Schema stamm (fruehere stamm.db) - '
        'kein DELETE auf firma_uid')
ON CONFLICT (version) DO NOTHING;

COMMIT;
