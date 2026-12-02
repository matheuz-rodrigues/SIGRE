-- Rodar no banco de prod logo depois do pg_restore do dump do RDS e ANTES de subir a API.
-- Em seguida: docker compose ... run --rm api python scripts/prepare_db.py (aplica as migrations até a head).
\set ON_ERROR_STOP on

BEGIN;

-- Os refresh tokens do RDS estão em texto puro e não valem mais: todos fazem login de novo.
-- A migration a7b8c9d0e1f2 converte as colunas de data para timestamptz na tabela já vazia.
TRUNCATE refresh_tokens;

-- O client ID/secret do Google não ficam mais no banco (lidos do ambiente).
UPDATE google_credentials SET client_id = NULL, client_secret = NULL;

COMMIT;
