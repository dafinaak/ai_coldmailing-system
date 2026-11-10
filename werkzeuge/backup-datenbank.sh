#!/bin/sh
# Jede Nacht eine Kopie der Datenbank. Laeuft AUF dem Server, per cron.
#
# Warum ueberhaupt: in der Datenbank steht die Arbeit des Teams -
# Benutzer, Kunden, Entwuerfe, Freigaben, Versand-Stand, CRM. Die gibt
# es NUR dort. Der gespiegelte Teil (Firmen, Identitaet, Urteile) liesse
# sich vom Mac neu schieben; der Rest nicht.
#
# Entscheidung Dafina, 10.11.2026: Kopie auf dem Server (14 Tage) UND
# eine zweite, die der Mac sich holt. Die erste schuetzt gegen eine
# falsche Loeschung, die zweite gegen den Verlust des Servers - eine
# Kopie auf derselben Platte tut das nicht.
#
#     ./werkzeuge/backup-datenbank.sh            # auf dem Server
#     BACKUP_ZIEL=/tmp/probe BACKUP_DOCKER=docker \
#         ./werkzeuge/backup-datenbank.sh        # hier, zur Probe
#
# Rueckgabe 0 nur, wenn die Kopie geschrieben UND gelesen werden konnte.
# Ein cron, der still fehlschlaegt, ist schlimmer als keiner: man glaubt,
# man haette ein Backup.

set -eu

BEHAELTER=${BACKUP_CONTAINER:-coldmail-postgres}
DATENBANK=${BACKUP_DB:-coldmail}
BENUTZER=${BACKUP_USER:-coldmail}
ZIEL=${BACKUP_ZIEL:-/opt/coldmailing/backups}
TAGE=${BACKUP_TAGE:-14}
DOCKER=${BACKUP_DOCKER:-sudo docker}

STEMPEL=$(date +%Y%m%d-%H%M)
FERTIG="$ZIEL/coldmail-$STEMPEL.dump"
HALB="$FERTIG.unfertig"
LOG="$ZIEL/backup.log"

sagen() { echo "$(date '+%Y-%m-%d %H:%M:%S')  $*" | tee -a "$LOG"; }

mkdir -p "$ZIEL"

# 1. Schreiben - erst unter einem anderen Namen.
#
#    Bricht der Dump in der Mitte ab (Platte voll, Container weg), liegt
#    da eine halbe Datei. Haette sie schon den richtigen Namen, wuerde
#    sie als Backup gezaehlt - und die Rotation unten koennte eine echte
#    Kopie dafuer wegwerfen. Umbenannt wird nur, was durchgelaufen ist.
if ! $DOCKER exec -i "$BEHAELTER" pg_dump -U "$BENUTZER" -d "$DATENBANK" \
        -Fc -Z6 > "$HALB" 2>>"$LOG"; then
    rm -f "$HALB"
    sagen "FEHLER: pg_dump ist nicht durchgelaufen - keine Kopie geschrieben"
    exit 1
fi

# 2. Lesen - eine Datei, die sich nicht oeffnen laesst, ist kein Backup.
#
#    pg_restore --list liest das Inhaltsverzeichnis des Dumps. Das ist
#    kein Wiederherstellungstest, aber es faengt genau den Fall, der
#    sonst erst am schlechtesten Tag auffaellt: die Datei ist da und
#    unbrauchbar.
TABELLEN=$($DOCKER exec -i "$BEHAELTER" pg_restore --list < "$HALB" \
           2>>"$LOG" | grep -c 'TABLE DATA' || true)
if [ "${TABELLEN:-0}" -lt 10 ]; then
    rm -f "$HALB"
    sagen "FEHLER: die Kopie laesst sich nicht lesen (nur ${TABELLEN:-0} Tabellen) - weggeworfen"
    exit 1
fi

mv "$HALB" "$FERTIG"
GROESSE=$(du -h "$FERTIG" | cut -f1)
sagen "ok  $(basename "$FERTIG")  $GROESSE  $TABELLEN Tabellen"

# 3. Aufraeumen. Nur Dateien mit dem fertigen Namen, nie *.unfertig -
#    die liegen hoechstens von einem Abbruch da und sagen, dass etwas
#    war.
find "$ZIEL" -maxdepth 1 -name 'coldmail-*.dump' -type f \
     -mtime "+$TAGE" -print -delete | while read -r weg; do
    sagen "alt, weg: $(basename "$weg")"
done

ANZAHL=$(find "$ZIEL" -maxdepth 1 -name 'coldmail-*.dump' -type f | wc -l | tr -d ' ')
sagen "im Ordner: $ANZAHL Kopien (behalten werden $TAGE Tage)"
