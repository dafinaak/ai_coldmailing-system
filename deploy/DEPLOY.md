# Deployment des Team-Interface auf den Arbeitsserver

Server: prod-srv01-automations (Hetzner, 178.104.175.42), Zugang per SSH
(Schluessel im ViralLab-Ordner, Passwort im macOS-Schluesselbund:
`ssh-add --apple-use-keychain server/id_ed25519`).

## Aufbau auf dem Server

```
/opt/coldmailing/
├── app/              Code (rsync NUR der Code-Ordner, siehe Ablauf Schritt 1)
│   ├── Dockerfile
│   ├── deploy/…
│   ├── pipeline/  web/  prompts/
├── daten/            Volume -> im Container /daten (DATEN_DIR)
│   ├── daten/            die Datenbanken (ja, noch eine Ebene "daten")
│   │   ├── master.db         pipeline/master_db.py:   DB_NAME="daten/master.db"
│   │   ├── stamm.db          pipeline/stamm_db.py:    DB_NAME="daten/stamm.db"
│   │   └── historie.db       pipeline/historie_db.py: DB_NAME="daten/historie.db"
│   ├── kontakte.db       CRM (daten_dir/kontakte.db)
│   ├── sperrliste-global.yaml
│   ├── users.yaml
│   ├── kunden/
│   └── laeufe/leadquellen/
├── .env              Schluessel (APIFY/HUNTER/DROPCONTACT/OPENROUTER|ANTHROPIC/INSTANTLY, WEB_SECRET)
│                     -> wird per compose env_file in den Container injiziert
└── ERSTZUGANG.txt    Start-Passwoerter (chmod 600) - nach Uebergabe LOESCHEN
```

**Die zweite Ebene `daten/daten/` ist kein Tippfehler** (nachgesehen am
05.11.2026, weil die Beschreibung hier sie verschwieg und ich sie nicht
raten wollte). Der Weg steht in drei Modulen als `DB_NAME =
"daten/<name>.db"`, jeweils relativ zum Datenverzeichnis. Und
`docker-compose.coldmail.yml` setzt `DATEN_DIR: /daten` mit
`/opt/coldmailing/daten:/daten` - also:

    Container   /daten/daten/master.db
    Server      /opt/coldmailing/daten/daten/master.db

Lokal ist es dasselbe Muster, nur ist dort das Projektverzeichnis das
Datenverzeichnis: `<projekt>/daten/master.db`. `kontakte.db`,
`sperrliste-global.yaml` und `users.yaml` liegen eine Ebene darueber,
direkt im Datenverzeichnis.

## Ablauf (einmalig)

1. Code synchronisieren - NUR die Ordner, die der Server braucht
   (Stand 09.11.2026):

   ```
   cd "AI Coldmailing system"
   rsync -a --delete --relative \
     --exclude __pycache__ --exclude '*.pyc' \
     --exclude pipeline/server_sync.py --exclude werkzeuge/ne-server.py \
     --exclude werkzeuge/backup-vom-server.sh \
     pipeline web prompts deploy werkzeuge requirements.txt Dockerfile \
     admin@178.104.175.42:/opt/coldmailing/app/
   ```

   Die drei `--exclude` sind Werkzeuge, die auf dem MAC laufen und nicht
   dort: der Server-Sync (`server_sync.py`, `ne-server.py`) und der, der
   die Backups von dort holt (`backup-vom-server.sh`). Am 06.11.2026
   sind zwei davon durch eine falsche rsync-Zeile im initdb-Ordner des
   Postgres gelandet - daher stehen sie hier namentlich.

   Erst mit `--dry-run --itemize-changes` laufen lassen und lesen, was
   sich aendert. `--delete` wirkt nur INNERHALB der genannten Ordner;
   was sonst unter `app/` liegt, bleibt unberuehrt.

   **Warum eine Liste dessen, was hinuebergeht, und nicht mehr "alles
   ausser ..." (09.11.2026).** Die alte Zeile schickte den ganzen
   Projektordner minus einer Ausschlussliste. Lokal mit `--dry-run`
   nachgezaehlt: **1.013 Dateien statt 204**. Darunter
   `app.wholix.ai.har` (21 MB Browser-Mitschnitt, kann Anmeldedaten
   enthalten), 483 Excel/CSV-Dateien mit Firmen- und Kontaktlisten,
   `users.yaml` mit dem Passwort-Hash, `kunden/` (so landeten am
   05.11.2026 die 19 Mac-Kunden in `app/kunden/`) und die zwei
   Phase-7-Dateien, die laut Abschnitt "Die Daten von hier gehen von
   selbst hinueber" NICHT auf den Server gehoeren. Jede neue Datei im
   Projektordner waere ohne Nachdenken mitgegangen. Mit der Liste geht
   nur Code, und was neu dazukommt, muss jemand bewusst eintragen.

   **Und ein stiller Fehler der alten Zeile:** `--exclude daten` (ohne
   Schraegstrich) trifft JEDEN Ordner namens `daten` - auch
   `pipeline/daten/`. Damit fehlte `pipeline/daten/plz_koordinaten.csv`,
   die Postleitzahlen-Tabelle fuer die Umkreissuche
   (`pipeline/plz_geo.py`). Ohne sie bricht die Umkreissuche laut ab
   ("Die Postleitzahlen-Tabelle fehlt"). Die neue Zeile nimmt sie mit.

   Die Datenbanken bleiben draussen, weil `daten/` gar nicht in der
   Liste steht (der Grund vom 05.11.2026 gilt weiter: sie gehoeren nach
   `/opt/coldmailing/daten`, nicht in den Code-Ordner).

2. **Die Referenzdaten getrennt kopieren** (NICHT im Code-Ordner!).
   `daten/` enthaelt neben den Datenbanken Dateien, die der Zinxhir
   braucht, und die sucht er unter `<DATEN_DIR>/daten/`:

   ```
   ssh admin@178.104.175.42 'mkdir -p /opt/coldmailing/daten/daten'
   rsync -a \
     "AI Coldmailing system/daten/automation-klassifikation.json" \
     "AI Coldmailing system/daten/plz-bundesland.json" \
     "AI Coldmailing system/daten/osm-postal-codes-40-69.json" \
     "AI Coldmailing system/daten/"*.csv \
     admin@178.104.175.42:/opt/coldmailing/daten/daten/
   ```

   Ohne sie laeuft die Automatisierungs-Pruefung ins Leere: der Pool mit
   4.964 geurteilten Firmen waere leer, und dann gilt jede Firma als
   ungeprueft (Regel vom 21.08.2026) - kampagnenfaehig waere niemand
   mehr.

3. Alte Nummerierung ab hier (war 2.):
2. `.env` auf dem Server anlegen (nie committen), `daten/`-Struktur anlegen,
   `users.yaml` mit Team-Namen + bcrypt-Hashes (Hash erzeugen:
   `python3 -c "from passlib.hash import bcrypt; print(bcrypt.hash('...'))"`)
3. Bauen + starten:
   `cd /opt/coldmailing/app && sudo docker compose -f deploy/docker-compose.coldmail.yml up -d --build`
4. nginx: `deploy/nginx-mailingsystem.conf` nach
   `/opt/content-intelligence/nginx/conf.d/mailingsystem.conf` kopieren,
   dann `sudo docker exec ci-nginx nginx -t && sudo docker exec ci-nginx nginx -s reload`
5. Smoke-Test: `https://mailingsystem.polepositionautomation.de/health`,
   Login, Kunden-Seite; PFLICHT laut Plan: ein Mini-Lauf (limit 1-2) der
   beweist, dass die Schluessel im Pipeline-Unterprozess ankommen.

## Update-Deployment (spaeter)

Schritt 1 + `up -d --build` genuegen. Daten unter /opt/coldmailing/daten
bleiben unangetastet. Empfehlung ans Team: daten/ in die Server-Backups
aufnehmen.

Die Reihenfolge, mit einem Rueckweg (09.11.2026):

