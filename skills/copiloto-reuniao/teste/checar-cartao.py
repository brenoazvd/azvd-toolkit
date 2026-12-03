"""Check do motor de cartoes. Rodar: python -I skills/copiloto-reuniao/teste/checar-cartao.py
Tudo em pasta temporaria; nada e escrito no repo. Termina com 'ok' (codigo 0) ou AssertionError."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(AQUI)
SCRIPTS = os.path.join(PLUGIN, "scripts")
CARTAO = os.path.join(SCRIPTS, "cartao.py")
PAINEL = os.path.join(PLUGIN, "painel", "index.html")
sys.path.insert(0, SCRIPTS)  # com python -I o diretorio do script nao entra sozinho
import cartao  # noqa: E402

T0 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
usadas = []  # pastas de trabalho criadas, para conferir o conteudo no fim


def run(pasta, *args, t=T0):
    """Chama cartao.main direto com relogio injetado. Devolve (codigo, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        cod = cartao.main(["--pasta", pasta, *args], agora=t)
    arq = os.path.join(pasta, "cartoes.json")
    if os.path.exists(arq):  # JSON valido apos cada comando
        with open(arq, encoding="utf-8") as f:
            json.load(f)
    return cod, out.getvalue().strip(), err.getvalue().strip()


def estado(pasta):
    with open(os.path.join(pasta, "cartoes.json"), encoding="utf-8") as f:
        return json.load(f)


def nova(base, nome):
    p = os.path.join(base, nome)
    assert run(p, "--iniciar")[0] == 0
    usadas.append(p)
    return p


def pendentes(pasta, t=T0):
    cod, out, _ = run(pasta, "--pendentes", t=t)
    assert cod == 0
    return out.splitlines()


with tempfile.TemporaryDirectory() as base:
    # 1) --pasta obrigatoria; pasta do plugin recusada
    cwd = os.path.join(base, "cwd")
    os.mkdir(cwd)
    r = subprocess.run([sys.executable, "-I", CARTAO, "PERGUNTE", "x"], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 2 and "--pasta" in r.stderr, (r.returncode, r.stderr)
    assert os.listdir(cwd) == []
    for ruim in (PLUGIN, os.path.join(PLUGIN, "scripts"), os.path.join(PLUGIN, "nao-criar")):
        cod, _, err = run(ruim, "--iniciar")
        assert cod == 2 and "plugin" in err, (ruim, cod, err)
    assert not os.path.exists(os.path.join(PLUGIN, "nao-criar"))
    sem_json = os.path.join(base, "sem-json")  # sem --iniciar, a pasta precisa ter cartoes.json
    assert run(sem_json, "--listar")[0] == 2 and not os.path.exists(sem_json)
    vazia = os.path.join(base, "vazia")
    os.mkdir(vazia)
    assert run(vazia, "PERGUNTE", "x")[0] == 2 and os.listdir(vazia) == []
    for h in ("--help", "-h"):  # ajuda: so como 1o argumento, sem --pasta e sem escrever nada
        r = subprocess.run([sys.executable, "-I", CARTAO, h], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0 and "fonte" in r.stdout and "ERRO" not in r.stderr, (h, r)
        assert os.listdir(cwd) == []
    pf = nova(base, "pfonte")  # fonte aparece entre colchetes no --listar; sem fonte, sem colchetes
    assert run(pf, "PERGUNTE", "texto com fonte", "reuniao de ontem")[0] == 0
    assert run(pf, "PERGUNTE", "texto sem fonte")[0] == 0
    linhas = run(pf, "--listar")[1].splitlines()
    assert linhas[0].endswith("[reuniao de ontem]") and not linhas[1].endswith("]"), linhas

    # 2) --iniciar: cartoes.json valido, painel identico, idempotente; via python -I
    p2 = os.path.join(base, "p2")
    r = subprocess.run([sys.executable, "-I", CARTAO, "--iniciar", "--pasta", p2], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and "http.server" in r.stdout and "127.0.0.1" in r.stdout, r
    usadas.append(p2)
    assert estado(p2)["cartoes"] == [] and estado(p2)["pauta"] == []
    with open(PAINEL, "rb") as a, open(os.path.join(p2, "index.html"), "rb") as b:
        assert a.read() == b.read()
    assert run(p2, "PERGUNTE", "Qual o prazo?", t=T0)[0] == 0
    assert run(p2, "--iniciar")[0] == 0
    assert len(estado(p2)["cartoes"]) == 1

    # 3) duplicado barrado (--pasta em qualquer posicao)
    p3 = nova(base, "p3")
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        assert cartao.main(["PERGUNTE", "Qual o prazo?", "--pasta", p3], agora=T0) == 0
    assert "cartao 1 gravado" in out.getvalue()
    for variante in ("qual o PRAZO", "Qual ó prazo!!", "  qual   o prazo ? "):
        cod, out, _ = run(p3, "PERGUNTE", variante)
        assert cod == 0 and out == "duplicado de 1", (variante, cod, out)
    assert run(p3, "RESPONDA", "qual o prazo")[1] == "duplicado de 1"  # qualquer tipo
    assert len(estado(p3)["cartoes"]) == 1
    assert run(p3, "--feito", "1", "dia 15")[0] == 0
    assert run(p3, "PERGUNTE", "qual o prazo")[1] == "duplicado de 1"  # respondido tambem barra
    assert len(estado(p3)["cartoes"]) == 1
    assert run(p3, "--tirar", "1")[0] == 0 and estado(p3)["cartoes"] == []
    assert run(p3, "PERGUNTE", "qual o prazo")[1] == "cartao 2 gravado (PERGUNTE)"  # --tirar libera o texto, mas o id 1 não volta

    # 4) --pendentes: so abertos de PERGUNTE/RESPONDA/AÇÃO
    p4 = nova(base, "p4")
    assert pendentes(p4) == ["nenhum pendente"]
    for tipo, txt in (("PERGUNTE", "pergunta um"), ("DECIDIDO", "decidiu dois"), ("RESPONDA", "responda tres"),
                      ("ATENÇÃO", "atencao quatro"), ("AÇÃO", "acao cinco"), ("NÚMERO", "numero seis"), ("IDEIA", "ideia sete")):
        assert run(p4, tipo, txt)[0] == 0
    assert pendentes(p4) == ["1 PERGUNTE pergunta um", "3 RESPONDA responda tres", "5 AÇÃO acao cinco"]

    # 5) --feito com resposta
    assert run(p4, "--feito", "1", "dia 15")[0] == 0
    assert pendentes(p4) == ["3 RESPONDA responda tres", "5 AÇÃO acao cinco"]
    c1 = estado(p4)["cartoes"][0]
    assert c1["feito"] is True and c1["resposta"] == "dia 15"
    cod, _, err = run(p4, "--feito", "99")
    assert cod == 1 and "99" in err
    assert run(p4, "--feito", "2")[0] == 0 and "resposta" not in estado(p4)["cartoes"][1]
    resp_longa = " ".join(f"r{i}" for i in range(20))
    assert run(p4, "--feito", "3", resp_longa)[0] == 0
    assert len(estado(p4)["cartoes"][2]["resposta"].split()) == 14

    # 6) --validade com relogio injetado
    p6 = nova(base, "p6")
    assert run(p6, "ATENÇÃO", "Cuidado com o prazo", "--validade", "5", t=T0)[0] == 0
    assert run(p6, "AÇÃO", "Ligar pro cliente", "--validade", "5", t=T0)[0] == 0
    cartoes = estado(p6)["cartoes"]
    assert datetime.fromisoformat(cartoes[0]["expira"]).tzinfo is not None
    for t, esperado in ((T0, False), (T0 + timedelta(minutes=4), False), (T0 + timedelta(minutes=5), True)):
        assert all(cartao.expirado(c, t) is esperado for c in cartoes), (t, esperado)
    assert pendentes(p6, T0 + timedelta(minutes=4)) == ["2 AÇÃO Ligar pro cliente"]
    assert run(p6, "ATENÇÃO", "cuidado com o prazo", t=T0 + timedelta(minutes=4))[1] == "duplicado de 1"
    assert pendentes(p6, T0 + timedelta(minutes=5)) == ["nenhum pendente"]  # AÇÃO vencida sai
    cod, out, _ = run(p6, "ATENÇÃO", "cuidado com o prazo", t=T0 + timedelta(minutes=5))  # vencido nao barra
    assert cod == 0 and out == "cartao 3 gravado (ATENÇÃO)", out
    assert "(expirado)" in run(p6, "--listar", t=T0 + timedelta(minutes=5))[1]
    antes = estado(p6)
    for ruim in ("abc", "0", "-3", "2.5"):
        cod, _, err = run(p6, "ATENÇÃO", "texto novo " + ruim, "--validade", ruim)
        assert cod == 2 and "--validade" in err, (ruim, cod)
    assert estado(p6)["cartoes"] == antes["cartoes"]

    # 7) pauta
    p7 = nova(base, "p7")
    assert run(p7, "--coberto", "1")[0] == 1  # pauta vazia
    assert run(p7, "--pauta", "abertura", "orcamento", "prazos")[0] == 0
    assert [p["coberto"] for p in estado(p7)["pauta"]] == [False] * 3
    assert run(p7, "--coberto", "1", "3")[0] == 0
    assert [p["coberto"] for p in estado(p7)["pauta"]] == [True, False, True]
    antes = estado(p7)["pauta"]
    assert run(p7, "--coberto", "2", "9")[0] != 0 and estado(p7)["pauta"] == antes
    assert run(p7, "--coberto", "0")[0] != 0 and estado(p7)["pauta"] == antes
    listado = run(p7, "--listar")[1].splitlines()
    assert "[x] 1 abertura" in listado and "[ ] 2 orcamento" in listado and "[x] 3 prazos" in listado
    assert run(p7, "PERGUNTE", "algo")[0] == 0
    assert run(p7, "--limpar")[0] == 0
    assert estado(p7)["cartoes"] == [] and estado(p7)["pauta"] == []

    # 8) corte de 14 palavras, normalizacao de tipo, tipo invalido
    p8 = nova(base, "p8")
    cod, _, err = run(p8, "IDEIA", " ".join(f"w{i}" for i in range(20)))
    assert cod == 0 and "AVISO" in err
    assert estado(p8)["cartoes"][0]["texto"] == " ".join(f"w{i}" for i in range(14)) + "…"
    assert run(p8, "IDEIA", " ".join(f"z{i}" for i in range(14)))[0] == 0
    assert not estado(p8)["cartoes"][-1]["texto"].endswith("…")  # 14 exatas: sem corte
    for entrada, canon in (("NUMERO", "NÚMERO"), ("atencao", "ATENÇÃO"), ("Acao", "AÇÃO"), ("ação", "AÇÃO"), ("decidido", "DECIDIDO")):
        assert run(p8, entrada, "texto de " + entrada)[0] == 0
        assert estado(p8)["cartoes"][-1]["tipo"] == canon, entrada
    n = len(estado(p8)["cartoes"])
    cod, _, err = run(p8, "FOO", "texto")
    assert cod == 2 and "tipo invalido" in err and len(estado(p8)["cartoes"]) == n
    c = estado(p8)["cartoes"][0]
    assert set(c) == {"id", "hora", "tipo", "texto", "fonte"} and c["fonte"] == "" and c["hora"] == T0.astimezone().strftime("%H:%M")

    # 9) gravacao atomica: PermissionError tolerado, falha permanente sem .tmp e sem corromper
    p9 = nova(base, "p9")
    assert run(p9, "PERGUNTE", "primeira")[0] == 0
    real = os.replace
    chamadas = []

    def replace_instavel(a, b):
        chamadas.append(1)
        if len(chamadas) <= 2:
            raise PermissionError("simulado")
        real(a, b)

    cartao.os.replace = replace_instavel
    try:
        assert run(p9, "PERGUNTE", "segunda")[0] == 0 and len(chamadas) == 3
    finally:
        cartao.os.replace = real
    assert [c["texto"] for c in estado(p9)["cartoes"]] == ["primeira", "segunda"]
    with open(os.path.join(p9, "cartoes.json"), "rb") as f:
        intacto = f.read()

    def replace_morto(a, b):
        raise PermissionError("simulado")

    cartao.os.replace = replace_morto
    try:
        try:
            run(p9, "PERGUNTE", "terceira")
            assert False, "devia relancar PermissionError"
        except PermissionError:
            pass
    finally:
        cartao.os.replace = real
    assert not [x for x in os.listdir(p9) if x.endswith(".tmp")]
    with open(os.path.join(p9, "cartoes.json"), "rb") as f:
        assert f.read() == intacto
    try:  # falha ao serializar: arquivo anterior intacto, sem .tmp
        cartao.gravar(os.path.join(p9, "cartoes.json"), {"cartoes": [object()]}, T0)
        assert False, "devia falhar ao serializar"
    except TypeError:
        pass
    assert not [x for x in os.listdir(p9) if x.endswith(".tmp")]
    with open(os.path.join(p9, "cartoes.json"), "rb") as f:
        assert f.read() == intacto
    for p in usadas:  # sobram so cartoes.json e index.html
        assert sorted(os.listdir(p)) == ["cartoes.json", "index.html"], (p, os.listdir(p))

# 10) higiene dos 3 arquivos (padroes montados por concatenacao para nao casar com este arquivo)
proibidos = [chr(0x2013), chr(0x2014)]
for arq in (CARTAO, PAINEL, os.path.join(AQUI, "checar-cartao.py")):
    with open(arq, encoding="utf-8") as f:
        txt = f.read()
    for p in proibidos:
        assert p not in txt, (arq, repr(p))
    assert not re.search("(?<![A-Za-z])" + "C" + ":", txt), arq  # letra de disco C seguida de dois-pontos
assert not os.path.exists(os.path.join(SCRIPTS, "__pycache__"))
print("ok")
