#!/usr/bin/env bash
# Valida a configuração do Data Center sem tocar na VM (job deploy-config do CI; também roda local com Docker).
#   deploy/datacenter/check-config.sh
set -Eeuo pipefail

DC=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$DC/../.." && pwd)
cd "$DC"

# Mesmas versões usadas nos composes e no CI
CADDY_IMAGE=caddy:2.11.7-alpine
ALLOY_IMAGE=grafana/alloy:v1.21.2
LOKI_IMAGE=grafana/loki:3.7.9
SHELLCHECK_IMAGE=koalaman/shellcheck:v0.11.0
ACTIONLINT_IMAGE=rhysd/actionlint:1.7.12

step() { printf '\n== %s\n' "$*"; }

step "docker compose config"
for env in prod hml; do
	SIGRA_ENV=$env SIGRA_ENV_FILE="$DC/app/$env.env.example" \
		API_IMAGE="ghcr.io/exemplo/sigra-api@sha256:$(printf '0%.0s' {1..64})" \
		FRONT_IMAGE="ghcr.io/exemplo/sigra-front-$env@sha256:$(printf '0%.0s' {1..64})" \
		docker compose -p "sigra-$env" -f app/compose.yml --env-file "app/$env.env.example" config --quiet
	echo "app ($env) ok"
done
docker compose -f caddy/compose.yml --env-file caddy/edge.env.example config --quiet && echo "caddy ok"
GRAFANA_ENV_FILE="$DC/observability/grafana.env.example" \
	docker compose -f observability/compose.yml config --quiet && echo "observability ok"
docker compose -f mailpit/compose.yml config --quiet && echo "mailpit ok"

# Nenhum serviço da aplicação pode publicar portas (o Docker passa por cima do ufw)
if SIGRA_ENV=prod SIGRA_ENV_FILE="$DC/app/prod.env.example" API_IMAGE=x FRONT_IMAGE=y \
	docker compose -f app/compose.yml --env-file app/prod.env.example config --format json | grep -q '"published"'; then
	echo "app/compose.yml publica portas: proibido" >&2
	exit 1
fi

step "caddy validate"
docker run --rm -e ACME_EMAIL=equipe@exemplo.com -e SIGRA_DOMAIN=sigra.uepa.br \
	-v "$DC/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" "$CADDY_IMAGE" \
	caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

step "alloy fmt"
docker run --rm -v "$DC/observability/config.alloy:/etc/alloy/config.alloy:ro" "$ALLOY_IMAGE" \
	fmt /etc/alloy/config.alloy >/dev/null && echo "config.alloy ok"

step "loki -verify-config"
docker run --rm -v "$DC/observability/loki.yaml:/etc/loki/loki.yaml:ro" "$LOKI_IMAGE" \
	-config.file=/etc/loki/loki.yaml -verify-config

step "shellcheck"
docker run --rm -v "$DC:/mnt:ro" -w /mnt "$SHELLCHECK_IMAGE" -x -P SCRIPTDIR \
	check-config.sh bin/sigra-deploy provision/setup.sh mailpit/gen-cert.sh \
	backup/lib.sh backup/sigra-backup.sh backup/restore-test.sh

step "actionlint"
docker run --rm -v "$REPO:/repo:ro" -w /repo "$ACTIONLINT_IMAGE" -color

echo
echo "Configuração ok"
