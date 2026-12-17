#!/bin/sh
# Start, stop and look at the Lead Engine stack (database, Redis, Reacher,
# API, worker). It can be called from any folder.
#
#     werkzeuge/lead-engine-stack.sh up          build, start, wait until healthy
#     werkzeuge/lead-engine-stack.sh up db       only some services
#     werkzeuge/lead-engine-stack.sh ps          state of the services (default)
#     werkzeuge/lead-engine-stack.sh logs worker
#     werkzeuge/lead-engine-stack.sh down        stop; the data stays
#
# Every other word goes to "docker compose" unchanged.
#
# The script exists for two reasons. Compose needs the stack file and the
# project's .env on every call, and nobody should have to remember that.
# And "down -v" deletes the database volume: this script refuses it. The
# Lead Engine database keeps its history; whoever really wants to delete it
# has to call Docker by hand and mean it.
set -eu

cd "$(dirname "$0")/.."

docker=${LEAD_ENGINE_DOCKER:-docker}
command=${1:-ps}

# Docker adds build notes (provenance) to every image, and they carry the
# moment of the build: without this line each build gets a new id although
# nothing changed, and every "up" restarts the database (15.12.2026).
export BUILDX_NO_DEFAULT_ATTESTATIONS=1
[ $# -gt 0 ] && shift

case "$command" in
    down|rm)
        for word in "$@"; do
            case "$word" in
                -v|--volumes)
                    echo "Refused: \"$command $word\" would delete the Lead" \
                         "Engine database (volume lead-engine-pgdata)." >&2
                    echo "Stop the stack with \"down\"; the data stays." >&2
                    exit 2
                    ;;
            esac
        done
        ;;
    up)
        set -- -d --build --wait "$@"
        ;;
esac

exec "$docker" compose -f deploy/docker-compose.lead-engine.yml \
    --env-file .env "$command" "$@"
