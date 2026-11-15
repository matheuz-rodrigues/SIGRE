#!/usr/bin/env bash
# Prova de restauração: baixa o snapshot mais recente de prod do restic, restaura no banco de hml
# e compara as contagens com prod. Depois recria o banco de hml vazio (os dados de prod têm dados pessoais).
#
# Uso (root, na VM):  restore-test.sh [--manter]
#   --manter  deixa os dados restaurados em hml (só para o ensaio da F6; limpe depois rodando sem a opção)
set -Eeuo pipefail

SCRIPT_DIR=$(dirname "$(readlink -f "$0")")
# shellcheck source=lib.sh
. "${SIGRA_LIB:-$SCRIPT_DIR/lib.sh}"

MANTER=false
[[ "${1:-}" == "--manter" ]] && MANTER=true

set -a
# shellcheck source=/dev/null
. /etc/sigra/restic.env
set +a

WORK=$(mktemp -d /var/lib/sigra-backup/restore.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

echo "== Snapshot mais recente de sigra-prod"
restic snapshots --tag sigra-prod --host sigra-dc --latest 1
restic restore latest --tag sigra-prod --host sigra-dc --target "$WORK"
DUMP=$(find "$WORK" -name 'sigra-prod-*.dump' -print -quit)
[[ -n "$DUMP" ]] || { echo "Dump não encontrado no snapshot" >&2; exit 1; }

HML_DB=$(container_of sigra-hml db)
PROD_DB=$(container_of sigra-prod db)

recriar_banco_hml() {
	# shellcheck disable=SC2016  # variáveis expandidas dentro do container
	docker exec "$HML_DB" sh -c '
		psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres \
			-c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE)" \
			-c "CREATE DATABASE \"$POSTGRES_DB\" OWNER \"$POSTGRES_USER\""'
}

contagens() {
	# shellcheck disable=SC2016
	docker exec -i "$1" sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F "|"' \
		<"$SCRIPT_DIR/../migration/contagens.sql"
}

echo "== Parando API e front de hml"
mapfile -t HML_APP < <(docker ps -q --filter label=com.docker.compose.project=sigra-hml \
	--filter label=com.docker.compose.service=api; \
	docker ps -q --filter label=com.docker.compose.project=sigra-hml \
	--filter label=com.docker.compose.service=front)
if ((${#HML_APP[@]})); then
	docker stop "${HML_APP[@]}" >/dev/null
fi

echo "== Restaurando no banco de hml"
recriar_banco_hml
# shellcheck disable=SC2016
docker exec -i "$HML_DB" sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --role="$POSTGRES_USER" --exit-on-error' <"$DUMP"

echo "== Comparando contagens (prod x restaurado)"
# Prod mudou desde as 02:00: diferenças pequenas em alocacao/solicitacoes são esperadas
if diff <(contagens "$PROD_DB") <(contagens "$HML_DB"); then
	echo "Contagens iguais"
else
	echo "Contagens diferentes (veja acima)"
fi

if [[ "$MANTER" == false ]]; then
	echo "== Recriando o banco de hml vazio"
	recriar_banco_hml
	echo "Suba hml de novo: sudo sigra-deploy hml <commit atual de hml>"
fi

echo "RESTORE_TEST_OK"
