-- Phase 7 (10.11.2026): zwei Spalten in Olivers Ansicht sagten nichts.
--
-- WAS GEFUNDEN WURDE
--
-- `created_at` und `updated_at` trugen bei ALLEN 44.825 Firmen denselben
-- Wert: 2026-11-05 10:38:09 UTC. Das ist der Zeitpunkt, an dem
-- master_db.bauen() die Tabelle zuletzt neu geschrieben hat - die
-- Tabelle wird jedes Mal komplett neu gebaut, also bekommt jede Zeile
-- denselben Stempel.
--
-- Wer die Ansicht liest, versteht `created_at` aber als "seit wann
-- kennen wir diese Firma". Die Spalte beantwortet eine andere Frage als
-- die, die sie zu beantworten scheint - und das ist schlimmer als keine
-- Spalte, weil es niemandem auffaellt.
--
-- WAS DIESE DATEI TUT (Entscheidung Dafina, 10.11.2026)
--
--   `created_at`  ->  das echte Datum aus stamm.firma_uid.angelegt_am
--   `updated_at`  ->  fallen gelassen; ein echtes Aenderungsdatum
--                     haben wir nicht, und ein erfundenes ist schlimmer
--                     als keines.
--
-- Olivers 46 Spalten (Platz 1 bis 46) werden NICHT angefasst. Betroffen
-- sind nur unsere eigenen Felder dahinter; aus 13 werden 12, die
-- Ansicht hat danach 58 Spalten. Die Excel-Datei, die Oliver
-- zugeschickt bekommt, hat unsere Felder ohnehin nicht - sie aendert
-- sich nicht.
--
-- WARUM DROP UND NICHT CREATE OR REPLACE
--
-- CREATE OR REPLACE VIEW kann Spalten nur HINTEN anhaengen, keine
-- entfernen. Darum steht hier die ganze Ansicht noch einmal, aus
-- 03-datawarehouse.sql erzeugt und nicht abgeschrieben. 03 bleibt
-- unberuehrt: sie ist der Stand von Phase 4/5, diese Datei der von
-- Phase 7. Auf einem leeren Volume laufen beide der Reihe nach.
--
--     docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
--         < deploy/postgres/18-datawarehouse-datum.sql
--
-- Idempotent: DROP ... IF EXISTS, und die Version wird nur einmal
-- eingetragen.

BEGIN;

DROP VIEW IF EXISTS public.datawarehouse;

CREATE VIEW public.datawarehouse AS

-- Herkunft je Firma, wie in der Excel-Liste: bis zu vier Belege, danach
-- ein Auslassungszeichen, damit niemand die Aufzaehlung fuer vollstaendig
-- haelt.
WITH erstmals AS (
    -- Seit wann kennen wir die Firma. MIN und GROUP BY, nicht einfach
    -- ein JOIN: nach set_alias() koennen ZWEI kennung denselben
    -- firma_uid haben, und ein JOIN wuerde Olivers Zeile dann
    -- verdoppeln. Heute gibt es keine Zusammenlegung (alias = 0), also
    -- waere der Fehler unsichtbar - bis zur ersten.
    SELECT firma_uid, MIN(angelegt_am) AS angelegt_am
      FROM stamm.firma_uid
     GROUP BY firma_uid
),
quellen_nummeriert AS (
    SELECT firma_uid,
           ROW_NUMBER() OVER (PARTITION BY firma_uid ORDER BY id) AS nr,
           COUNT(*)     OVER (PARTITION BY firma_uid)             AS gesamt,
           NULLIF(concat_ws(' ',
               NULLIF(provider, ''),
               NULLIF('(' || concat_ws(', ', NULLIF(herkunft, ''),
                                             NULLIF(collected_at, '')) || ')',
                      '()')), '') AS beleg
    FROM kern.firma_quelle
),
quellen AS (
    SELECT firma_uid,
           NULLIF(string_agg(beleg, '; ' ORDER BY nr)
                  || CASE WHEN MAX(gesamt) > 4 THEN ' …' ELSE '' END,
                  '') AS text
    FROM quellen_nummeriert
    WHERE nr <= 4
    GROUP BY firma_uid
),

