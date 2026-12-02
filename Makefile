# Variáveis
DC_DEV = docker compose -f docker-compose.dev.yml

.PHONY: dev down-dev logs-dev clean reset shell-backend shell-db help

# Produção e homologação rodam no Data Center: veja deploy/datacenter/README.md

# --- Desenvolvimento ---
dev: ## Sobe o ambiente de desenvolvimento (Hot-Reload)
	$(DC_DEV) up --build -d

down-dev: ## Para o ambiente de desenvolvimento
	$(DC_DEV) down

logs-dev: ## Mostra os logs de desenvolvimento
	$(DC_DEV) logs -f

# --- Utilitários ---
clean: ## Remove containers, redes, volumes e imagens locais
	$(DC_DEV) down -v --rmi local

reset: clean dev ## Faz um reset completo e sobe em modo dev

shell-backend: ## Acessa o terminal do backend (Dev)
	docker exec -it sigra_backend bash

shell-db: ## Acessa o terminal do banco de dados (Dev)
	docker exec -it sigra_db sh -c 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

help: ## Mostra esta ajuda
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'