```
# 0. Das laufende Image markieren - DAS ist der Rueckweg
sudo docker tag deploy-coldmail-web:latest coldmail-web:vor-update-<JJJJMMTT>

# 1. Code: erst --dry-run --itemize-changes lesen, dann ohne (Schritt 1 oben)

# 2. Bauen + neu starten
cd /opt/coldmailing/app && sudo docker compose -f deploy/docker-compose.coldmail.yml up -d --build

# 3. Pruefen
curl -s https://mailingsystem.polepositionautomation.de/health
sudo docker exec coldmail-web python -c \
  "from pipeline.plz_geo import plz_tabelle; print(len(plz_tabelle()))"
# -> so viele wie Zeilen in pipeline/daten/plz_koordinaten.csv
#    (09.11.2026: 10815 - der Docstring in plz_geo.py sagt noch 10813)
```

`coldmail-web:para-postgres-20261106` ist KEIN Rueckweg fuer ein normales
Update: das ist die Fassung VOR Postgres, sie liest die Dateien und
saehe nichts von dem, was das Team seit dem 06.11. in Postgres angelegt
hat. Zurueck geht es auf das Tag aus Schritt 0.

**Stand des Servers am 09.11.2026 (nur gelesen, nichts geaendert):**
Schema 17; 44.825 Firmen, 178 Guthaben-Zeilen (die Verdopplung ist weg),
2 Benutzer, 2 Kunden, CRM leer. Der laufende Code (Image vom
06.11.2026, 13:18 UTC) ist bis auf zwei Dateien gleich mit dem Mac:
`pipeline/orte.py` ist aelter, und **`pipeline/daten/plz_koordinaten.csv`
fehlt** - die Umkreissuche im Kampagnen-Assistenten (Schritt 3, sobald
ein Ort eingetragen ist) bricht dort mit "Die Postleitzahlen-Tabelle
fehlt" ab. Ursache: das `--exclude daten` der alten rsync-Zeile (siehe
Schritt 1).

**Am selben Tag aktualisiert (Dafinas Wort: "beje te gjitha keto hapa"):**
die zwei Phase-7-Dateien aus `deploy/postgres/` entfernt; Rueckweg
getaggt (`coldmail-web:vor-update-20261109`, Image `84aac44764b3`);
rsync mit der neuen Zeile (genau 4 Aenderungen: plz-Tabelle neu,
DEPLOY.md, zonen-komplett.sh, verirrte `werkzeuge/orte.py` geloescht);
`up -d --build`. Danach: `/health` und `/login` von aussen 200, Log ohne
Fehler, 2 Benutzer, Postleitzahlen-Tabelle 10.815 (wie auf dem Mac),
laufender Code **147 von 147 Dateien gleich mit dem Mac**.

Bleibt so: unter `app/` liegt der ganze alte Projektordner - 849
Dateien, 56,9 MB (Kontaktlisten, `users.yaml`, `app.wholix.ai.har`).
Nichts davon gibt es NUR auf dem Server: 825 sind identisch mit dem Mac,
die uebrigen 24 sind aeltere Fassungen aus git (3), Python-Cache (20)
und eine alte Kopie von `.claude/settings.local.json`.
**Entscheidung Dafina, 09.11.2026: NICHT loeschen** ("jo mos fshi asgje
te serveri"). Die Dateien bleiben liegen; mit der neuen rsync-Zeile
kommt nichts mehr dazu.

## DataWarehouse-Postgres (Phase 3, 08.09.2026) - EIGENER Stack

Zweiter, unabhaengiger Dienst: `deploy/docker-compose.postgres.yml`. Er
ist NICHT Teil von `docker-compose.coldmail.yml` und wird getrennt
gestartet:

```
cd /opt/coldmailing/app
sudo docker compose --env-file /opt/coldmailing/.env \
     -f deploy/docker-compose.postgres.yml up -d
```

**Er haengt bewusst NICHT im `content-intelligence_ci-network`.** Das ist
eine Sicherheitsentscheidung, keine Bequemlichkeit: die Bindung an
127.0.0.1 schuetzt nur vor dem Netz AUSSERHALB des Servers. Container im
selben Docker-Netz erreichen sich untereinander direkt auf Port 5432,
an der Host-Bindung vorbei. Im ci-network haetten also ci-nginx und
jeder andere ViralLab-Dienst freien Zugriff auf die Datenbank. Solange
niemand ihn braucht, bleibt der Postgres allein in seinem eigenen Netz.

Wer ihn spaeter doch verbinden muss (Phase 6, falls der Sync IM
coldmail-web-Container laeuft): ein eigenes Netz nur fuer diese zwei
Container anlegen - nicht den Postgres ins ci-network haengen. Laeuft
der Sync stattdessen als cron auf dem Host, genuegt 127.0.0.1:5433 und
es aendert sich gar nichts.

**Das Interface braucht diesen Dienst nicht.** Geprueft am 08.09.2026 mit
gestopptem Postgres: `/health` -> 200 `{"status":"ok"}`, `/login` -> 200,
geschuetzte Seiten -> 303 auf den Login, im Log kein einziger Hinweis auf
psycopg oder Postgres. Faellt die Datenbank aus, laeuft das Mailing
weiter; nur der Spiegel fuer Oliver ist dann veraltet.

### Zugangsdaten

In `/opt/coldmailing/.env` (nie committen), Vorlage in `.env.example`:
`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_PORT`,
`COLDMAIL_SYNC_PASSWORD`, `COLDMAIL_READ_PASSWORD` und die drei URLs
`POSTGRES_URL` / `POSTGRES_SYNC_URL` / `POSTGRES_READ_URL`. Fehlt eines
der Passwoerter, startet der Container absichtlich nicht.

### Was Oliver liest

```
SELECT * FROM datawarehouse;
```

Eine Ansicht in `public` mit **59 Spalten** (Phase 4 + 5,
`deploy/postgres/03-datawarehouse.sql`): Olivers 46 auf Platz 1 bis 46 in
seiner Reihenfolge, dahinter unsere 13 eigenen Felder aus master.db. Nur
`coldmail_read` darf sie lesen; `coldmail_sync` bekommt bewusst kein
Recht darauf.

Zusammengelegte Firmen (`zusammengelegt_in` gesetzt) erscheinen NICHT -
sonst saehe er die alte Zeile und die ueberlebende nebeneinander. Die
Zeile selbst bleibt in `kern.firma` stehen, damit ihre Historie lesbar
bleibt.

**Die ersten 46 Spalten stimmen mit Olivers Feldliste ueberein** (Mail
"AW: DataWarehouse - Datenbank-Felder"): seine Liste hat genau 46
Eintraege, jeder hat hier seine Spalte, an derselben Stelle wie vorher.

**Dahinter stehen seit dem 03.11.2026 unsere 13 eigenen Felder** aus
`companies` in master.db: `kennung`, `domain`,
`offers_automation_services`, `automation_check_reason`,
`automation_checked_at`, `it_profil`, `it_profil_grund`,
`campaign_eligible`, `ineligibility_reason`, `completeness`,
`created_at`, `updated_at`, `last_enriched_at`.

Dafina am 03.11.2026: "mundesh me i shtu edhe keto dy kolona ska lidhje
pse sjan te oliveri ... ideja eshte qe te funksionoj njesoj se si ka qene
te SQLite". Die Datenbank kann damit alles, was die SQLite-Datei konnte -
das war der Sinn des Umzugs. Nachgerechnet am 03.11.2026: 200 Firmen,
alle 28 Spalten, 5.600 Felder, kein Unterschied.

Nicht in der Ansicht: `companies.id` (Zeilennummer, wandert bei jedem
Neuaufbau - `firma_uid` steht als "ID" an ihrer Stelle), `synced_at` und
`zusammengelegt_in`. Die gehoeren der Datenbank, nicht den Daten.

**Die Excel-Datei, die Oliver zugeschickt bekommt, hat die 13 NICHT.**
Ihre Spalten zu aendern waere eine Aenderung bei ihm; das ist nicht
passiert. Festgehalten in
`test_die_excel_datei_bekommt_unsere_zusatzfelder_nicht`.

Olivers Bezeichnungen wurden ueberall dort uebernommen, wo der
Unterschied ein echter ist (Entscheidung Dafina, 08./09.09.2026):

| Olivers Name | vorher bei uns |
|---|---|
| `Daten-Ursprung (woher/von wem, wann)` | Datenquelle (woher, wann) |
| `Branche` | Sektor |
| `Selektions-Keywords` | Auswahl-Stichworte |
| `www` | Webseite |
| `A-E) Entscheider-Bereich (für welches Produkt)` | A-E) Bereich |
| `A-E) Entscheider-Position` | A-E) Rolle |

