"""
Corrige reservas gravadas 3 h depois do horário escolhido (bug B3 do relatório de testes E2E).

Antes da correção, "Novo evento" e "Nova aula" gravavam o horário em UTC numa coluna lida como
hora de Belém. Reservas vindas de solicitação aprovada (tipo SOLICITACAO) sempre foram gravadas
certas e ficam de fora.

Uso (de backend/):
    python scripts/corrigir_fuso_reservas.py                      # só lista as candidatas
    python scripts/corrigir_fuso_reservas.py --ids 12,15 --aplicar --responsavel fulano
    python scripts/corrigir_fuso_reservas.py --ids 12,15 --aplicar --responsavel fulano \\
        --sincronizar-google --admin-email adm@uepa.br
    python scripts/corrigir_fuso_reservas.py --relatorio          # o que já foi corrigido, por quem e quando

Idempotência: cada reserva corrigida ganha uma linha na tabela `correcao_fuso_reservas`, gravada
na MESMA transação do UPDATE. Rodar de novo com os mesmos ids não desloca nada: as já corrigidas
são puladas. Com --sincronizar-google, o Google é reenviado para todas as ids pedidas que estão
corrigidas (útil para repetir uma sincronização que falhou).

Registro: a tabela de controle é o registro oficial (vai junto no pg_dump e nos backups). No fim de
cada --aplicar o script imprime uma linha "REGISTRO<TAB>..." no formato do releases.log do
sigra-deploy, para quem rodou anexá-la do host (no container o arquivo se perderia). --log grava a
mesma linha num arquivo, para uso fora do container.

Revise a lista com o time antes de aplicar: nem toda reserva candidata está errada.
Só o início e o fim (e as datas de EXDATE) são deslocados. `data_inicio`/`data_fim` não mudam:
o front manda essas datas como meia-noite UTC, e elas só marcam o dia.
"""
import argparse
import os
import re
import socket
import sys
from datetime import datetime, timedelta

from sqlalchemy import Column, DateTime, Integer, MetaData, String, Table, inspect, select
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.try_database import SessionLocal
from app.models import *  # noqa: F401,F403 - registra todos os modelos
from app.models.allocation import Alocacao
from app.models.room import Sala
from app.models.user import Usuario

DESLOCAMENTO = timedelta(hours=3)
_EXDATE_VALUE = re.compile(r"\d{8}T\d{6}")

# Tabela de controle: uma linha por reserva já corrigida.
# A chave primária em fk_alocacao impede marcar a mesma reserva duas vezes,
# mesmo que duas pessoas rodem o script ao mesmo tempo.
# Fica fora do Base.metadata; o alembic/env.py a ignora no autogenerate.
CONTROLE = Table(
    "correcao_fuso_reservas",
    MetaData(),
    Column("fk_alocacao", Integer, primary_key=True),
    Column("inicio_antes", DateTime, nullable=False),
    Column("inicio_depois", DateTime, nullable=False),
    Column("responsavel", String(255), nullable=False),
    Column("aplicado_em", DateTime, nullable=False),
)


def _corrigir_exdate(recurrency: str) -> str:
    def corrigir_linha(linha: str) -> str:
        if not linha.startswith("EXDATE"):
            return linha
        return _EXDATE_VALUE.sub(
            lambda m: (datetime.strptime(m.group(0), "%Y%m%dT%H%M%S") - DESLOCAMENTO).strftime("%Y%m%dT%H%M%S"),
            linha,
        )
    return "\n".join(corrigir_linha(linha) for linha in recurrency.split("\n"))


def _tem_tabela_controle(db) -> bool:
    return inspect(db.get_bind()).has_table(CONTROLE.name)


def _garantir_tabela_controle(db) -> None:
    try:
        CONTROLE.create(db.get_bind(), checkfirst=True)
    except (OperationalError, ProgrammingError):
        # Outra execução criou a tabela entre o "checkfirst" e o CREATE: tudo bem se ela existe agora
        if not _tem_tabela_controle(db):
            raise


