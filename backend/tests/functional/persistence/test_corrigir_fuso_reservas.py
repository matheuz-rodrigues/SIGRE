"""scripts/corrigir_fuso_reservas.py: aplicar duas vezes com os mesmos ids recua o horário uma vez só."""
import importlib.util
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.try_database import Base
from app.models.allocation import Alocacao

_SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "corrigir_fuso_reservas.py"

INICIO = datetime(2026, 3, 2, 17, 0)  # gravado errado: o certo é 14:00
RRULE = "RRULE:FREQ=WEEKLY;BYDAY=MO\nEXDATE;TZID=America/Belem:20260309T170000"


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location("corrigir_fuso_reservas", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def Session(tmp_path, script, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'fuso.db'}")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(script, "SessionLocal", factory)
    with factory() as db:
        db.add_all([
            Alocacao(id=1, fk_usuario=1, fk_sala=1, tipo="EVENTO", status="APPROVED",
                     dia_horario_inicio=INICIO, dia_horario_saida=INICIO + timedelta(hours=2)),
            Alocacao(id=2, fk_usuario=1, fk_sala=1, tipo="AULA", status="APPROVED", recurrency=RRULE,
                     dia_horario_inicio=INICIO, dia_horario_saida=INICIO + timedelta(hours=2)),
            Alocacao(id=3, fk_usuario=1, fk_sala=1, tipo="SOLICITACAO", status="APPROVED",
                     dia_horario_inicio=INICIO, dia_horario_saida=INICIO + timedelta(hours=2)),
        ])
        db.commit()
    yield factory
    engine.dispose()


def _reserva(Session, id_):
    with Session() as db:
        return db.get(Alocacao, id_)


def test_aplicar_duas_vezes_recua_so_tres_horas(script, Session, capsys):
    script.main(["--ids", "1,2", "--aplicar", "--responsavel", "fulano"])
    script.main(["--ids", "1,2", "--aplicar", "--responsavel", "ciclano"])

    for id_ in (1, 2):
        a = _reserva(Session, id_)
        assert a.dia_horario_inicio == datetime(2026, 3, 2, 14, 0)
        assert a.dia_horario_saida == datetime(2026, 3, 2, 16, 0)
    assert "EXDATE;TZID=America/Belem:20260309T140000" in _reserva(Session, 2).recurrency

    with Session() as db:
        marcas = db.execute(select(script.CONTROLE)).all()
    assert {(m.fk_alocacao, m.responsavel) for m in marcas} == {(1, "fulano"), (2, "fulano")}

    saida = capsys.readouterr().out
    assert "Já corrigidas antes, puladas: [1, 2]" in saida
    registros = [l for l in saida.splitlines() if l.startswith("REGISTRO\t")]
    assert len(registros) == 2
    assert "\tfulano\tcorrigir_fuso_reservas\t" in registros[0]
    assert "corrigidos=[1, 2] ja_corrigidos=[]" in registros[0]
    assert "\tciclano\t" in registros[1]
    assert "corrigidos=[] ja_corrigidos=[1, 2]" in registros[1]


def test_listagem_e_relatorio_depois_de_aplicar(script, Session, capsys):
    script.main(["--ids", "1", "--aplicar", "--responsavel", "fulano"])
    capsys.readouterr()

    script.main([])
    listagem = capsys.readouterr().out
    assert "1 reserva(s) candidata(s). 1 já corrigida(s)" in listagem

    script.main(["--relatorio"])
    relatorio = capsys.readouterr().out
    assert "02/03/2026 17:00  02/03/2026 14:00  fulano" in relatorio
    assert "1 reserva(s) corrigida(s)." in relatorio


def test_log_em_arquivo_quando_pedido(script, Session, tmp_path):
    log = tmp_path / "releases.log"
    script.main(["--ids", "1", "--aplicar", "--responsavel", "fulano", "--log", str(log)])
    linhas = log.read_text(encoding="utf-8").splitlines()
    assert len(linhas) == 1
    assert linhas[0].split("\t")[1:3] == ["fulano", "corrigir_fuso_reservas"]


def test_solicitacao_nos_ids_nao_altera_nada(script, Session):
    with pytest.raises(SystemExit, match=r"\[3\]"):
        script.main(["--ids", "1,3", "--aplicar", "--responsavel", "fulano"])
    assert _reserva(Session, 1).dia_horario_inicio == INICIO
    assert _reserva(Session, 3).dia_horario_inicio == INICIO


def test_aplicar_exige_responsavel(script, Session):
    with pytest.raises(SystemExit, match="--responsavel"):
        script.main(["--ids", "1", "--aplicar"])
    assert _reserva(Session, 1).dia_horario_inicio == INICIO