-- A-E: die ersten fuenf Personen je Firma. Die sechste und alle weiteren
-- bleiben in kern.entscheider stehen - sie werden hier nur nicht gezeigt.
-- Die Reihenfolge ist die, in der der Sync sie schreibt (nach Rang
-- sortiert), deshalb ORDER BY id.
entscheider_nummeriert AS (
    SELECT firma_uid, bereich, name, rolle, telefon, email,
           ROW_NUMBER() OVER (PARTITION BY firma_uid ORDER BY id) AS nr
    FROM kern.entscheider
),
ae AS (
    SELECT firma_uid,
        MAX(bereich) FILTER (WHERE nr = 1) AS a_bereich,
        MAX(name)    FILTER (WHERE nr = 1) AS a_name,
        MAX(rolle)   FILTER (WHERE nr = 1) AS a_rolle,
        MAX(telefon) FILTER (WHERE nr = 1) AS a_tel,
        MAX(email)   FILTER (WHERE nr = 1) AS a_mail,
        MAX(bereich) FILTER (WHERE nr = 2) AS b_bereich,
        MAX(name)    FILTER (WHERE nr = 2) AS b_name,
        MAX(rolle)   FILTER (WHERE nr = 2) AS b_rolle,
        MAX(telefon) FILTER (WHERE nr = 2) AS b_tel,
        MAX(email)   FILTER (WHERE nr = 2) AS b_mail,
        MAX(bereich) FILTER (WHERE nr = 3) AS c_bereich,
        MAX(name)    FILTER (WHERE nr = 3) AS c_name,
        MAX(rolle)   FILTER (WHERE nr = 3) AS c_rolle,
        MAX(telefon) FILTER (WHERE nr = 3) AS c_tel,
        MAX(email)   FILTER (WHERE nr = 3) AS c_mail,
        MAX(bereich) FILTER (WHERE nr = 4) AS d_bereich,
        MAX(name)    FILTER (WHERE nr = 4) AS d_name,
        MAX(rolle)   FILTER (WHERE nr = 4) AS d_rolle,
        MAX(telefon) FILTER (WHERE nr = 4) AS d_tel,
        MAX(email)   FILTER (WHERE nr = 4) AS d_mail,
        MAX(bereich) FILTER (WHERE nr = 5) AS e_bereich,
        MAX(name)    FILTER (WHERE nr = 5) AS e_name,
        MAX(rolle)   FILTER (WHERE nr = 5) AS e_rolle,
        MAX(telefon) FILTER (WHERE nr = 5) AS e_tel,
        MAX(email)   FILTER (WHERE nr = 5) AS e_mail
    FROM entscheider_nummeriert
    WHERE nr <= 5
    GROUP BY firma_uid
),

uebergaben AS (
    SELECT firma_uid,
           NULLIF(string_agg(
               concat_ws(', ', NULLIF(name, ''), NULLIF(art_der_person, ''),
                         to_char(datum, 'YYYY-MM-DD')),
               '; ' ORDER BY datum, id), '') AS text
    FROM historie.uebergabe
    WHERE firma_uid IS NOT NULL
    GROUP BY firma_uid
),

-- Die Ablage kennt keine Grenze 1-3 (Phase 3), die Ansicht holt drei
-- heraus. Mehrere Personen koennen dieselbe Nummer haben; dann stehen
-- sie mit "; " nebeneinander, statt dass eine davon still verschwindet.
kontakte_text AS (
    SELECT firma_uid, nummer, id,
           concat_ws(', ', NULLIF(produkt, ''), NULLIF(durch_wen, ''),
                     NULLIF(weg, ''), NULLIF(resultat, ''),
                     to_char(datum, 'YYYY-MM-DD'),
                     NULLIF(absender_email, '')) AS text
    FROM historie.kontakt
    WHERE firma_uid IS NOT NULL AND nummer IN (1, 2, 3)
),
kontakte AS (
    SELECT firma_uid,
        NULLIF(string_agg(text, '; ' ORDER BY id)
               FILTER (WHERE nummer = 1), '') AS k1,
        NULLIF(string_agg(text, '; ' ORDER BY id)
               FILTER (WHERE nummer = 2), '') AS k2,
        NULLIF(string_agg(text, '; ' ORDER BY id)
               FILTER (WHERE nummer = 3), '') AS k3
    FROM kontakte_text
    GROUP BY firma_uid
),