def _ids_ja_corrigidos(db, ids: list[int] | None = None) -> set[int]:
    if not _tem_tabela_controle(db):
        return set()
    consulta = select(CONTROLE.c.fk_alocacao)
    if ids is not None:
        consulta = consulta.where(CONTROLE.c.fk_alocacao.in_(ids))
    return set(db.execute(consulta).scalars())


def _registro(responsavel: str, mensagem: str) -> str:
    """Linha no formato do releases.log do sigra-deploy: data, quem, o quê, resultado (TSV)."""
    agora = datetime.now().astimezone().isoformat(timespec="seconds")
    return f"{agora}\t{responsavel}\tcorrigir_fuso_reservas\t{mensagem}"


def _emitir_registro(linha: str, log_path: str | None) -> None:
    print(f"REGISTRO\t{linha}")
    if log_path:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(linha + "\n")


def listar(db) -> tuple[list[Alocacao], int]:
    ja = _ids_ja_corrigidos(db)
    candidatas = (
        db.query(Alocacao)
        .filter(Alocacao.tipo != "SOLICITACAO")
        .order_by(Alocacao.dia_horario_inicio)
        .all()
    )
    return [a for a in candidatas if a.id not in ja], len(ja)


def imprimir(alocacoes: list[Alocacao], ja_corrigidas: int) -> None:
    print(f"{'id':>6}  {'sala':<10} {'status':<9} {'tipo':<10} {'início atual':<17} → {'corrigido':<17}  uso")
    for a in alocacoes:
        sala = a.sala.codigo_sala if a.sala else a.fk_sala
        inicio = a.dia_horario_inicio
        recorrente = " (semanal)" if a.recurrency else ""
        print(
            f"{a.id:>6}  {str(sala):<10} {a.status:<9} {a.tipo:<10} "
            f"{inicio:%d/%m/%Y %H:%M} → {inicio - DESLOCAMENTO:%d/%m/%Y %H:%M}  {a.uso or ''}{recorrente}"
        )
    print(f"\n{len(alocacoes)} reserva(s) candidata(s). {ja_corrigidas} já corrigida(s) (fora da lista).")


def relatorio(db) -> None:
    """Reservas já corrigidas. Sem dado pessoal: pode ir para a issue da migração."""
    if not _tem_tabela_controle(db):
        print("Nenhuma reserva corrigida (a tabela de controle ainda não existe).")
        return
    linhas = db.execute(select(CONTROLE).order_by(CONTROLE.c.aplicado_em, CONTROLE.c.fk_alocacao)).all()
    print(f"{'id':>6}  {'início antes':<16}  {'início depois':<16}  {'responsável':<20}  aplicado em")
    for r in linhas:
        print(
            f"{r.fk_alocacao:>6}  {r.inicio_antes:%d/%m/%Y %H:%M}  {r.inicio_depois:%d/%m/%Y %H:%M}  "
            f"{r.responsavel:<20}  {r.aplicado_em:%d/%m/%Y %H:%M:%S}"
        )
    print(f"\n{len(linhas)} reserva(s) corrigida(s).")