Bewusst NICHT geaendert, weil es reine Schreibweisen sind: `Straße`
(er schreibt Strasse), `Kurzbeschreibung`, `Mitarbeiterzahl`,
`E-Mail (allgemein)`, und die kurzen Ueberschriften `1./2./3. Kontakt` -
Olivers lange Klammern dort beschreiben den Inhalt des Feldes, sie sind
keine Spaltennamen.

Dass im A-E-Block nur `Entscheider-Bereich` und `Entscheider-Position`
das Praefix tragen, `Name`, `Tel` und `E-Mail` aber nicht, ist eine
bewusste Entscheidung von Dafina - kein Versehen. Nicht der Symmetrie
wegen angleichen.

`(für welches Produkt)` gehoert zu Olivers Feldnamen. Geliefert wird
unveraendert der Bereich der Person aus ihrer Rolle
(`pipeline/bereich.py`); ein Produkt wird NICHT erfunden, dazu gaebe es
in unseren Daten auch nichts.

Offen ist nur noch, ob Oliver mit den beibehaltenen Namen einverstanden
ist. Kommt eine Korrektur, aendern sich `pipeline/master_db.py`,
`03-datawarehouse.sql` und `tests/postgres/test_datawarehouse.py`
zusammen - der Provenance-Test haelt sie aneinander.

### Schema-Aenderungen

Die Skripte in `deploy/postgres/` laufen NUR beim allerersten Start mit
leerem Volume. Auf einem Server mit Daten ist eine Aenderung deshalb ein
`ALTER` von Hand - und dabei gehoert eine Zeile in
`public.schema_version` (Version hochzaehlen, Notiz dazu), sonst weiss
niemand mehr, welchen Stand eine Datenbank hat.

Stand heute: **Version 19**