-- Widersprueche. DREI Wege hierhin, und nur der erste ist der einfache:
--
--   1. o.firma_uid = f.firma_uid          - der normale Fall
--   2. Domain der E-Mail = kennung        - fuer die Zeilen, die mit
--      Absicht firma_uid = NULL haben (Phase 3, "nur E-Mail"). Ohne
--      diesen Weg saehe Oliver eine Firma als anschreibbar, obwohl dort
--      jemand nein gesagt hat.
--   3. o.kennung = f.kennung              - seit dem 03.11.2026 (Phase 6
--      Schritt 2). Ein Widerspruch "diese Firma nicht mehr anschreiben"
--      hat oft gar kein Postfach, nur eine Domain. Wurde die Firma erst
--      SPAETER gesammelt, hat die Zeile keine uid und keine E-Mail -
--      Weg 1 und 2 finden beide nichts. Genau diese Firma stand dann
--      als anschreibbar da.
--
-- btrim beim Vergleich: eine kennung wie 'eq24pay.de ' gibt es wirklich.
-- Das ist KEIN Aufweichen der Identitaetsregel - hier wird nichts
-- zusammengelegt und keine uid vergeben, hier wird nur angezeigt. Und
-- beim Anzeigen ist die vorsichtige Richtung, einen Widerspruch eher zu
-- finden als zu uebersehen.
opt_outs AS (
    SELECT f.firma_uid,
           NULLIF(string_agg(DISTINCT
               concat_ws(', ', to_char(o.datum, 'YYYY-MM-DD'),
                         NULLIF(o.weg, '')), '; '), '') AS text
    FROM kern.firma f
    JOIN historie.opt_out o
      ON o.firma_uid = f.firma_uid
         OR (o.firma_uid IS NULL
             AND NULLIF(split_part(lower(o.email), '@', 2), '')
                 = NULLIF(btrim(lower(f.kennung)), ''))
         OR (o.firma_uid IS NULL
             AND NULLIF(btrim(lower(o.kennung)), '')
                 = NULLIF(btrim(lower(f.kennung)), ''))
    GROUP BY f.firma_uid
)

