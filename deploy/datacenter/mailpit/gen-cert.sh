#!/usr/bin/env bash
# Gera o certificado do Mailpit (hml) e o bundle de CAs que a API de hml usa via SSL_CERT_FILE.
# Uso (root, na VM): deploy/datacenter/mailpit/gen-cert.sh
set -euo pipefail

DIR=/srv/sigra/hml/certs
install -d -m 0755 "$DIR"

if [[ ! -s "$DIR/mailpit.key" ]]; then
	openssl req -x509 -newkey rsa:2048 -nodes -days 825 \
		-subj "/CN=mailpit" -addext "subjectAltName=DNS:mailpit" \
		-keyout "$DIR/mailpit.key" -out "$DIR/mailpit.crt"
fi

# Legível pelo usuário do container do Mailpit. No host, /srv/sigra/hml é 0700 de root, então só root
# chega aqui; a chave só protege a captura de e-mails de teste de hml
chmod 0644 "$DIR/mailpit.key" "$DIR/mailpit.crt"

# CAs do sistema + certificado do Mailpit: Google e Turnstile (via certifi) não são afetados,
# e o smtplib passa a confiar no Mailpit
cat /etc/ssl/certs/ca-certificates.crt "$DIR/mailpit.crt" > "$DIR/ca-bundle.crt"
chmod 0644 "$DIR/ca-bundle.crt"

echo "Certificado e bundle em $DIR"