| Version | Was |
|---|---|
| 1 | Schema `kern` + `historie`, Rollen (01-schema.sql) |
| 2 | Ansicht `datawarehouse`, 46 Spalten (03-datawarehouse.sql) |
| 3 | `kern.firma.it_profil` + `it_profil_grund` (04-it-profil.sql) |
| 4 | Ansicht um unsere 13 Felder erweitert, 59 Spalten (03-datawarehouse.sql) |
| 5 | `crm.kontakt` - die frueheren CRM-Kontakte (05-crm.sql) |
| 6 | `historie.kennung` in allen drei Tabellen (06-historie-kennung.sql) |
| 7 | Schema `stamm` - die fruehere stamm.db (07-stamm.sql) |
| 8 | `kern.firma.zuletzt_gebaut` - der Export nimmt nur den letzten Bau (08-firmen-bau.sql) |
| 9 | Schema `betrieb` mit `sperrliste` - die fruehere sperrliste-global.yaml (09-sperrliste.sql) |
| 10 | `betrieb.dropcontact_guthaben` - frueher dropcontact-guthaben.json + -verlauf.jsonl (10-guthaben.sql) |
| 11 | `betrieb.benutzer` - die fruehere users.yaml; coldmail_read darf sie NICHT lesen (11-benutzer.sql) |
| 12 | `betrieb.entwurf` - die Entwuerfe des Assistenten, frueher entwuerfe/*.json (12-entwurf.sql) |
| 13 | `betrieb.automation_urteil` - frueher daten/automation-klassifikation.json (13-automation-urteil.sql) |
| 14 | `betrieb.plz_bundesland` - frueher daten/plz-bundesland.json (14-plz-bundesland.sql) |
| 15 | `betrieb.lauf_zustand` (Freigabe und Versand, frueher Dateien im Laufordner) + `betrieb.antwort_verbraucht` (15-lauf-zustand.sql) |
| 16 | `betrieb.kunde` - die Kunden, frueher kunden/*.yaml; Schluessel bleibt der Dateiname (16-kunde.sql) |
| 17 | `UNIQUE` auf `dropcontact_guthaben.request_id` - ohne ihn verdoppelte der Server-Sync die Tabelle (17-guthaben-schluessel.sql) |
| 18 | Ansicht: `created_at` kommt aus `stamm`, `updated_at` ist weg - 58 Spalten (18-datawarehouse-datum.sql) |
| 19 | `betrieb.benutzer.rolle` (team/berichte) und `public.datawarehouse_kampagne` - Olivers Seite (19-berichte-rolle.sql) |

**Eine Datenbank, die schon Daten haelt, auf Version 19 bringen** - in
DIESER Reihenfolge. Die Ansicht in 03 zeigt Spalten, die 04 und 06
anlegen, also laeuft sie zuletzt:

```
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/04-it-profil.sql          # Version 3
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/05-crm.sql                # Version 5
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/06-historie-kennung.sql   # Version 6
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/07-stamm.sql              # Version 7
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/08-firmen-bau.sql         # Version 8
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/09-sperrliste.sql         # Version 9
for f in 10-guthaben 11-benutzer 12-entwurf 13-automation-urteil \
         14-plz-bundesland 15-lauf-zustand 16-kunde \
         17-guthaben-schluessel; do                      # 10-17
  sudo docker exec -i coldmail-postgres psql -v ON_ERROR_STOP=1 \
       -U coldmail -d coldmail < deploy/postgres/$f.sql
done
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     < deploy/postgres/03-datawarehouse.sql      # Version 4
# 18 ganz zuletzt: sie wirft die Ansicht weg und baut sie neu, mit
# created_at aus stamm. Vor 07-stamm.sql waere das nicht moeglich.
sudo docker exec -i coldmail-postgres psql -v ON_ERROR_STOP=1 \
     -U coldmail -d coldmail \
     < deploy/postgres/18-datawarehouse-datum.sql # Version 18
# 19 nach 18: sie baut Olivers Ansicht mit SELECT * auf der grossen auf,
# und die muss vorher ihre endgueltigen Spalten haben.
sudo docker exec -i coldmail-postgres psql -v ON_ERROR_STOP=1 \
     -U coldmail -d coldmail \
     < deploy/postgres/19-berichte-rolle.sql      # Version 19, zuletzt
```

**`18` ist nicht idempotent im Sinne von `CREATE OR REPLACE`** - sie
macht `DROP VIEW IF EXISTS` und baut neu. Ein zweiter Durchlauf schadet
nicht, aber zwischen DROP und CREATE gibt es die Ansicht kurz nicht.
Darum laeuft sie in einer Transaktion: wer in dem Moment liest, wartet,
statt eine fehlende Ansicht zu sehen.

Alle Skripte sind idempotent (`ADD COLUMN IF NOT EXISTS`, `DROP
CONSTRAINT IF EXISTS` + `ADD`, `CREATE OR REPLACE VIEW`, `ON CONFLICT DO
NOTHING`) und tragen ihre Version selbst ein - ein zweiter Durchlauf
schadet nicht. Pruefen mit:

```
SELECT MAX(version) FROM public.schema_version;        -- 16
SELECT count(*) FROM information_schema.columns
  WHERE table_name = 'datawarehouse';                  -- 59
SELECT count(*) FROM information_schema.columns        -- 3
  WHERE table_schema='historie' AND column_name='kennung';
-- coldmail_sync darf die Identitaet NICHT loeschen (Version 7):
SELECT has_table_privilege('coldmail_sync','stamm.firma_uid','DELETE');  -- f
SELECT has_table_privilege('coldmail_sync','stamm.alias','DELETE');      -- t
-- Version 8: der Stempel des letzten Baus
SELECT count(DISTINCT zuletzt_gebaut) FROM kern.firma;   -- 1 nach einem Bau
-- Version 9: die Sperrliste, und wer sie aendern darf
SELECT count(*) FROM betrieb.sperrliste;                      -- 12 am 05.11.
SELECT has_table_privilege('coldmail_sync','betrieb.sperrliste','DELETE');
                                                              -- t (anders als
                                                              -- historie.opt_out)
-- Versionen 10-16: was NICHT sein darf
SELECT has_table_privilege('coldmail_read','betrieb.benutzer','SELECT');  -- f
SELECT has_table_privilege('coldmail_read','betrieb.entwurf','SELECT');   -- f
SELECT has_table_privilege('coldmail_sync','betrieb.dropcontact_guthaben',
                           'UPDATE');                                     -- f
SELECT has_table_privilege('coldmail_sync','betrieb.automation_urteil',
                           'DELETE');                                     -- f
SELECT has_table_privilege('coldmail_read','betrieb.lauf_zustand','SELECT');-- f
-- Version 15: Veto und Uebergabe sind unveraenderlich (Trigger, gilt
-- auch fuer den Eigentuemer)
SELECT tgname FROM pg_trigger
  WHERE tgrelid = 'betrieb.lauf_zustand'::regclass AND NOT tgisinternal;
                                     -- lauf_zustand_bleibt, _nicht_leeren
```

**WICHTIG unter Windows (gefunden am 05.11.2026 auf dem Lenovo):** mit
`core.autocrlf=true` checkte git `02-rollen.sh` mit CRLF aus, `/bin/sh`
brach mit `bad interpreter: /bin/sh^M` ab - und der Container meldete
trotzdem `healthy`, mit einem Schema, das nach 01 aufhoerte. Seitdem
steht in `.gitattributes`, dass `deploy/postgres/*` und `*.sh` immer LF
bekommen. Wer VOR diesem Stand ausgecheckt hat, muss die Dateien einmal
neu auschecken und das leere Volume neu anlegen. Pruefen:
`docker logs coldmail-postgres | grep "running /docker-entrypoint-initdb.d"`
muss **16** Zeilen zeigen.

**Die Sperrliste nach dem Umzug fuellen** (Version 9), auf dem Server
nach dem ersten Spiegeln:

```
sudo .venv/bin/python werkzeuge/sperrliste-ne-postgres.py --nur-schauen
sudo .venv/bin/python werkzeuge/sperrliste-ne-postgres.py
```

**Den Betriebszustand nach dem Umzug fuellen** (Versionen 10-14): ein
Werkzeug fuer alle fuenf Teile - Dropcontact-Guthaben, Benutzer,
Entwuerfe, Automatisierungs-Urteile, PLZ->Bundesland. Ohne Teilnamen
laufen alle, mit Namen nur diese. Kein Teil loescht eine Datei; ein
zweiter Lauf schreibt nichts; ein Teil, der in Postgres etwas ANDERES
findet als in der Datei, haelt an statt zu raten.

```
sudo -E .venv/bin/python werkzeuge/betrieb-ne-postgres.py --nur-schauen
sudo -E .venv/bin/python werkzeuge/betrieb-ne-postgres.py
sudo -E .venv/bin/python werkzeuge/betrieb-ne-postgres.py benutzer   # nur einer
```

Am 05.11.2026 auf dem Lenovo gelaufen: 178 Guthaben-Zeilen, 37 Entwuerfe
(14 Firmenlisten bleiben Dateien, mit Absicht), 4.964 Urteile, 1.614
Postleitzahlen; zweiter Lauf ohne Schreiben. `users.yaml` gab es dort
nicht.

**Kunden (Version 16, Teil `kunden`):** jede `kunden/<name>.yaml` wird
eine Zeile in `betrieb.kunde`, mit dem sha256 der Datei. Der Bezeichner
"kunden/<name>.yaml" in Laufordnern, Entwuerfen und Unterprozess-Argumenten
bleibt unveraendert - `pipeline.config.load_kunde` uebersetzt ihn. Auch
hier gilt: erst umziehen, dann der neue Code. Eine Kundendatei, die
Postgres nicht kennt, haelt laut an (`KundeNichtUmgezogen`); eine nach
dem Umzug VON HAND geaenderte Datei ebenso (`KundeDateiGeaendert`) -
sonst wuerde z.B. ein dort geaenderter Versandmodus still ignoriert.
Kunden werden ab jetzt nur noch in der Oberflaeche (Angebote) gepflegt.
Am 05.11.2026 auf dem Lenovo: 19 Kunden, `load_kunde` aus Datei und aus
Postgres fuer alle 19 gleich.

**Freigabe und Versand (Version 15, Teil `lauf_zustand`):** zieht aus
jedem Laufordner (`laeufe/<kunde>/<lauf>` und `ansichts-proben/<id>`)
FREIGABE.txt, freigabe-status.json, abgelehnt.json, versand-freigabe.json,
versand.json, versand_komplett.json, versand_ausgeschlossen.json und
aktiviert.json nach `betrieb.lauf_zustand` - je Lauf in EINER Transaktion,
mit einer Marke `_umgezogen`. Ein Lauf heisst dort `<kunde>/<lauf>`, nicht
mit seinem Pfad: auf Mac und Server derselbe.

**Reihenfolge ist hier Pflicht:** dieser Teil laeuft, BEVOR der neue
Code Anfragen bedient. Findet der neue Code in einem Laufordner eine
alte Zustandsdatei ohne Marke, haelt er LAUT an
(`ZustandNichtUmgezogen`) - auf jeder Seite, die Laeufe zeigt. Das ist
Absicht: ohne diesen Halt saehe ein laengst versendeter Lauf aus wie nie
versendet, und ein abgelehnter wie nie abgelehnt. Am 05.11.2026 auf
einem Wegwerf-Postgres geprobt: sechs Laeufe (wartend, freigegeben,
uebergeben, abgelehnt, abgelehnt mit kaputter Datei, nur campaign_id),
Status, Wartende, Dubletten und Freigabe-Anzeige vorher und nachher
gleich.

**Achtung Anmeldung:** der neue Code liest die Benutzer NUR noch aus
`betrieb.benutzer`. Wird er ausgerollt, bevor der Teil `benutzer`
umgezogen ist, kommt niemand mehr in die Oberflaeche.

**Warum `betrieb.sperrliste` DELETE erlaubt und `historie.opt_out`
nicht:** der Inhalt ist verschieden. Einen Kunden oder Partner von der
Liste zu nehmen ist eine normale Entscheidung, die die Oberflaeche
anbietet. Einen Widerspruch zurueckzunehmen ist es nicht - der liegt
darum in der anderen Tabelle, mit anderen Rechten.

### DER FUND vom 06.11.2026: zwei Docker-Netze, nicht eines

Vor dem ersten Neustart mit der Postgres-Fassung geprueft - und es war
knapp:

    coldmail-web       content-intelligence_ci-network
    coldmail-postgres  coldmail-dwh_default
    Postgres-Port      nur auf 127.0.0.1 DES HOSTS

In einem Container ist `127.0.0.1` der Container selbst. Die URLs in der
.env zeigten auf `127.0.0.1:5433` - von der Oberflaeche aus also ins
Leere. Und die Oberflaeche liest ihre BENUTZERLISTE jetzt aus Postgres.

**Ohne diesen Fund haette sich nach dem Neustart niemand mehr anmelden
koennen** - und die Fehlerseite haette "Datenbank antwortet nicht"
gezeigt: richtig, und keine Hilfe.

Zwei Aenderungen:

1. `deploy/docker-compose.coldmail.yml` haengt die Oberflaeche in BEIDE
   Netze (dort steht die Begruendung im Kommentar).
2. Die `POSTGRES_*_URL` auf dem Server zeigen auf den CONTAINERNAMEN:

       postgresql://coldmail_sync:...@coldmail-postgres:5432/coldmail

   Der Port bleibt nach aussen zu; erreichbar ist er nur im Docker-Netz.

### Werkzeuge auf dem Server laufen lassen

`werkzeuge/` ist mit Absicht NICHT im Image (Dockerfile kopiert nur
`pipeline/`, `web/`, `prompts/`) - es ist Wartungswerkzeug, kein
Laufzeitcode. Fuer einen einmaligen Lauf wird es gemountet:

```
sudo docker run --rm \
  --env-file /opt/coldmailing/.env \
  -e DATEN_DIR=/daten \
  --network coldmail-dwh_default \
  -v /opt/coldmailing/daten:/daten \
  -v /opt/coldmailing/app/werkzeuge:/app/werkzeuge:ro \
  deploy-coldmail-web python werkzeuge/betrieb-ne-postgres.py --nur-schauen
```

Eine `.env` wird dabei NICHT gebraucht und soll auch nicht hinein
(Dockerfile: "Kein .env im Image"). Am 06.11.2026 war das zuerst
anders: die Werkzeuge riefen `lade_dotenv(str(env_datei()))`, und das
wirft ohne Datei - also musste die .env in den Container gemountet
werden. `pipeline/orte.env_laden()` macht daraus die richtige Regel:
Datei nehmen, wenn es eine gibt; sonst zufrieden sein, wenn die
Variablen schon in der Umgebung stehen; und nur wenn beides fehlt, laut
abbrechen. Drei Tests halten das fest.

### Zurueck, wenn der Neustart schiefgeht

Das Image, das vor dem Umzug lief, ist getaggt:

```
coldmail-web:para-postgres-20261106
```

Zuruecksetzen heisst: in `deploy/docker-compose.coldmail.yml` `build:`
durch `image: coldmail-web:para-postgres-20261106` ersetzen und `up -d`.
Die Daten in Postgres bleiben dabei stehen; die alte Fassung liest sie
nur nicht - sie nimmt wieder die Dateien, und die sind unberuehrt.

### Der Umzug auf dem Server - die ganze Reihenfolge (05.11.2026)

**Zuerst die gute Nachricht, nachgemessen:** auf einem LEEREN Volume
laufen alle neun Schema-Skripte von selbst, in Dateinamen-Reihenfolge.
Am 05.11.2026 mit einem zweiten, leeren Postgres geprueft: 01 bis 09
ohne Fehler, Version 9, 59 Spalten in Olivers Ansicht, alle fuenf
Schemata, und die Rechte richtig (coldmail_sync darf die Identitaet
NICHT loeschen, die Sperrliste schon). Auf einem frischen Server gibt es
also KEINE Migration von Hand - ein `up -d` genuegt.

**DATEN_DIR ist auf dem Server Pflicht.** Die Werkzeuge suchen die Daten
sonst im Code-Ordner:

    /opt/coldmailing/app/      der Code
    /opt/coldmailing/daten/    die Daten    <- DATEN_DIR
    /opt/coldmailing/.env      die Schluessel

Ohne `DATEN_DIR` griffen sie nach `/opt/coldmailing/app/daten/master.db`
und waeren mitten im Umzug gescheitert (gefunden am 05.11.2026 beim
Vorbereiten, nicht auf dem Server). Jedes Werkzeug sagt in der ersten
Zeile, welche Orte es benutzt - das gehoert mitgelesen.

**Schritt 0 ist am 05.11.2026 GELAUFEN - hier das Ergebnis**, damit
niemand es wieder raten muss:

| auf dem Server | Stand 05.11.2026 |
|---|---|
| `coldmail-web` | laeuft, seit 3 Monaten |
| `app/pipeline/*.py` | **23** Module (lokal: 60) |
| `app/deploy/postgres/` | **fehlt** |
| `app/werkzeuge/` | **leer** |
| Postgres fuer coldmail | **gibt es nicht** (nur `ci-postgres`, anderer Stack) |
| `daten/daten/` | **gibt es nicht** -> keine master.db, stamm.db, historie.db |
| `daten/kontakte.db` | da, **0 Kontakte** |
| `daten/sperrliste-global.yaml` | **0 Bytes - LEER** |
| `daten/users.yaml` | 2 Nutzer |
| `daten/laeufe/` | 2 Laufordner (lokal: 915) |
| `backups/` | stamm.db + historie.db vom 03.11.2026 |
| `.env` | 5 Variablen, **keine POSTGRES_** |

**Zwei Funde daraus, die zaehlen:**

1. **Der Zinxhir ist auf dem Server nie gelaufen.** Es gibt dort keine
   master.db. `pg-sync.py` haette also nichts zu spiegeln - die Firmen,
   die Identitaet und die Historie kommen aus dem DUMP (siehe unten),
   nicht vom Server.

2. **Die Sperrliste auf dem Server ist leer.** Lokal stehen dort 12
   Eintraege, darunter zwei echte Widersprueche (nivako.de, grtnr.it).
   Wuerde vom Server aus versendet, waere keiner davon gesperrt. Der
   Dump bringt sie mit.

**Der Weg ueber den Dump (14 MB statt 463 MB).** Auf der Arbeitsmaschine:

```
docker exec coldmail-postgres pg_dump -U coldmail -d coldmail -Fc -Z9 \
    --exclude-table-data=public.schema_version > coldmail-postgres.dump
```

`--exclude-table-data=public.schema_version` gehoert dazu: die Tabelle
fuellen die initdb-Skripte selbst, und ohne den Ausschluss meldet der
Restore genau einen Konflikt darauf. (`-T` am pg_restore ist NICHT der
Ausschluss - das ist die Trigger-Option.)

Auf dem Server, nachdem Postgres laeuft:

```
cat coldmail-postgres.dump | sudo docker exec -i coldmail-postgres \
    pg_restore -U coldmail -d coldmail --data-only --no-owner \
    --disable-triggers
```

Am 05.11.2026 gegen ein LEERES Postgres durchgeprobt: keine Fehler, und
danach 44.825 Firmen / 3.808 Entscheider / 58.118 Belege / 44.825 uids /
12 Sperrlisten-Eintraege / Ansicht 44.825 Zeilen.

**Was aus dem Dump NICHT auf den Server gehoert: `crm.kontakt`.** Die
fuenf Zeilen dort sind lokale Testkontakte (drei aus dem August, zwei
Proben vom 03.11.). Die Server-CRM ist leer und soll es bleiben, bis
echte Antworten hereinkommen. Wer sie ausschliessen will, nimmt beim
pg_dump zusaetzlich `--exclude-table-data=crm.kontakt`.

**Schritt 0 (fuer das naechste Mal): erst nachsehen, was ueberhaupt da ist.** Der Server hat die
Oberflaeche laufen, aber der Zinxhir ist dort womoeglich nie gelaufen -
am 03.11.2026 hatte `app/` nur 23 der 60 pipeline-Module und ein leeres
`werkzeuge/`. Dann gibt es dort KEINE master.db, und `pg-sync.py` haette
nichts zu spiegeln. Also zuerst:

```
ls -la /opt/coldmailing/daten/ /opt/coldmailing/daten/daten/ 2>&1
```

* **master.db ist da** -> der Ablauf unten, Schritt 1 bis 3.
* **master.db fehlt** -> die Firmen und die Identitaet kommen NICHT vom
  Server. Dann: Postgres starten (Schritt 1), nur `crm-ne-postgres.py`
  und `sperrliste-ne-postgres.py` laufen lassen (die Dateien dafuer sind
  da), und die Firmen von HIER aus einspielen - entweder `laeufe/` per
  rsync hinueber und dort bauen, oder den Spiegel aus der lokalen
  Datenbank ziehen. Welches von beiden, entscheidet Dafina; es ist ein
  Unterschied von 463 MB Uebertragung gegen einen Dump.

```
cd /opt/coldmailing/app
export DATEN_DIR=/opt/coldmailing/daten

# 1. Postgres starten (Schema kommt von selbst, Version 16)
sudo docker compose --env-file /opt/coldmailing/.env \
     -f deploy/docker-compose.postgres.yml up -d
sudo docker exec coldmail-postgres psql -U coldmail -d coldmail \
     -c "SELECT MAX(version) FROM public.schema_version"      # 16

# 2. Die Daten - in DIESER Reihenfolge, jede mit Gegenrechnung
sudo -E .venv/bin/python werkzeuge/pg-sync.py --nur-schauen
sudo -E .venv/bin/python werkzeuge/pg-sync.py                 # Firmen
sudo -E .venv/bin/python werkzeuge/identiteti-ne-postgres.py   # Identitaet
sudo -E .venv/bin/python werkzeuge/crm-ne-postgres.py          # CRM
sudo -E .venv/bin/python werkzeuge/sperrliste-ne-postgres.py   # Sperrliste
sudo -E .venv/bin/python werkzeuge/betrieb-ne-postgres.py      # Benutzer,
                             # Guthaben, Entwuerfe, Urteile, PLZ, Laufzustand, Kunden (10-16)

# 3. Ab jetzt baut der Zinxhir selbst dorthin
sudo -E .venv/bin/python -m pipeline master-db                 # postgres:kern
```

`sudo -E` ist kein Detail: ohne `-E` ist `DATEN_DIR` weg und die
Werkzeuge suchen wieder im Code-Ordner.

**Am 05.11.2026 komplett geprobt**, mit genau dieser Ordner-Trennung und
einem leeren Postgres: alle vier Werkzeuge liefen durch, jede
Gegenrechnung ohne Abweichung, und am Ende stand 44.825 / 3.808 /
58.118 / 44.825 uids / 3 CRM / 12 Sperrliste, Ansicht 44.825 Zeilen.

**Erst DANACH der neue Interface-Code.** Die Reihenfolge ist keine Wahl:
er BRAUCHT Postgres fuer CRM, Sperrliste, Firmen, Anmeldung, Entwuerfe,
Urteile und PLZ-Nachschlag. Umgekehrt stuende
die Oberflaeche ohne Datenbank da.

### Der erste Bau auf dem Server (Phase 6, Schritt 4b)

Seit dem 05.11.2026 schreibt `master_db.bauen()` direkt nach Postgres.
Auf dem Server liegt aber noch eine alte `master.db` und ein leeres
Postgres. Reihenfolge dort:

```
# 1. einmal spiegeln, damit die Datenbank ihren Anfangsstand hat
sudo .venv/bin/python werkzeuge/pg-sync.py --nur-schauen
sudo .venv/bin/python werkzeuge/pg-sync.py

# 2. ab jetzt baut der Zinxhir selbst dorthin
sudo .venv/bin/python -m pipeline master-db
```

**Wichtig zum Verstehen:** Firmen werden in Postgres NIE geloescht - die
Historie zeigt mit ON DELETE RESTRICT auf sie. Eine Firma, die aus den
gesammelten Daten herausfaellt, bleibt also stehen. Damit der Export
trotzdem dasselbe zeigt wie fruehe das `DROP + CREATE` in SQLite, traegt
jede Firma `zuletzt_gebaut`, und der Export nimmt nur den letzten Bau.
Nicht in der Liste, aber in der Tabelle.

Hat noch KEIN Bau gestempelt (alle NULL - genau der Zustand direkt nach
dem Spiegeln), kommen alle Firmen. Eine leere Liste waere dort das
falsche Ergebnis: sie saehe aus wie "keine Firmen" statt wie "noch kein
Bau".

Auf einem **leeren** Volume laufen alle Skripte von selbst in
Dateinamen-Reihenfolge: 01 legt die Spalten mit an, darum kommt die
Ansicht in 03 damit zurecht, und 04/06 finden sie schon vor ("already
exists, skipping"). Am 03.11.2026 so geprueft: `down -v`, neu hoch, kein
Fehler, 59 Spalten.

**Warum Version 6 nicht nur Kosmetik ist.** `historie.db` ist ueber die
Domain (`kennung`) geschluesselt, Postgres kannte nur `firma_uid`. Ein
Widerspruch "diese Firma nicht mehr anschreiben" hat oft gar kein
persoenliches Postfach - der hatte damit firma_uid NULL und email '' und
lief in die CHECK-Bedingung: der Sync waere beim ersten solchen
Widerspruch gescheitert. Und wo er durchkam, war die Domain weg, aus der
`pipeline/config.py` die Sperrliste baut. Gefunden am 03.11.2026, solange
die Tabellen noch leer waren.

### Den Spiegel ziehen (Phase 5)

```
.venv/bin/python werkzeuge/pg-sync.py                 # schreibt
.venv/bin/python werkzeuge/pg-sync.py --nur-schauen   # rechnet nur nach
```

Das Werkzeug schreibt erst in einer Transaktion und rechnet dann gegen
master.db nach; **festgeschrieben wird nur, was die Gegenrechnung
bestaetigt.** Fehlt etwas, rollt es zurueck und nennt es. 44.825 Firmen
brauchen rund sechs Sekunden.

Firmen werden dabei **nie geloescht** - `historie.*` zeigt mit ON DELETE
RESTRICT auf sie, und die Historie ist das eine, was sich nicht wieder
herstellen laesst. Eine Firma, die aus master.db faellt, bleibt im
Spiegel stehen.

`down -v` loescht das Volume und spielt das Schema neu ein. Auf dem
Server heisst das: alle gespiegelten Daten weg. `down` ohne `-v` ist
harmlos.

### Olivers Seite (Phase 8, 10.11.2026)

Dafina: *"faqe ne browser me fjalekalim"* und *"vetem ato per fushate"*.

**Was Oliver bekommt:** eine Adresse und ein Passwort.

    https://mailingsystem.polepositionautomation.de/berichte

Mehr nicht. Kein Datenbank-Werkzeug, kein SQL, kein zweites Passwort.

**Am gemeinsamen nginx wird NICHTS geaendert.** Die Seite liegt unter
derselben Domain, und `location /` schiebt ohnehin alles zu
`coldmail-web`. Die ci-nginx-Konfiguration, an der auch n8n,
Activepieces und Content-Intelligence haengen, bleibt unberuehrt - das
war die Sorge, und sie trifft nicht zu.

#### Drei Mauern, nicht eine

1. **Die Rolle am Konto.** `betrieb.benutzer.rolle` ist neu: `team`
   (alles wie bisher, Default) oder `berichte`. Durchgesetzt in der
   Middleware `web/auth.AnmeldePflicht` - also fuer JEDE Route, auch
   fuer jede, die es noch nicht gibt. Die Liste in `web/auth` nennt das
   ERLAUBTE (`/berichte*`, `/logout`); alles andere ist zu, ohne dass
   jemand daran denken muss.
2. **Die Ansicht.** Gelesen wird `public.datawarehouse_kampagne` - nur
   kampagnenfaehige Firmen, 1.336 von 44.825. Gefiltert wird in der
   Datenbank, nicht auf der Seite.
3. **Kein freies SQL.** Feste Spalten, feste Filter; was hereinkommt,
   geht als WERT in die Abfrage, nie als Spaltenname.

**Warum die Rolle und nicht nur ein zweites Passwort am nginx:** vorher
hatte `betrieb.benutzer` drei Spalten - id, name, passwort_hash. Wer sich
anmeldete, kam ueberall hin, auch an die Kampagnen und den Versand. Ein
Konto fuer Oliver haette ihm das mitgegeben, und das steht gegen die
Regel, die ueber allem steht: keine Kampagne startet ohne Dafinas Wort.
Ein Passwort am nginx waere schneller gewesen und haette das Loch offen
gelassen.

#### Olivers Konto anlegen

```
python werkzeuge/passwort-setzen.py oliver --neu --rolle=berichte
```

`--neu` ist Pflicht zum Anlegen: ohne das Wort ist ein unbekannter Name
ein Fehler, damit ein Tippfehler im Namen eines VORHANDENEN Kontos nicht
still ein zweites anlegt. Die Rolle eines bestehenden Kontos aendert
`--rolle=team` bzw. `--rolle=berichte` (das Passwort wird dabei trotzdem
gesetzt - das Werkzeug kann nur beides).

#### Die Falle, auf die ein Test aufpasst

`public.datawarehouse_kampagne` ist mit `SELECT * FROM
public.datawarehouse` gebaut, und **`SELECT *` friert die Spaltenliste
beim Anlegen ein.** Wer spaeter in der grossen Ansicht eine Spalte
aendert - so wie `18-datawarehouse-datum.sql` es getan hat - und diese
hier nicht mit-erneuert, zeigt Oliver still die alten Spalten.

    tests/postgres/test_berichte_ansicht.py
        ::test_beide_ansichten_haben_dieselben_spalten

Faellt der, ist `19-berichte-rolle.sql` noch einmal einzuspielen - auf
BEIDEN Maschinen.

Eine zweite Falle war schon fast zugeschlagen:
`benutzer_speicher.speichern` loescht die ganze Liste und schreibt sie
neu, und `passwort-setzen.py` ruft genau das auf. Ohne `rolle` in dieser
Liste waere Oliver nach dem ersten Passwortwechsel still wieder
Team-Mitglied gewesen - mit Zugang zu den Kampagnen. Dagegen steht
`test_ein_passwortwechsel_nimmt_die_rolle_nicht_weg`.

#### Auf den Server bringen

```
# 1. Schema
sudo docker exec -i coldmail-postgres psql -U coldmail -d coldmail \
     -v ON_ERROR_STOP=1 < deploy/postgres/19-berichte-rolle.sql

# 2. Code (die rsync-Zeile aus Schritt 1 oben), dann neu bauen
cd /opt/coldmailing/app && sudo docker compose \
  --env-file /opt/coldmailing/.env -f deploy/docker-compose.coldmail.yml \
  up -d --build coldmail-web

# 3. Olivers Konto - IM Container, damit es die Server-Datenbank trifft
sudo docker exec -it coldmail-web \
  python werkzeuge/passwort-setzen.py oliver --neu --rolle=berichte
```

POSTGRES_READ_URL muss dem Container bekannt sein - die Seite liest mit
`coldmail_read`. Die Variable steht schon in `/opt/coldmailing/.env`;
also kein neues Passwort, das auf zwei Maschinen gepflegt werden muss.

**Am 10.11.2026 lokal gegen die echten Daten gefahren:** Anmeldung 303,
`/berichte` 200 (1.336 Firmen, 10 Spalten, 27 Seiten), Filter Hessen 108
Firmen, Download 58 Spalten und 1.336 Zeilen, keine einzige nicht
kampagnenfaehige darunter, `/kampagnen` 303 auf `/berichte`. Kein
Fehler im Log.

### Backup (10.11.2026)

**Der Satz von vorher stimmt nicht mehr.** Bis Phase 6 war der Postgres
ein Spiegel, und sein Backup war Komfort: die Quellen lagen in
`stamm.db` und `historie.db`. Seit dem 05.11.2026 schreibt der Zinxhir
direkt in die Datenbank, und seit dem 06.11. arbeitet das Team darin -
**Benutzer, Kunden, Entwuerfe, Freigaben, Versand-Stand, CRM gibt es nur
noch dort.** Der gespiegelte Teil (Firmen, Identitaet, Urteile) liesse
sich vom Mac neu schieben; dieser nicht.

**Entscheidung Dafina, 10.11.2026:** Kopie auf dem Server UND eine
zweite, die der Mac sich holt. Eine Kopie auf derselben Platte schuetzt
gegen eine falsche Loeschung, nicht gegen den Verlust des Servers.

```
# auf dem Server, jede Nacht per cron
/opt/coldmailing/app/werkzeuge/backup-datenbank.sh

# hier, taeglich - holt, was drueben neu ist
./werkzeuge/backup-vom-server.sh
```

Beide tun dasselbe in drei Schritten, und der mittlere ist der Grund,
warum sie ueberhaupt Skripte sind und keine cron-Zeile mit `pg_dump`:

1. **Schreiben unter einem anderen Namen** (`*.unfertig`). Bricht der
   Dump ab (Platte voll, Container weg), liegt da eine halbe Datei.
   Haette sie gleich den richtigen Namen, wuerde sie als Backup gezaehlt
   - und die Rotation koennte eine echte Kopie dafuer wegwerfen.
2. **Lesen, bevor sie zaehlt.** `pg_restore --list` liest das
   Inhaltsverzeichnis; weniger als 10 Tabellen heisst weg damit und
   Rueckgabe 1. Eine Datei, die sich nicht oeffnen laesst, ist kein
   Backup - und das soll man am Tag des Backups erfahren, nicht am Tag
   des Ungluecks.
3. **14 Tage behalten**, nur Dateien mit dem fertigen Namen.

Rueckgabe 0 gibt es nur, wenn Schritt 1 und 2 durchgelaufen sind. Ein
cron, der still fehlschlaegt, ist schlimmer als keiner: man glaubt, man
haette ein Backup.

**Am 10.11.2026 gegen die echte Datenbank geprobt** (lokal, mit
`BACKUP_DOCKER=docker`): 15 MB, 19 Tabellen, Rueckgabe 0. Mit einem
Container, den es nicht gibt: Rueckgabe 1, keine Datei liegen
geblieben. Eine auf 2 KB abgeschnittene Kopie: 0 Tabellen, der Test
greift. Und **wirklich zurueckgespielt**, in eine Wegwerf-Datenbank:
44.825 Firmen, 20 Kunden, Ansicht 58 Spalten, Schema 18. Ein Backup,
das nie zurueckgespielt wurde, ist eine Behauptung.

**Am 10.11.2026 auch auf dem Server gelaufen** (von Hand, einmal):
16 MB, 19 Tabellen, Rueckgabe 0. Der Mac hat sie sich geholt
(`backup-vom-server.sh`, Rueckgabe 0, gelesen: 19 Tabellen) und **diese
Kopie - die vom Server - wurde hier zurueckgespielt**: 44.825 Firmen, 2
Benutzer, 2 Kunden, 178 Guthaben-Zeilen, Ansicht 59 Spalten, Schema 17.
Damit ist beides belegt: der Weg funktioniert, und die Zahlen auf dem
Server stimmen (die Verdopplung vom 06.11. ist weg und geblieben).

#### Die cron-Zeile auf dem Server

```
sudo crontab -e
30 3 * * * /opt/coldmailing/app/werkzeuge/backup-datenbank.sh >/dev/null 2>&1
```

`sudo crontab`, nicht der des Benutzers: das Skript ruft `docker exec`.
Der Fehlerfall steht in `/opt/coldmailing/backups/backup.log`, darum
darf die Ausgabe hier ins Nichts.

#### Auf dem Mac

`deploy/mac/de.polepositionautomation.coldmail-backup.plist` holt es
taeglich 09:30. **Nicht installiert** - die Datei liegt ausserhalb des
Projektordners (`~/Library/LaunchAgents`), das entscheidet Dafina. Die
zwei Befehle stehen im Kopf der Datei.

09:30 und nicht nachts, weil ein schlafender Mac nichts holt. launchd
holt einen verpassten Termin nach, sobald der Rechner wach ist.

Die Kopien landen in `~/coldmail-backups`, bewusst nicht im
Projektordner: 14 Dumps sind ueber 200 MB und haben in git nichts zu
suchen.

#### Was NICHT im Backup ist

`/opt/coldmailing/.env` - dort stehen alle Schluessel, und ohne sie
startet nichts. Sie laeuft absichtlich nicht mit dem naechtlichen cron
zum Mac: Geheimnisse sollen nicht von selbst eine Maschine wechseln.
Eine Kopie von Hand, an einen Ort, den Dafina bestimmt, ist der richtige
Weg - und sie ist noch nicht gemacht.

Die alten SQLite-Dateien unter `/opt/coldmailing/daten` bleiben liegen
(Entscheidung Dafina: nichts loeschen), sind aber keine Quelle mehr.
`stamm.db` auf dem **Mac** dagegen schon - siehe AGENTS.md, dort ist das
Backup keine Wahl. Stand 10.11.2026: drei Kopien von Hand in `daten/`,
die neueste vom 15.10. mit 27.550 uid gegen heute 44.825. Weil `alias`
leer ist, laesst sich jeder uid aus dem kennung neu berechnen - der
Verlust waere heute noch heilbar. Ab der ersten Zusammenlegung nicht
mehr.

### Die Daten von hier gehen von selbst hinueber (Phase 7, 06.11.2026)

Dafina: *"duhet ta besh qe cdo e dhene qe ruhen lokalisht ne postgres te
ruhet automatikisht edhe te serveri vet pa pas nevoj me shtu na me tunel
gjithmone"* - und die Regel, die alles andere bestimmt: *"te dhenat ne
server nuk duhet prekur, vetem kto lokalisht shtohen atje"*.

```
.venv/bin/python werkzeuge/ne-server.py --nur-shiko   # zaehlt nur
.venv/bin/python werkzeuge/ne-server.py               # schickt
```

**One exception, once (Dafina, 17.12.2026):** `--fix-judgements` also
gives the firms the server already has the corrected IT judgement, "gati"
and the automation judgement (eight columns only), fills only the empty
fields of people the server has, and adds the people those firms are
missing. A source is added only when the server lacks that run of that
provider for the firm - a source it has is never added a second time.
Nothing is deleted. With `--nur-shiko` it only reads the server and
counts; without it, it first copies the whole server database to
`laeufe/backups-server/` and checks it. The server must be on schema
version 19 first (step 1 of "Auf den Server bringen" above) - the tool
stops while the versions differ. Plan, rules and proof:
`docs/plan-server-judgement-fix-2026-12-17.md`.

```
.venv/bin/python werkzeuge/ne-server.py --fix-judgements --nur-shiko
.venv/bin/python werkzeuge/ne-server.py --fix-judgements
```

Drei Gruppen, und die mittlere kam am 10.11.2026 dazu:

| Gruppe | Tabellen |
|---|---|
| **NUR_NEUE** (12) | Firmen, Entscheider, Quellen, Identitaet, Urteile, PLZ, Sperrliste, Historie, `antwort_verbraucht` |
| **BLEIBT_HIER** | `betrieb.dropcontact_guthaben` |
| **NICHT_ANFASSEN** | Benutzer, Kunden, Entwuerfe, Lauf-Zustand, CRM |

`BLEIBT_HIER` ist Dafinas Entscheidung vom 10.11.2026: *"credits ske
nevoj me i rujt ne server"*. Das Guthaben-Buch ist Buchhaltung dieser
Maschine - hier wird Dropcontact gefragt, hier wird gezahlt, hier fragt
der Register, ob jemand schon bezahlt ist. Drueben liest das niemand.

Eigene Gruppe und nicht `NICHT_ANFASSEN`: beide heissen "geht nicht
hinueber", aber aus entgegengesetzten Gruenden. Dort wuerde Kopieren
fremde Arbeit zerstoeren, hier waere es nur ueberfluessig. Wer die zwei
verwechselt, zieht den falschen Schluss, wenn er eine Tabelle einmal
doch braucht - darum nennt der Fehler beim Uebergeben auch den
richtigen Grund, und ein Test prueft genau das.

**Die 179 Zeilen, die schon drueben liegen, bleiben liegen** (Stand
10.11.2026, ab jetzt eingefroren). Auf dem Server wird nichts geloescht;
das Guthaben wird HIER gelesen.

**Das Werkzeug laeuft auf dem Mac, NICHT auf dem Server.** Es baut seine
eigene ssh-Verbindung auf, schiebt die Zeilen hindurch und schliesst sie
wieder - niemand muss vorher einen Tunnel aufmachen, und nichts bleibt
offen. Es steht auch als Schritt 6/6 in `werkzeuge/zonen-komplett.sh`;
`PA_SERVER=1` laesst ihn aus.

Also gehoeren `werkzeuge/ne-server.py` und `pipeline/server_sync.py`
**nicht** in das rsync auf den Server. Am 06.11.2026 sind sie durch eine
falsche rsync-Zeile in `deploy/postgres/` gelandet - dem initdb-Ordner
des Postgres-Containers. Dort sind sie harmlos (initdb fuehrt nur `.sh`,
`.sql`, `.sql.gz` aus), aber sie haben nichts in einem Ordner zu suchen,
in dem sonst nur Schema-Skripte liegen:

```
ssh admin@178.104.175.42 'rm -f /opt/coldmailing/app/deploy/postgres/ne-server.py \
                                /opt/coldmailing/app/deploy/postgres/server_sync.py'
```

#### Was der erste echte Lauf gekostet hat

`betrieb.dropcontact_guthaben` wurde auf dem Server **verdoppelt**: 178
Zeilen hier, 356 drueben. Ihr Primaerschluessel ist `id` - eine
Zeilennummer, die der Sync mit Absicht weglaesst. Damit konnte
`ON CONFLICT DO NOTHING` nie greifen, und jede Zeile galt als neu.

Aufgefallen ist es nur, weil 356 genau 2 x 178 ist. Beim naechsten Lauf
waeren es 534 gewesen, dann 712 - und eine Zahl, die nur steigt, sieht
nicht nach Fehler aus. Die Gegenrechnung im Werkzeug hat "mehr auf dem
Server" damals noch in Ordnung gefunden; sie meldet jetzt genaue
Vielfache als Verdopplung.

Behoben mit `deploy/postgres/17-guthaben-schluessel.sql` (Dubletten weg,
`UNIQUE (request_id)`) und `("request_id",)` in der Regel.

**Am 10.11.2026 bestaetigt - und besser als geplant.** Erwartet war
178 = 178. Herausgekommen ist **179 = 179**, und das ist der staerkere
Beweis: drueben lagen 178 (belegt, weil die Server-Kopie am Morgen hier
zurueckgespielt wurde), hier 179 - eine Zeile vom 09.11., 15:29. Nach
dem Lauf stehen drueben **genau 179**. Die 178 bekannten wurden also
erkannt und uebersprungen, dazugekommen ist nur die eine wirklich neue.
Ohne greifenden Schluessel waeren es 178 + 179 = 357 gewesen. Gleiche
Zahlen koennen das nicht zeigen; diese schon.

#### Vor jedem Lauf: hat jede Tabelle einen Schluessel, der greift?

Ein Test prueft das lokal
(`tests/postgres/test_server_sync.py::test_jede_tabelle_hat_einen_schluessel_der_wirklich_greift`).
Der Server wurde aber **per Hand** migriert, nicht per initdb - dort
kann ein Index fehlen, den es hier gibt. Also beide Seiten vergleichen:

```sql
SELECT n.nspname||'.'||t.relname, i.relname,
       array_to_string(array_agg(DISTINCT a.attname), ',')
  FROM pg_index x
  JOIN pg_class i ON i.oid = x.indexrelid
  JOIN pg_class t ON t.oid = x.indrelid
  JOIN pg_namespace n ON n.oid = t.relnamespace
  JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ANY(x.indkey)
 WHERE x.indisunique AND n.nspname IN ('kern','stamm','betrieb','historie')
 GROUP BY 1,2 ORDER BY 1,2;
```

Entscheidend ist nicht, dass ein UNIQUE existiert, sondern dass seine
Spalten **uebertragen werden**: ein UNIQUE auf `id` ist wertlos, weil
`id` wegfaellt. Am 06.11.2026 nachgezaehlt: 18 Indizes, beide Seiten
Zeile fuer Zeile gleich. 11 Tabellen haben einen Schluessel, der greift;
`kern.entscheider` und `kern.firma_quelle` haben nur `id` - darum gehen
sie ausschliesslich mit einer in diesem Lauf NEU angelegten Firma mit.