SELECT
    f.firma_uid                     AS "ID",
    q.text                          AS "Daten-Ursprung (woher/von wem, wann)",
    f.sektor                        AS "Branche",
    f.name                          AS "Firma",
    f.beschreibung                  AS "Kurzbeschreibung",
    f.keywords                      AS "Selektions-Keywords",
    f.mitarbeiter                   AS "Mitarbeiterzahl",
    f.ceo_owner                     AS "CEO/Inhaber",
    f.strasse                       AS "Straße",
    f.ort                           AS "Ort",
    f.plz                           AS "PLZ",
    f.bundesland                    AS "Bundesland",
    f.land                          AS "Land",
    f.telefon                       AS "Tel",
    f.email_allgemein               AS "E-Mail (allgemein)",
    f.website                       AS "www",

    -- Olivers eigene Feldnamen (Dafina 08.09.2026). NUR die
    -- Ueberschriften. "(fuer welches Produkt)" gehoert zu SEINEM
    -- Feldnamen; geliefert wird unveraendert ae.*_bereich, also der
    -- Bereich der Person aus ihrer Rolle. Ein Produkt wird nicht
    -- erfunden - dazu gaebe es in unseren Daten auch nichts.
    ae.a_bereich AS "A) Entscheider-Bereich (für welches Produkt)",
    ae.a_name    AS "A) Name",
    ae.a_rolle   AS "A) Entscheider-Position",
    ae.a_tel     AS "A) Tel",
    ae.a_mail    AS "A) E-Mail",
    ae.b_bereich AS "B) Entscheider-Bereich (für welches Produkt)",
    ae.b_name    AS "B) Name",
    ae.b_rolle   AS "B) Entscheider-Position",
    ae.b_tel     AS "B) Tel",
    ae.b_mail    AS "B) E-Mail",
    ae.c_bereich AS "C) Entscheider-Bereich (für welches Produkt)",
    ae.c_name    AS "C) Name",
    ae.c_rolle   AS "C) Entscheider-Position",
    ae.c_tel     AS "C) Tel",
    ae.c_mail    AS "C) E-Mail",
    ae.d_bereich AS "D) Entscheider-Bereich (für welches Produkt)",
    ae.d_name    AS "D) Name",
    ae.d_rolle   AS "D) Entscheider-Position",
    ae.d_tel     AS "D) Tel",
    ae.d_mail    AS "D) E-Mail",
    ae.e_bereich AS "E) Entscheider-Bereich (für welches Produkt)",
    ae.e_name    AS "E) Name",
    ae.e_rolle   AS "E) Entscheider-Position",
    ae.e_tel     AS "E) Tel",
    ae.e_mail    AS "E) E-Mail",

    u.text  AS "Rausgegeben an (Name, Art, Datum)",
    k.k1    AS "1. Kontakt",
    k.k2    AS "2. Kontakt",
    k.k3    AS "3. Kontakt",
    o.text  AS "Opt-Out (Datum, Weg)",

    -- Ab hier unsere eigenen Felder (03.11.2026), in der Lesefolge von
    -- companies in master.db. Die Namen sind die der SQLite-Spalten.
    -- Nicht dabei: companies.id (Zeilennummer, wandert bei jedem
    -- Neuaufbau - firma_uid steht als "ID" an ihrer Stelle), synced_at
    -- und zusammengelegt_in (die gehoeren der Datenbank, nicht den
    -- Daten).
    f.kennung,
    f.domain,
    f.offers_automation_services,
    f.automation_check_reason,
    f.automation_checked_at,
    -- Das Urteil, an dem die Kampagnenfaehigkeit haengt (Dafina,
    -- 23.09.2026): kampagnenfaehig ist nur ein klares "yes".
    f.it_profil,
    f.it_profil_grund,
    f.campaign_eligible,
    f.ineligibility_reason,
    f.completeness,
    -- Die echte Anlage-Zeit aus stamm, NICHT der Zeitpunkt des
    -- letzten Neuaufbaus. Ohne Zeitzone, weil die Quelle keine hat.
    e.angelegt_am::timestamp AS created_at,
    f.last_enriched_at

FROM kern.firma f
-- Alle LEFT: eine Firma ohne Personen und ohne Historie steht trotzdem
-- in Olivers Tabelle, nur mit leeren Feldern.
LEFT JOIN quellen    q  ON q.firma_uid  = f.firma_uid
LEFT JOIN ae            ON ae.firma_uid = f.firma_uid
LEFT JOIN uebergaben u  ON u.firma_uid  = f.firma_uid
LEFT JOIN kontakte   k  ON k.firma_uid  = f.firma_uid
LEFT JOIN opt_outs   o  ON o.firma_uid  = f.firma_uid
LEFT JOIN erstmals  e  ON e.firma_uid  = f.firma_uid

-- Zusammengelegte Firmen fallen raus. Sonst saehe Oliver die alte Zeile
-- UND die ueberlebende - genau die Dopplung, gegen die firma_uid gebaut
-- wurde. Die Zeile bleibt in kern.firma stehen, damit ihre Historie
-- lesbar bleibt; gezeigt wird sie nicht.
WHERE f.zusammengelegt_in IS NULL;


COMMENT ON VIEW public.datawarehouse IS
    'Olivers Tabelle (Spalte 1-46, seine Reihenfolge) plus unsere eigenen '
    'Felder aus master.db dahinter (Spalte 47-58). created_at kommt aus '
    'stamm (10.11.2026); updated_at gibt es nicht mehr - es war der '
    'Zeitpunkt des Neuaufbaus, nicht der der Aenderung.';

GRANT SELECT ON public.datawarehouse TO coldmail_read;

INSERT INTO public.schema_version (version, notiz) VALUES
    (18, 'Phase 7: created_at kommt aus stamm statt vom Neuaufbau, '
         'updated_at entfernt - Ansicht hat 58 Spalten')
ON CONFLICT (version) DO NOTHING;

COMMIT;
