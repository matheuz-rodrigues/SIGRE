#!/usr/bin/env bash
# Provisionamento da VM do SIGRA (fase F3). Ubuntu Server 24.04 LTS, rodado uma vez como root,
# a partir de um clone do SIGRE em /srv/sigra/repo:
#
#   sudo git clone https://github.com/matheuz-rodrigues/SIGRE.git /srv/sigra/repo
#   sudo SSH_ALLOWED_CIDRS="<cidr-da-vpn> <ip-da-equipe>/32" \
#        SIGRA_ADMINS="<usuario1> <usuario2>" SIGRA_DEPLOYERS="<usuario3>" \
#        /srv/sigra/repo/deploy/datacenter/provision/setup.sh
#
# Os valores reais (IPs liberados, usuários) não vão para o Git. Cada usuário precisa ter a chave pública
# em ~/.ssh/authorized_keys ANTES de o script desligar o login por senha.
# Idempotente: pode ser rodado de novo.
set -Eeuo pipefail

[[ $EUID -eq 0 ]] || { echo "rode como root" >&2; exit 1; }
: "${SSH_ALLOWED_CIDRS:?defina SSH_ALLOWED_CIDRS (IPs/CIDRs que podem acessar a porta 22)}"
: "${SIGRA_ADMINS:?defina SIGRA_ADMINS (usuários com sudo completo)}"
SIGRA_DEPLOYERS=${SIGRA_DEPLOYERS:-}

HERE=$(dirname "$(readlink -f "$0")")
DC=$(dirname "$HERE")
export DEBIAN_FRONTEND=noninteractive

step() { printf '\n== %s\n' "$*"; }

step "Pacotes base e atualizações automáticas"
apt-get update -q
apt-get install -yq ca-certificates curl gnupg git openssl ufw restic unattended-upgrades
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF

step "Docker Engine e Compose (repositório oficial da Docker)"
install -d -m 0755 /etc/apt/keyrings
if [[ ! -s /etc/apt/keyrings/docker.asc ]]; then
	curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
	chmod a+r /etc/apt/keyrings/docker.asc
fi
# shellcheck source=/dev/null
. /etc/os-release
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
	>/etc/apt/sources.list.d/docker.list
apt-get update -q
apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
install -m 0644 "$HERE/daemon.json" /etc/docker/daemon.json
systemctl enable docker
systemctl restart docker

step "Usuários e grupos"
groupadd -f sigra-deploy
add_user() {
	local user=$1 groups=$2
	if ! id "$user" >/dev/null 2>&1; then
		useradd -m -s /bin/bash "$user"
		passwd -l "$user" >/dev/null
	fi
	usermod -aG "$groups" "$user"
	install -d -m 0700 -o "$user" -g "$user" "/home/$user/.ssh"
	if [[ ! -s "/home/$user/.ssh/authorized_keys" ]]; then
		echo "AVISO: $user ainda não tem chave em /home/$user/.ssh/authorized_keys" >&2
	fi
}
for u in $SIGRA_ADMINS; do add_user "$u" sudo,sigra-deploy; done
for u in $SIGRA_DEPLOYERS; do add_user "$u" sigra-deploy; done
# Admins sem senha de login precisam de sudo sem senha (o acesso é protegido pela chave SSH)
echo "%sudo ALL=(ALL:ALL) NOPASSWD: ALL" >/etc/sudoers.d/10-sigra-admins
# Deploy sem acesso ao Docker: só o sigra-deploy, como root
echo "%sigra-deploy ALL=(root) NOPASSWD: /usr/local/sbin/sigra-deploy" >/etc/sudoers.d/20-sigra-deploy
chmod 0440 /etc/sudoers.d/10-sigra-admins /etc/sudoers.d/20-sigra-deploy
visudo -cq

step "SSH só por chave"
for u in $SIGRA_ADMINS; do
	[[ -s "/home/$u/.ssh/authorized_keys" ]] && HAS_KEY=1
done
if [[ -z "${HAS_KEY:-}" ]]; then
	echo "Nenhum admin tem chave SSH: a configuração do SSH não foi aplicada para não trancar a VM" >&2
else
	install -m 0644 "$HERE/sshd-sigra.conf" /etc/ssh/sshd_config.d/10-sigra.conf
	sshd -t
	systemctl reload ssh
fi

step "Firewall (ufw)"
ufw --force reset >/dev/null
ufw default deny incoming
ufw default allow outgoing
ufw allow 80/tcp
ufw allow 443/tcp
ufw allow 443/udp
for cidr in $SSH_ALLOWED_CIDRS; do
	ufw allow from "$cidr" to any port 22 proto tcp
done
ufw --force enable
# Lembrete: o Docker publica portas por fora do ufw. Só o Caddy tem "ports" (80/443); Grafana e Mailpit
# ficam em 127.0.0.1.

step "Diretórios e segredos"
install -d -m 0755 /srv/sigra /srv/sigra/releases
for env in prod hml; do
	install -d -m 0700 "/srv/sigra/$env"
	install -d -m 0755 "/srv/sigra/$env/certs"
	touch "/srv/sigra/$env/releases.log"
done
install -d -m 0700 /etc/sigra /var/lib/sigra-backup
for f in edge.env grafana.env restic.env; do
	[[ -e "/etc/sigra/$f" ]] || install -m 0600 /dev/null "/etc/sigra/$f"
done

step "Certificado do Mailpit (hml)"
"$DC/mailpit/gen-cert.sh"

step "sigra-deploy"
install -m 0755 "$DC/bin/sigra-deploy" /usr/local/sbin/sigra-deploy

cat <<'EOF'

Provisionamento concluído. Próximos passos (deploy/datacenter/README.md, "F3"):
  1. Preencher /etc/sigra/edge.env, grafana.env e restic.env (+ restic.pass) e os .env de
     /srv/sigra/prod e /srv/sigra/hml (chmod 600, cópia no cofre).
  2. sudo sigra-deploy infra <commit>
  3. Conferir: curl -I http://sigra.uepa.br (301 para https) e varredura externa só com 80 e 443.
EOF
