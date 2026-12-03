"""Check do soprar.py. Rodar: python -I skills/copiloto-reuniao/teste/checar-soprar.py
Sem som, sem rede e sem Piper real por padrao; tudo em pasta temporaria; nada e escrito no repo.
Termina com 'ok' (codigo 0) ou AssertionError.
Opcional, so no Windows, TOCA uma frase nos alto-falantes por alguns segundos e usa a Groq:
  python -I checar-soprar.py --real [--env ARQUIVO]
Pede PIPER_PYTHON e PIPER_MODELO no ambiente e chave em GROQ_API_KEY ou no --env; sem algum deles, pula.
Depende do ouvir-audio com o descarte da voz soprada (soprados.txt); sem ele o --real diz NAO VERIFICADO.
O --real exige SILENCIO: nenhum outro audio tocando (outra sessao, video, reuniao) nem fala perto do microfone,
porque o ouvinte grava a saida do sistema e a fala alheia entra na transcricao. Roda UMA vez, sem repeticao.
A prova (ii) (contador de descarte >= 1) e INTERMITENTE: o descarte do ouvir-audio e heuristico (o Whisper ouve a
voz do Piper com palavras trocadas e a frase pode escapar do casamento). Falhou? o --real termina com erro e nao
imprime 'real: ok'; nao ha nova tentativa para esconder isso."""
import atexit
import contextlib
import importlib.util
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(AQUI)
SOPRAR = os.path.join(PLUGIN, "scripts", "soprar.py")
OUVIR = os.path.join(PLUGIN, "scripts", "ouvir-audio.py")
spec = importlib.util.spec_from_file_location("soprar", SOPRAR)
soprar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(soprar)

FAKE = "gs" + "k_" + "FALSA" * 6  # montada aos pedacos: o arquivo nao carrega nada com cara de chave
RAIZ = tempfile.mkdtemp(prefix="checar-soprar-")
atexit.register(shutil.rmtree, RAIZ, ignore_errors=True)  # limpa mesmo se uma assercao falhar
TEXTO = "frase de teste para o fone"

# Piper falso: pacote piper/__main__.py achado via PYTHONPATH. Guarda stdin, argv e a chave que viu no ambiente.
PIPER_FALSO = '''import os, sys, time
d = os.environ["PIPER_FALSO_DIR"]
if os.environ.get("PIPER_FALSO_FALHA"):
    sys.stderr.write("modelo corrompido\\n")
    sys.exit(3)
with open(os.path.join(d, "stdin.txt"), "wb") as f:
    f.write(sys.stdin.buffer.read())
with open(os.path.join(d, "argv.txt"), "w", encoding="utf-8") as f:
    f.write("\\n".join(sys.argv))
with open(os.path.join(d, "env.txt"), "w", encoding="utf-8") as f:
    f.write(os.environ.get("GROQ_API_KEY", "") + os.environ.get("OUTRO_SEGREDO", ""))
with open(os.path.join(d, "cwd.txt"), "w", encoding="utf-8") as f:
    f.write(os.getcwd())
if os.environ.get("PIPER_FALSO_TRAVA"):
    time.sleep(30)
sys.stdout.buffer.write(b"\\x01\\x00" * 2048)
sys.stdout.buffer.flush()
time.sleep(1)
sys.stdout.buffer.write(b"\\x02\\x00" * 2048)
sys.stdout.buffer.flush()
'''
FALSO_DIR = os.path.join(RAIZ, "falso")
os.makedirs(os.path.join(FALSO_DIR, "pacote", "piper"))
with open(os.path.join(FALSO_DIR, "pacote", "piper", "__main__.py"), "w", encoding="utf-8") as fh:
    fh.write(PIPER_FALSO)
os.environ["PYTHONPATH"] = os.path.join(FALSO_DIR, "pacote")
os.environ["PIPER_FALSO_DIR"] = FALSO_DIR
MODELO = os.path.join(RAIZ, "modelo.onnx")
with open(MODELO, "wb") as fh:
    fh.write(b"x")