def aplicar(db, ids: list[int], responsavel: str, log_path: str | None,
            sincronizar_google: bool, admin_email: str | None) -> None:
    # Valida o admin antes de mexer no banco: falhar aqui não deixa nada pela metade.
    admin = None
    if sincronizar_google:
        admin = db.query(Usuario).filter(Usuario.email == admin_email).first() if admin_email else None
        if not admin:
            sys.exit("--sincronizar-google exige --admin-email de um admin existente.")

    _garantir_tabela_controle(db)

    # with_for_update trava as linhas até o commit: duas execuções simultâneas não leem
    # o mesmo horário "antigo" (no PostgreSQL; no SQLite é ignorado).
    alocacoes = (
        db.query(Alocacao)
        .filter(Alocacao.id.in_(ids), Alocacao.tipo != "SOLICITACAO")
        .with_for_update()
        .all()
    )
    faltando = set(ids) - {a.id for a in alocacoes}
    if faltando:
        db.rollback()
        sys.exit(f"Ids inexistentes ou de solicitação (não corrigidos): {sorted(faltando)}")

    ja = _ids_ja_corrigidos(db, ids)
    pendentes = [a for a in alocacoes if a.id not in ja]
    if ja:
        print(f"Já corrigidas antes, puladas: {sorted(ja)}")

    agora = datetime.now()
    for a in pendentes:
        antes = a.dia_horario_inicio
        a.dia_horario_inicio -= DESLOCAMENTO
        a.dia_horario_saida -= DESLOCAMENTO
        if a.recurrency:
            a.recurrency = _corrigir_exdate(a.recurrency)
        db.execute(CONTROLE.insert().values(
            fk_alocacao=a.id,
            inicio_antes=antes,
            inicio_depois=a.dia_horario_inicio,
            responsavel=responsavel,
            aplicado_em=agora,
        ))
    try:
        db.commit()  # UPDATEs e marcas entram juntos, ou nenhum entra
    except IntegrityError:
        db.rollback()
        sys.exit("Outra execução marcou alguma dessas reservas ao mesmo tempo. Nada foi gravado; rode de novo.")

    corrigidos = sorted(a.id for a in pendentes)
    print(f"{len(corrigidos)} reserva(s) corrigida(s) no banco: {corrigidos}")
    mensagem = f"host={socket.gethostname()} corrigidos={corrigidos} ja_corrigidos={sorted(ja)}"

    if sincronizar_google:
        # Reenviar ao Google é seguro repetir: ele recebe o horário que está no banco agora.
        # Por isso sincronizamos também as já corrigidas (caso uma execução anterior tenha falhado aqui).
        from app.services.booking.reservation_service import allocation_service
        ok, falhas = [], []
        for a in alocacoes:
            if a.status != "APPROVED" or not a.google_event_id:
                continue
            room = db.query(Sala).filter(Sala.id == a.fk_sala).first()
            try:
                allocation_service._sync_google_update(db, a, admin, room)
                ok.append(a.id)
                print(f"  Google atualizado: reserva {a.id}")
            except Exception as exc:  # segue com as outras; o erro fica no relatório
                falhas.append(a.id)
                print(f"  FALHA no Google para a reserva {a.id}: {exc}")
        mensagem += f" google_ok={ok} google_falhas={falhas}"

    _emitir_registro(_registro(responsavel, mensagem), log_path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ids", help="ids revisados, separados por vírgula")
    parser.add_argument("--aplicar", action="store_true", help="grava a correção (sem isso, só lista)")
    parser.add_argument("--relatorio", action="store_true", help="lista as reservas já corrigidas")
    parser.add_argument("--sincronizar-google", action="store_true", help="atualiza os eventos aprovados no Google")
    parser.add_argument("--admin-email", help="admin usado como usuário atual na sincronização com o Google")
    parser.add_argument("--responsavel", help="quem está rodando (obrigatório com --aplicar)")
    parser.add_argument("--log", help="também anexa a linha de registro neste arquivo")
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        if args.relatorio:
            relatorio(db)
            return
        if not args.aplicar:
            imprimir(*listar(db))
            return
        if not args.ids:
            sys.exit("--aplicar exige --ids com as reservas revisadas.")
        if not (args.responsavel or "").strip():
            sys.exit("--aplicar exige --responsavel (no container o usuário do sistema é sempre 'app').")
        ids = sorted({int(i) for i in args.ids.split(",") if i.strip()})
        aplicar(db, ids, args.responsavel.strip(), args.log, args.sincronizar_google, args.admin_email)
    finally:
        db.close()


if __name__ == "__main__":
    main()
