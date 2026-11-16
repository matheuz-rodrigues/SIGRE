# SIGRA no Data Center da UEPA: configuração e runbook

Esta pasta tem tudo o que roda na VM da DSPD: Caddy, aplicação (prod e hml), observabilidade, Mailpit, backup
e o script de deploy. Ela substitui a infraestrutura da AWS (o Terraform do `sigra-infra` só é desmontado na F8).

O repositório é **público**: aqui ficam só modelos (`*.env.example`). Valores reais, IPs liberados no SSH,
hosts do relay e do backup ficam na VM (`/srv/sigra/<env>/.env`, `/etc/sigra/*`, todos `chmod 600`) e no
cofre de senhas da equipe.

## Como fica a VM

```
Internet ──80/443──▶ Caddy (sigra-edge) ── único container com portas publicadas
                      │  sigra-prod-edge 172.30.10.0/24 (Caddy .2)    sigra-hml-edge 172.30.20.0/24 (Caddy .2)
                      ├─ sigra.uepa.br         → front prod           ├─ hml.sigra.uepa.br     → front hml
                      └─ api.sigra.uepa.br     → api prod ─ db         └─ api.hml.sigra.uepa.br → api hml ─ db
                                                (rede internal)                                  (rede internal)
Loopback: Grafana 127.0.0.1:3000, Mailpit 127.0.0.1:8025 (acesso por túnel SSH)
Saída:    GHCR/GitHub, Let's Encrypt, Cloudflare Turnstile, Google, relay SMTP, host de backup (SFTP)
```