class Saida:
    def __init__(self, name):
        self.name = name


ORIGINAIS = (soprar.listar_saidas, soprar.tocar)  # o --real usa as de verdade
FONE, CAIXA = Saida("Fone de ouvido (Teste)"), Saida("Alto-falantes (Teste)")
soprar.listar_saidas = lambda: [(FONE, False), (CAIXA, True)]


SAIDAS = []  # tudo que as chamadas imprimiram: varrido atras da chave falsa no fim


def pasta_nova(nome):
    p = os.path.join(RAIZ, nome)
    os.makedirs(p)
    return p


def base(pasta, *extra):
    """O ultimo item de extra e o texto: o '--' antes dele e obrigatorio no soprar.py."""
    if "--" not in extra:
        extra = (*extra[:-1], "--", extra[-1])
    return ["--pasta", pasta, "--piper-python", sys.executable, "--modelo", MODELO, *extra]


def chamar(args):
    """main em processo; devolve (codigo, stdout, stderr)."""
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
        try:
            cod = soprar.main(args)
        except SystemExit as x:  # erro de argparse
            cod = x.code
    SAIDAS.extend([o.getvalue(), e.getvalue()])
    return cod, o.getvalue(), e.getvalue()


def ler_linhas(pasta):
    with open(os.path.join(pasta, "soprados.txt"), encoding="utf-8") as fh:
        return fh.read().splitlines()


def sem_som(saida, blocos, taxa, volume):
    list(blocos)


