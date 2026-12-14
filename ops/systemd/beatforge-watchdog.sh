#!/bin/sh
set -eu

project_dir="/home/nathan.dubaille/projet-beatforge"
cd "$project_dir"

container_id="$(docker compose ps -q app)"
if [ -z "$container_id" ]; then
    logger -t beatforge-watchdog "Conteneur app absent; lancement du service."
    docker compose up -d app
    exit 0
fi

status="$(docker inspect --format '{{.State.Status}}' "$container_id")"
if [ "$status" != "running" ]; then
    logger -t beatforge-watchdog "Conteneur app en etat $status; relance du service."
    docker compose up -d app
    exit 0
fi

health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$container_id")"
case "$health" in
    healthy|starting)
        exit 0
        ;;
    unhealthy)
        logger -t beatforge-watchdog "Conteneur app unhealthy; redemarrage."
        docker compose restart app
        ;;
    *)
        logger -p daemon.warning -t beatforge-watchdog \
            "Etat de sante inattendu: $health"
        exit 1
        ;;
esac
