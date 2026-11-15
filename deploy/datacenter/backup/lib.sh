#!/usr/bin/env bash
# Funções comuns aos scripts de backup (source).

# Container de um serviço de um projeto Compose (sem depender do arquivo compose)
container_of() {
	local project=$1 service=$2 id
	id=$(docker ps -q \
		--filter "label=com.docker.compose.project=${project}" \
		--filter "label=com.docker.compose.service=${service}")
	if [[ -z "$id" || $(wc -l <<<"$id") -ne 1 ]]; then
		echo "Container ${service} do projeto ${project} não encontrado (ou mais de um)" >&2
		return 1
	fi
	echo "$id"
}

# pg_dump -Fc do banco do projeto para um arquivo, conferindo que o arquivo abre com pg_restore
dump_db() {
	local project=$1 out=$2 db
	db=$(container_of "$project" db)
	# shellcheck disable=SC2016  # variáveis expandidas dentro do container
	docker exec "$db" sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$out"
	docker exec -i "$db" pg_restore --list >/dev/null <"$out"
}