| Pasta | O que é |
|---|---|
| `app/` | Compose da aplicação (um arquivo para `-p sigra-prod` e `-p sigra-hml`) e modelos de `.env` |
| `caddy/` | TLS automático (Let's Encrypt) e roteamento dos quatro domínios |
| `observability/` | Alloy → Loki → Grafana, com alertas por e-mail (regras do `docs/SEGURANCA.md` e do backup) |
| `mailpit/` | Captura os e-mails de hml (códigos de MFA) |
| `backup/` | `pg_dump` diário de prod para restic (SFTP, cifrado) e teste de restauração |
| `migration/` | SQL da migração do RDS |
| `provision/` | Preparação da VM (F3) |
| `bin/sigra-deploy` | Deploy, rollback, status e atualização da infra |
| `check-config.sh` | Validação usada no CI (job `deploy-config`) |

Regras que não podem ser quebradas:

- **Nenhum serviço da aplicação tem `ports:`.** O Docker publica portas por fora do ufw; uma porta esquecida
  fica exposta mesmo com o firewall fechado. O `check-config.sh` falha se `app/compose.yml` publicar portas.
- **Ninguém da equipe de deploy fica no grupo `docker`** (equivale a root). O deploy é `sudo sigra-deploy`,
  e o sudoers libera só esse comando para o grupo `sigra-deploy`.
- **Não há runner do GitHub na VM.** O SIGRE é público, e um PR de fork poderia rodar um workflow no runner.
- A API tem subdomínio próprio: o cookie de refresh usa `Path=/auth` (`REFRESH_COOKIE_PATH`).
- `FORWARDED_ALLOW_IPS` é o IP fixo do Caddy na rede do ambiente (172.30.10.2 em prod, 172.30.20.2 em hml);
  sem ele, o rate limit e o `auth_events` registram o IP do Caddy.

## Imagens e configuração no GitHub (uma vez, depois do merge na main)

O workflow **Build** (`.github/workflows/build.yml`) roda depois do CI em cada push na `main`: builda
`sigra-api`, `sigra-front-hml` e `sigra-front-prod`, roda o Trivy (CRITICAL/HIGH com correção bloqueiam) e
publica no GHCR com a tag `sha-<commit>`. O resumo do job mostra os digests; o relatório do Trivy fica como
artifact.

Ações do dono do repositório:

1. **Variables** (Settings → Secrets and variables → Actions → Variables), embutidas no build do front:

   | Variável | hml | prod |
   |---|---|---|
   | `*_VITE_API_URL` | `HML_VITE_API_URL=https://api.hml.sigra.uepa.br` | `PROD_VITE_API_URL=https://api.sigra.uepa.br` |
   | `*_VITE_TURNSTILE_SITE_KEY` | `1x00000000000000000000AA` (chave de teste) | chave do widget com o domínio final |
   | `*_VITE_CADASTRO_PUBLICO` | `true` | `true` ou `false`, conforme a decisão da gestão |

2. Depois do primeiro Build, deixar **públicos** os pacotes `sigra-api`, `sigra-front-hml` e `sigra-front-prod`
   (Packages → Package settings → Change visibility). O código já é público e as imagens não têm segredo;
   assim a VM baixa sem credencial.
3. Apagar os secrets da AWS: `CLOUDFRONT_DISTRIBUTION_ID`, `ECR_REPOSITORY_URL`, `ECS_CLUSTER_NAME`,
   `ECS_SERVICE_NAME`, `S3_BUCKET_NAME`, `SIGRE_DEPLOY_ROLE_ARN`, `VITE_API_URL`, `VITE_TURNSTILE_SITE_KEY`.

## F3: provisionar a VM

Pré-requisitos da DSPD: VM Ubuntu 24.04 (2 vCPU, 4 GB, 60 GB), registros A dos quatro domínios, 80/443 abertas
para a internet e 22 só para VPN/IPs da equipe, saída HTTPS liberada.

1. Cada pessoa da equipe coloca a chave pública em `~/.ssh/authorized_keys` do seu usuário na VM.
2. Rodar o provisionamento (os IPs e usuários reais não vão para o Git):

   ```bash
   sudo git clone https://github.com/matheuz-rodrigues/SIGRE.git /srv/sigra/repo
   sudo SSH_ALLOWED_CIDRS="<cidr-da-vpn> <ip>/32" SIGRA_ADMINS="<u1> <u2>" SIGRA_DEPLOYERS="<u3>" \
        /srv/sigra/repo/deploy/datacenter/provision/setup.sh
   ```

   Ele instala Docker (repositório oficial) com rotação de logs, liga as atualizações automáticas, cria os
   usuários (admins com sudo; deployers só com `sigra-deploy`), aplica SSH só por chave, configura o ufw,
   cria `/srv/sigra` e `/etc/sigra` e instala o `sigra-deploy`. **Abra uma segunda sessão SSH antes de fechar a
   primeira** para confirmar que o acesso por chave funciona.
3. Preencher, com `chmod 600` e cópia no cofre:
   - `/etc/sigra/edge.env` (`caddy/edge.env.example`)
   - `/etc/sigra/grafana.env` (`observability/grafana.env.example`)
   - `/etc/sigra/restic.env` e `/etc/sigra/restic.pass` (`backup/restic.env.example`), mais a chave SSH do
     backup e o `Host sigra-backup` em `/root/.ssh/config`
   - `/srv/sigra/prod/.env` e `/srv/sigra/hml/.env` (`app/*.env.example`). Gere segredos novos: tudo que foi
     usado na AWS conta como exposto.
4. Subir a infraestrutura comum: `sudo sigra-deploy infra <commit da main>`.
5. **Saída da F3:** `curl -I http://sigra.uepa.br` responde 301 para `https://`, os quatro domínios têm
   certificado válido e uma varredura externa (`nmap -Pn <ip>`) mostra só 80 e 443.

## Deploy

O commit é o SHA completo de um commit da `main` cujo workflow Build terminou (copie do GitHub).

```bash
sudo sigra-deploy status                 # commit e saúde de prod, hml e Caddy
sudo sigra-deploy hml  <sha>             # sempre primeiro
sudo sigra-deploy prod <sha>             # só aceita o commit que está saudável em hml
sudo sigra-deploy rollback <hml|prod>    # volta para o release anterior
sudo sigra-deploy release prod <sha>     # só grava o release.env, sem subir nada (migração do RDS, F6)
sudo sigra-deploy infra <sha>            # Caddy, observabilidade, Mailpit, backup e o próprio sigra-deploy
```

O deploy extrai `deploy/datacenter/` do próprio commit (`/srv/sigra/releases/<sha>`), resolve as imagens
`sha-<commit>` para digest, grava `/srv/sigra/<env>/release.env` e roda `docker compose up --wait`. Se a
subida não ficar saudável em 5 minutos, ele volta sozinho para o release anterior. Cada deploy fica em
`/srv/sigra/<env>/releases.log`. Em prod, antes de subir, ele grava um `pg_dump` em
`/srv/sigra/prod/predeploy/` (mantém os 3 últimos).

### Rollback com migration

A API aplica as migrations no startup (`backend/scripts/prepare_db.py`). Se a versão nova aplicou uma migration
e precisa ser revertida, o rollback da imagem não desfaz o schema. Nesse caso:

```bash
sudo sigra-deploy rollback prod
# se a versão anterior não funcionar com o schema novo, restaure o dump pré-deploy:
DB=$(sudo docker ps -q --filter label=com.docker.compose.project=sigra-prod --filter label=com.docker.compose.service=db)
sudo docker exec -i "$DB" sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
  < /srv/sigra/prod/predeploy/<arquivo>.dump
```

## F4: homologação

1. `sudo sigra-deploy hml <sha>`. O hml começa com banco limpo; o admin de teste é criado com
   `ADMIN_SEED_PASSWORD` no primeiro start (depois esvazie a variável e troque a senha pelo painel).
2. O SMTP de hml aponta para o Mailpit: `ssh -L 8025:127.0.0.1:8025 <usuario>@<vm>` e abra
   `http://localhost:8025` para ler os códigos de MFA. O Turnstile usa as chaves de teste da Cloudflare.
3. Rodar os testes E2E do SIGRA em hml, só com contas de teste.
4. Validar o relay de produção sem depender do login (variáveis do relay da DSPD):
   `sudo docker compose -p sigra-hml exec -e SMTP_HOST=<relay> -e SMTP_PORT=587 -e SSL_CERT_FILE= api python3 scripts/test_smtp.py <destino@uepa.br>`
5. Google Agenda: cadastrar `https://api.hml.sigra.uepa.br/google/callback` no Google Cloud e conectar uma conta.
6. Navegar pelas telas com a CSP em Report-Only e conferir o console do navegador.
7. Ensaio da migração (depois do E2E): restaurar uma cópia do dump do RDS em hml seguindo a F6 com
   `sigra-hml` no lugar de `sigra-prod`, conferir as contagens e recriar o banco de hml vazio.

**Saída da F4:** roteiro de testes aprovado em hml e registrado.

## F5: observabilidade e backup

- `sudo sigra-deploy infra <sha>` já sobe Loki, Alloy e Grafana e instala o `sigra-backup.timer` (02:00,
  hora de Belém). Grafana: `ssh -L 3000:127.0.0.1:3000 <usuario>@<vm>` → `http://localhost:3000`.
- Alertas provisionados (pasta SIGRA): pico de falhas de login, bloqueios, refresh token reutilizado e
  backup sem sucesso em 26 h. Eles chegam por e-mail pelo relay (`ALERT_EMAILS`).
- Verificação externa: cadastrar `https://sigra.uepa.br` e `https://api.sigra.uepa.br/health` num monitor de
  disponibilidade (ex.: UptimeRobot), que avisa se a VM inteira cair.
- Backup: inicializar o repositório uma vez (`sudo sh -c 'set -a; . /etc/sigra/restic.env; restic init'`),
  depois `sudo systemctl start sigra-backup.service` e `journalctl -u sigra-backup.service` (deve terminar
  com `BACKUP_OK`). Retenção: 7 diários, 4 semanais, 6 mensais.
- Prova de restauração em hml:
  `sudo /srv/sigra/releases/<sha>/backup/restore-test.sh` (restaura o último snapshot de prod em hml, compara
  as contagens e recria o banco de hml vazio).
- Teste de alerta: em hml, errar a senha de uma conta de teste mais de 30 vezes em 5 minutos (ou de vários
  IPs) e confirmar o e-mail do alerta.

**Saída da F5:** um alerta disparado em teste e uma restauração concluída (item 9 do plano de providências).

## F6: migração do RDS e go-live

O dump tem dados pessoais (nome, e-mail, telefone). Ele fica só na máquina de quem fez o dump e na VM, pelo
menor tempo possível, e não passa por chat, issue nem drive.

**Revisões:** o RDS está na revisão Alembic `c1d2e3f4a5b6` (último deploy na AWS, commit 223626e). A versão
atual cria tabelas (`auth_events`, `mfa_codes`), converte as datas de `refresh_tokens` e **adiciona a coluna
`alocacao.google_owner_id`**. Por isso o `prepare_db.py` roda `alembic upgrade head` em banco existente; não
pule o passo 6.

### Dump do RDS (quem tem acesso à AWS)

O RDS está numa subnet privada. O caminho é uma EC2 temporária com SSM fazendo port forwarding:

1. Ligar o RDS e rodar `migration/contagens.sql` para anotar as contagens:
   `aws rds start-db-instance --db-instance-identifier <RDS_ID> --profile <PROFILE>` e
   `aws rds wait db-instance-available --db-instance-identifier <RDS_ID> --profile <PROFILE>`.
2. Criar a ponte: EC2 `t4g.nano`, Amazon Linux 2023, subnet pública da VPC do SIGRA, instance profile
   `AmazonSSMManagedInstanceCore`, security group **sem entrada**. No security group do RDS, liberar a 5432 só a
   partir do security group da ponte, temporariamente.
3. Túnel e dump (precisa do `session-manager-plugin` e de `pg_dump` 15 ou mais novo; senha no segredo
   `<SECRET_DB_CREDENTIALS>` do Secrets Manager):

   ```bash
   aws ssm start-session --target <INSTANCE_ID> \
     --document-name AWS-StartPortForwardingSessionToRemoteHost \
     --parameters 'host=<RDS_ENDPOINT>,portNumber=5432,localPortNumber=15432' --profile <PROFILE>
   # em outro terminal
   pg_dump -h localhost -p 15432 -U <DB_USER> -d <DB_NAME> -Fc --no-owner --no-privileges -f sigra-rds.dump
   ```

4. `scp sigra-rds.dump <usuario>@<vm>:/tmp/` e, na VM, `sudo install -d -m 0700 /srv/sigra/migracao &&
   sudo mv /tmp/sigra-rds.dump /srv/sigra/migracao/`. Apagar a cópia local, encerrar a EC2, remover a regra do
   security group e parar o RDS.

### Restauração na VM

```bash
REL=/srv/sigra/releases/<sha>
C="docker compose -p sigra-prod -f $REL/app/compose.yml --env-file /srv/sigra/prod/.env --env-file /srv/sigra/prod/release.env"
```

1. Gravar o `release.env` de prod **sem subir a API** (o startup num banco vazio criaria o schema atual, e a
   restauração falharia): com hml saudável no mesmo commit, `sudo sigra-deploy release prod <sha>`.
2. Subir só o banco: `sudo $C up -d --wait db`.
3. Restaurar (o dump é de root, por isso o `sudo cat`):
   ```bash
   sudo cat /srv/sigra/migracao/sigra-rds.dump | sudo $C exec -T db sh -c \
     'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --role="$POSTGRES_USER" --exit-on-error'
   ```
4. Conferir a revisão (`c1d2e3f4a5b6`) e as contagens:
   `sudo $C exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < $REL/migration/contagens.sql`
5. SQL pós-restauração (refresh tokens em texto puro e client secret do Google):
   `sudo $C exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < $REL/migration/pos-restauracao.sql`
6. Migrations até a head: `sudo $C run --rm --no-deps api python scripts/prepare_db.py`
   (deve mostrar `Revisão c1d2e3f4a5b6 -> <head>`).
7. Reservas gravadas com +3 h (bug B3). Primeiro só listar as candidatas e revisar com o time:
   ```bash
   sudo $C run --rm --no-deps -T api python scripts/corrigir_fuso_reservas.py
   ```
   Depois aplicar e anexar ao `releases.log` a linha de registro (quem rodou e em quais ids). Ela precisa ser
   anexada do host, porque o container é apagado ao sair:
   ```bash
   sudo $C run --rm --no-deps api python scripts/corrigir_fuso_reservas.py \
     --ids <ids> --aplicar --responsavel "$USER" | tee /tmp/fuso.out
   grep '^REGISTRO' /tmp/fuso.out | cut -f2- | sudo tee -a /srv/sigra/prod/releases.log && rm /tmp/fuso.out
   sudo $C run --rm --no-deps api python scripts/corrigir_fuso_reservas.py --relatorio
   ```
   Cole a saída do `--relatorio` na issue da migração (só ids, horários e responsável, sem dados pessoais).
   Repetir o comando com os mesmos ids não recua o horário de novo: as já corrigidas ficam marcadas na
   tabela `correcao_fuso_reservas` e são puladas. Se cair no meio, rode de novo.
8. Subir tudo: `sudo sigra-deploy prod <sha>` (o hml precisa estar saudável no mesmo commit).
9. Rodar `contagens.sql` de novo, comparar com as do RDS e apagar o dump: `sudo shred -u /srv/sigra/migracao/sigra-rds.dump`.
10. Trocar a senha do admin migrado pelo painel e confirmar que o código de MFA chega em
    `campusananindeua@uepa.br`.
11. Rodar o roteiro de testes em prod. Sem violações de CSP no console, trocar `CSP_HEADER_NAME` para
    `Content-Security-Policy` em `/srv/sigra/prod/.env` e rodar `sudo sigra-deploy prod <sha>` de novo.

**Saída da F6:** o admin entra com MFA em `https://sigra.uepa.br` e o primeiro backup de prod está no destino.

## F7: evidências para a DSPD

Coletar no ambiente real: `curl -I` (redirect e cabeçalhos), SSL Labs dos quatro domínios, prints dos cookies
(`HttpOnly`, `Secure`, `SameSite`), resposta 429 com `Retry-After`, MFA por e-mail, varredura de portas (só 80 e
443), alerta disparado e restauração do backup. O pentest só com autorização formal, escopo e janela. Tudo vai
à DSPD com o pedido de reavaliação (item 10).

## F8: desligar a AWS (dono do `sigra-infra`)

Depois de 14 dias de produção sem incidentes e de uma restauração testada a partir do backup do Data Center.
O `sigra-infra` não é alterado por este repositório; os passos são do dono dele:

1. `gh workflow disable "Enable Infrastructure"` e `"Disable Infrastructure"` no `sigra-infra`. Até aqui, o cron
   do Disable é útil: a AWS religa sozinha um RDS parado há 7 dias, e o Disable o para de novo.
2. Rodar **Destroy Infrastructure** (digitando `destroy`): remove VPC, RDS, ALB, ECS, ECR, S3, CloudFront,
   Secrets Manager e CloudWatch e cria um snapshot final do RDS. Apagar o snapshot após 30 dias de produção
   no Data Center.
3. Esvaziar o bucket de estado do Terraform (versionado: apagar todas as versões) e rodar
   `terraform -chdir=_bootstrap destroy` com o estado local. Isso remove o provedor OIDC e as roles de deploy.
4. Apagar os secrets da AWS no `sigra-infra` (`AWS_DEPLOY_ROLE_ARN`, `TF_VAR_*`).
5. Procurar recursos fora do Terraform (identidade e credencial SMTP do SES):
   `aws resourcegroupstaggingapi get-resources --profile <PROFILE>` e o Cost Explorer do mês seguinte.

**Saída da F8:** nenhuma cobrança da AWS no mês seguinte.

## Rotação de segredos

Ver `docs/SEGURANCA.md` ("Rotação de segredos"). Depois de editar `/srv/sigra/<env>/.env`, rode
`sudo sigra-deploy <env> <commit atual>` para recriar os containers com os valores novos.