# ---- a) sem --dispositivo: erro, nada gravado (processo de verdade, python -I)
def rodar(args, cwd=None):
    env = {k: v for k, v in os.environ.items() if k != "GROQ_API_KEY"}
    p = subprocess.run([sys.executable, "-I", SOPRAR, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, cwd=cwd, timeout=60)
    SAIDAS.append(p.stdout + p.stderr)
    return p.returncode, p.stdout + p.stderr


vazio = pasta_nova("vazio")
cod, s = rodar(["--pasta", vazio, "--piper-python", sys.executable, "--modelo", MODELO, "--", TEXTO], cwd=vazio)
assert cod == 2 and "--dispositivo" in s and "Traceback" not in s, (cod, s)
assert os.listdir(vazio) == [], os.listdir(vazio)

# ---- c) --pasta ausente e --pasta dentro do plugin (processo de verdade)
cod, s = rodar(["--dispositivo", "fone", "--piper-python", sys.executable, "--modelo", MODELO, "--", TEXTO])
assert cod == 2 and "--pasta" in s and "Traceback" not in s, (cod, s)
nao_criar = os.path.join(PLUGIN, "nao-criar")
for pasta in (PLUGIN, nao_criar):
    cod, s = rodar(base(pasta, "--dispositivo", "fone", TEXTO))
    assert cod == 2 and "plugin" in s, (pasta, cod, s)
assert not os.path.exists(nao_criar) and not os.path.exists(os.path.join(PLUGIN, "soprados.txt"))

# ---- b) alto-falante, ambiguo, inexistente, --listar
soprar.tocar = sem_som
p = pasta_nova("b1")
cod, o, e = chamar(base(p, "--dispositivo", "alto-falantes", TEXTO))
assert cod == 2 and "--sei-que-e-fone" in e and not os.path.exists(os.path.join(p, "soprados.txt")), (cod, e)
cod, o, e = chamar(base(p, "--dispositivo", "alto-falantes", "--sei-que-e-fone", TEXTO))
assert cod == 0 and "soprado em: " + CAIXA.name in o, (cod, o, e)
p = pasta_nova("b2")
cod, o, e = chamar(base(p, "--dispositivo", "teste", TEXTO))  # acha as duas: nunca adivinha
assert cod == 2 and FONE.name in e and CAIXA.name in e and not os.path.exists(os.path.join(p, "soprados.txt")), e
cod, o, e = chamar(base(p, "--dispositivo", "bluetooth", TEXTO))
assert cod == 2 and FONE.name in e and not os.path.exists(os.path.join(p, "soprados.txt")), e
# abreviacao de opcao nao libera alto-falante: '--sei' nao vale como --sei-que-e-fone
p = pasta_nova("b3")
cod, o, e = chamar(base(p, "--dispositivo", "alto-falantes", "--sei", TEXTO))
assert cod == 2 and not os.path.exists(os.path.join(p, "soprados.txt")), (cod, e)
# texto com cara de opcao, depois de '--', e so texto: segue a recusa de alto-falante
cod, o, e = chamar(base(p, "--dispositivo", "alto-falantes", "--", "--sei-que-e-fone"))
assert cod == 2 and "alto-falante" in e and not os.path.exists(os.path.join(p, "soprados.txt")), (cod, e)
# sem o '--', fala com cara de opcao libera o alto-falante: o texto exige '--' e nada e gravado
p = pasta_nova("b4")
args = ["--pasta", p, "--piper-python", sys.executable, "--modelo", MODELO, "--dispositivo", "alto-falantes"]
for sem in (["--sei-que-e-fone", "oi"], ["oi", "--sei-que-e-fone"], ["oi"]):
    cod, o, e = chamar(args + sem)
    assert cod == 2 and "'--'" in e and "Traceback" not in e and not os.path.exists(os.path.join(p, "soprados.txt")),         (sem, cod, e)
# --velocidade fora de 0.5..2.0 e erro (inf, 0, 1e9)
for v in ("inf", "0", "1e9", "nan"):
    cod, o, e = chamar(base(p, "--dispositivo", "fone", "--velocidade", v, TEXTO))
    assert cod == 2 and "--velocidade" in e and not os.path.exists(os.path.join(p, "soprados.txt")), (v, cod, e)
# saidas que costumam ser caixa ou tela tambem pedem a flag
for nome in ("Realtek Digital Output", "NVIDIA HDMI Audio", "Monitor Dell"):
    assert soprar.eh_alto_falante(nome), nome
assert not soprar.eh_alto_falante("Fone de ouvido (Teste)")
cod, o, e = chamar(["--listar"])
assert cod == 0 and o.splitlines() == ["  " + FONE.name, "* " + CAIXA.name], o
usadas = []
soprar.tocar = lambda saida, blocos, taxa, volume: (usadas.append((saida, taxa, volume)), list(blocos))
cod, o, e = chamar(base(p, "--dispositivo", "FONE", TEXTO))  # parte sem acento e sem caixa
assert cod == 0 and usadas[0][0] is FONE and usadas[0][1] == 22050 and usadas[0][2] == 0.6, usadas
cod, o, e = chamar(base(p, "--dispositivo", "fone", "--volume", "7", TEXTO))
assert usadas[1][2] == 1.0  # volume limitado a 0..1

# ---- d) registra antes de tocar, uma linha por chamada (acrescimo, nao sobrescrita)
p = pasta_nova("d")
vistas = []


def tocar_confere(saida, blocos, taxa, volume):
    linhas = ler_linhas(p)  # a linha ja tem de estar no disco quando o som comeca
    vistas.append(len(linhas))
    epoch, _, texto = linhas[-1].partition("|")
    assert abs(float(epoch) - time.time()) < 60 and re.fullmatch(r"\d+\.\d{3}", epoch), linhas
    assert texto == TEXTO, linhas
    list(blocos)


soprar.tocar = tocar_confere
for _ in range(2):
    cod, o, e = chamar(base(p, "--dispositivo", "fone", TEXTO))
    assert cod == 0, (o, e)
assert len(ler_linhas(p)) == 2 and vistas == [1, 2], vistas
assert TEXTO not in o  # stdout so diz onde soprou

# ---- e) corta em 14 palavras; quebra de linha e '|' viram uma linha so
soprar.tocar = sem_som
p = pasta_nova("e1")
vinte = " ".join(f"p{i}" for i in range(1, 21))
cod, o, e = chamar(base(p, "--dispositivo", "fone", vinte))
assert cod == 0 and "AVISO" in e, (o, e)
assert ler_linhas(p)[0].partition("|")[2].split() == vinte.split()[:14]
with open(os.path.join(FALSO_DIR, "stdin.txt"), encoding="utf-8") as fh:
    assert fh.read().split() == vinte.split()[:14]  # o Piper recebeu o texto ja cortado
p = pasta_nova("e2")
cod, o, e = chamar(base(p, "--dispositivo", "fone", "alfa beta\ngama | delta"))
linhas = ler_linhas(p)
assert cod == 0 and len(linhas) == 1, linhas
epoch, _, texto = linhas[0].partition("|")  # a PRIMEIRA '|' separa o epoch
assert float(epoch) > 0 and texto == "alfa beta gama | delta", linhas

# ---- f) Piper falso por subprocess de verdade: texto so no stdin, primeiro bloco antes do fim
os.environ["GROQ_API_KEY"] = FAKE
os.environ["OUTRO_SEGREDO"] = FAKE  # outra variavel qualquer: tambem nao chega ao filho
t0 = time.monotonic()
g = soprar.gerar(sys.executable, MODELO, TEXTO, 1.0)
primeiro = next(g)
t1 = time.monotonic() - t0
resto = list(g)
total = time.monotonic() - t0
assert len(primeiro) == 4096 and len(resto) >= 1 and sum(map(len, resto)) == 4096, (len(primeiro), len(resto))
assert t1 < total - 0.5, (t1, total)  # o 1o bloco saiu antes de o Piper terminar
with open(os.path.join(FALSO_DIR, "stdin.txt"), encoding="utf-8") as fh:
    assert fh.read() == TEXTO + "\n"
with open(os.path.join(FALSO_DIR, "argv.txt"), encoding="utf-8") as fh:
    argv_filho = fh.read()
assert TEXTO not in argv_filho and "--output-raw" in argv_filho and "--length-scale" in argv_filho, argv_filho
with open(os.path.join(FALSO_DIR, "env.txt"), encoding="utf-8") as fh:
    assert fh.read() == ""  # o filho nao recebe a chave nem outra variavel fora da lista
with open(os.path.join(FALSO_DIR, "cwd.txt"), encoding="utf-8") as fh:
    cwd_filho = fh.read()
assert not cwd_filho.startswith(os.getcwd()) and os.path.basename(cwd_filho).startswith("soprar-"), cwd_filho
assert not os.path.exists(cwd_filho)  # a pasta neutra some depois
# codigo plantado na pasta atual nao roda no filho: piper/__main__.py aqui criaria PLANTADO
planta = pasta_nova("planta")
os.makedirs(os.path.join(planta, "piper"))
with open(os.path.join(planta, "piper", "__main__.py"), "w", encoding="utf-8") as fh:
    fh.write("open('PLANTADO', 'w').close()\n")
antes = os.getcwd()
os.chdir(planta)
try:
    cod, o, e = chamar(base(pasta_nova("f0"), "--dispositivo", "fone", TEXTO))
finally:
    os.chdir(antes)
assert cod == 0 and not os.path.exists(os.path.join(planta, "PLANTADO")), (cod, e)
# --pasta que e um arquivo: erro claro, sem traceback
arq = os.path.join(RAIZ, "arquivo.txt")
with open(arq, "w") as fh:
    fh.write("x")
cod, o, e = chamar(base(arq, "--dispositivo", "fone", TEXTO))
assert cod == 2 and "soprados.txt" in e and "Traceback" not in e, (cod, e)
# Piper que trava sem emitir audio: morto no tempo limite, erro claro
os.environ["PIPER_FALSO_TRAVA"] = "1"
soprar.TEMPO_PRIMEIRO_BLOCO = 2.0
t0 = time.monotonic()
cod, o, e = chamar(base(pasta_nova("trava"), "--dispositivo", "fone", TEXTO))
del os.environ["PIPER_FALSO_TRAVA"]
soprar.TEMPO_PRIMEIRO_BLOCO = 30.0
assert cod == 2 and "Piper" in e and time.monotonic() - t0 < 15, (cod, e, time.monotonic() - t0)
p = pasta_nova("f")
cod, o, e = chamar(["--pasta", p, "--dispositivo", "fone", "--piper-python", os.path.join(RAIZ, "nao-existe.exe"),
                    "--modelo", MODELO, "--", TEXTO])
assert cod == 2 and "--piper-python" in e and "Traceback" not in e, e
cod, o, e = chamar(["--pasta", p, "--dispositivo", "fone", "--piper-python", sys.executable,
                    "--modelo", os.path.join(RAIZ, "nao-existe.onnx"), "--", TEXTO])
assert cod == 2 and "--modelo" in e and "Traceback" not in e, e
assert not os.path.exists(os.path.join(p, "soprados.txt"))
os.environ["PIPER_FALSO_FALHA"] = "1"  # Piper que falha: erro claro, so a cauda do stderr dele, sem o texto
cod, o, e = chamar(base(p, "--dispositivo", "fone", TEXTO))
del os.environ["PIPER_FALSO_FALHA"]
assert cod == 2 and "modelo corrompido" in e and "Traceback" not in e and TEXTO not in e, e
assert len(ler_linhas(p)) == 1  # a linha fica (inofensivo)

# o PYTHONPATH e o PIPER_FALSO_DIR do Piper falso nao podem vazar para o --real (o Piper de verdade os herdaria)
del os.environ["PYTHONPATH"], os.environ["PIPER_FALSO_DIR"]

# ---- g) chave e importacao do Piper; varredura de repo publico
for s in SAIDAS:  # todas as chamadas, nao so a ultima
    assert FAKE not in s
del os.environ["GROQ_API_KEY"], os.environ["OUTRO_SEGREDO"]
with open(SOPRAR, encoding="utf-8") as fh:
    fonte = fh.read()
assert not re.search(r"\b(?:import|from)\s+piper\b", fonte), "o Piper (GPL) so roda como processo"
assert "shell=True" not in fonte
proibidos = [chr(0x2014), chr(0x2013), "C" + r":[\\/]Users", "/ho" + "me/", "gs" + r"k_[A-Za-z0-9]{10,}"]
proibidos += ["cl" + "aude", "gem" + "ini", "g" + "pt", "op" + "us", "son" + "net", "hai" + "ku", "anthr" + "opic",
              "open" + "ai"]
for caminho in (SOPRAR, os.path.abspath(__file__)):
    with open(caminho, encoding="utf-8") as fh:
        texto = fh.read()
    for p in proibidos:
        assert not re.search(p, texto, re.I), (os.path.basename(caminho), "padrao proibido")
    assert not [c for c in texto if ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF], "emoji"


# ---- PARTE 2: --real (opcional)
def contador(saida):
    """Contador de voz do agente descartada, na linha 'parado' do ouvir-audio. None se nao houver."""
    for linha in saida.splitlines():
        if linha.startswith("parado"):
            m = re.search(r"(\d+)\D{0,40}descart", linha, re.I) or re.search(r"descart\w*\D{0,40}?(\d+)", linha, re.I)
            if m:
                return int(m.group(1))
    return None


VOLUME_REAL = 1.0  # 0.6 (padrao do soprar) sai baixo demais para o loopback do ouvinte entender a frase


def real(env_arq):
    piper, modelo = os.environ.get("PIPER_PYTHON"), os.environ.get("PIPER_MODELO")
    if not (piper and modelo):
        print("real pulado: faltam PIPER_PYTHON e PIPER_MODELO")
        return
    if os.name != "nt":
        print("real pulado: so no Windows")
        return
    espec = importlib.util.spec_from_file_location("ouvir_audio", OUVIR)
    ouvir = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(ouvir)
    chave = ouvir.ler_chave(env_arq) if env_arq else os.environ.get("GROQ_API_KEY", "").strip()
    if not chave:
        print("real pulado: sem chave (GROQ_API_KEY ou --env)")
        return
    soprar.listar_saidas, soprar.tocar = ORIGINAIS
    import soundcard as sc  # so aqui: o check sem --real nao precisa de placa
    try:
        alvo = sc.default_speaker()
    except Exception:
        print("real pulado: sem saida de audio")
        return
    with open(OUVIR, encoding="utf-8") as fh:
        v2 = "soprados" in fh.read()
    frase = "a entrega do pedido fica pronta na quinta de manha para o cliente"
    esperadas = ouvir.normalizar(frase).split()
    print("AVISO: a frase vai sair AUDIVEL nos alto-falantes por alguns segundos (duas vezes)")

    def fluxo(nome, soprar_fn):
        pasta = pasta_nova(nome)
        args = [sys.executable, "-I", OUVIR, "--pasta", pasta, "--so-outros", "--minutos", "0.5"]
        args += ["--env", env_arq] if env_arq else []
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                             errors="replace")
        saida, pronto = [], threading.Event()

        def ler(f):
            for linha in f:
                saida.append(linha)
                if "ouvindo" in linha:
                    pronto.set()

        leitores = [threading.Thread(target=ler, args=(x,), daemon=True) for x in (p.stdout, p.stderr)]
        for t in leitores:
            t.start()
        try:
            assert pronto.wait(30), "o ouvinte nao ficou pronto"
            time.sleep(1.5)
            soprar_fn(pasta)
            cod = p.wait(timeout=90)
        finally:
            if p.poll() is None:
                p.kill()
        for t in leitores:
            t.join(5)
        texto = "".join(saida)
        assert cod == 0, ("codigo", cod, texto[-300:].replace(chave, "***"))
        linhas = []
        arq = os.path.join(pasta, "transcricao-bruta.txt")
        if os.path.exists(arq):
            with open(arq, encoding="utf-8") as fh:
                linhas = fh.read().splitlines()
        outros = [x for x in linhas if re.match(r"\d\d:\d\d Outros: ", x)]
        ouvidas = set(ouvir.normalizar(" ".join(outros)).split())
        frac = sum(1 for w in esperadas if w in ouvidas) / len(esperadas)
        assert chave not in texto and not any(chave in x for x in linhas), "a chave apareceu"
        return pasta, outros, frac, contador(texto)

    def teste(pasta):
        cod = soprar.main(["--pasta", pasta, "--dispositivo", alvo.name, "--sei-que-e-fone",
                           "--piper-python", piper, "--modelo", modelo, "--volume", str(VOLUME_REAL), "--", frase])
        assert cod == 0, cod

    def controle(pasta):
        soprar.falar(alvo, piper, modelo, frase, 1.0, VOLUME_REAL)  # sem registrar nada

    pa, outros_a, frac_a, cont_a = fluxo("real-a", teste)
    print("fluxo teste, linhas Outros:", *outros_a, sep="\n  ")
    print("  fracao da frase:", round(frac_a, 2), "| contador:", cont_a)
    assert len(ler_linhas(pa)) == 1, "soprados.txt do fluxo teste deve ter 1 linha"
    pb, outros_b, frac_b, cont_b = fluxo("real-b", controle)
    print("controle, linhas Outros:", *outros_b, sep="\n  ")
    print("  fracao da frase:", round(frac_b, 2), "| contador:", cont_b)
    assert not os.path.exists(os.path.join(pb, "soprados.txt")), "o controle nao registra"
    assert frac_b >= 0.8 and not cont_b, ("controle", frac_b, cont_b)  # a voz do Piper e entendida
    if not v2:
        print("NAO VERIFICADO: o ouvir-audio ainda nao le soprados.txt; provas (i) e (ii) pendentes")
        return
    assert frac_a < 0.5, ("a voz soprada ainda entrou na transcricao", frac_a, outros_a)
    assert cont_a is not None and cont_a >= 1, ("contador de descarte ausente ou zero", cont_a)
    print("real: ok (uma execucao; a prova (ii) e intermitente)")


if "--real" in sys.argv:
    i = sys.argv.index("--env") if "--env" in sys.argv else -1
    real(sys.argv[i + 1] if i >= 0 else None)

print("ok")
