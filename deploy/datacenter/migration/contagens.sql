-- Contagens para conferir a migração do RDS (rodar no RDS antes do dump e no banco de prod depois da restauração).
-- psql -v ON_ERROR_STOP=1 -f contagens.sql
-- Revisão esperada no dump do RDS: c1d2e3f4a5b6. Depois de prepare_db.py: a head atual (b8c9d0e1f2a3 ou mais nova).
SELECT version_num AS revisao_alembic FROM alembic_version;

SELECT 'usuarios' AS tabela, count(*) AS linhas FROM usuarios
UNION ALL SELECT 'alocacao', count(*) FROM alocacao
UNION ALL SELECT 'salas', count(*) FROM salas
UNION ALL SELECT 'tipos_sala', count(*) FROM tipos_sala
UNION ALL SELECT 'solicitacoes', count(*) FROM solicitacoes
UNION ALL SELECT 'professores', count(*) FROM professores
UNION ALL SELECT 'disciplinas', count(*) FROM disciplinas
UNION ALL SELECT 'cursos', count(*) FROM cursos
UNION ALL SELECT 'periodos', count(*) FROM periodos
UNION ALL SELECT 'google_credentials', count(*) FROM google_credentials
ORDER BY tabela;
