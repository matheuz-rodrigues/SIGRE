#!/usr/bin/env bash
# Backup diário do banco de prod para o repositório restic no destino da DSPD (SFTP), cifrado.
# Instalado em /usr/local/sbin/sigra-backup e disparado pelo sigra-backup.timer às 02:00 (America/Belem).
#
# /etc/sigra/restic.env (root, chmod 600):
#   RESTIC_REPOSITORY=sftp:sigra-backup:/<caminho>   (Host sigra-backup em /root/.ssh/config, chave própria)
#   RESTIC_PASSWORD_FILE=/etc/sigra/restic.pass        (senha também no cofre, com pelo menos duas pessoas)
#
# Imprime BACKUP_OK ou BACKUP_FALHOU: o Alloy lê o journal e o Grafana alerta sem BACKUP_OK em 26 h.
set -Eeuo pipefail

SCRIPT_DIR=$(dirname "$(readlink -f "$0")")
# shellcheck source=lib.sh
. "${SIGRA_LIB:-$SCRIPT_DIR/lib.sh}"

PROJECT=sigra-prod
WORK=/var/lib/sigra-backup
trap 'echo "BACKUP_FALHOU (linha $LINENO)"; rm -f "$WORK"/*.dump' ERR

set -a
# shellcheck source=/dev/null
. /etc/sigra/restic.env
set +a

install -d -m 0700 "$WORK"
DUMP="$WORK/${PROJECT}-$(date +%Y%m%d-%H%M%S).dump"

# Arquivo local (e não pipe direto para o restic): um pg_dump que falhe no meio não vira snapshot
dump_db "$PROJECT" "$DUMP"

restic backup --tag "$PROJECT" --host sigra-dc "$DUMP"
rm -f "$DUMP"

restic forget --tag "$PROJECT" --host sigra-dc \
	--keep-daily 7 --keep-weekly 4 --keep-monthly 6 --prune

# Domingo: confere a estrutura do repositório
if [[ $(date +%u) -eq 7 ]]; then
	restic check
fi

echo "BACKUP_OK"
