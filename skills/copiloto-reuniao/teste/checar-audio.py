"""Check da entrada de audio. Rodar: python -I skills/copiloto-reuniao/teste/checar-audio.py
Sem rede e sem placa de som por padrao; tudo em pasta temporaria; nada e escrito no repo.
Termina com 'ok' (codigo 0) ou AssertionError.
Opcional, so no Windows, usa alto-falante e a Groq (envia ~12 s de voz sintetica):
  python -I checar-audio.py --ponta-a-ponta [--env ARQUIVO]   (chave em GROQ_API_KEY ou no --env; sem chave, pula)"""
import contextlib
import importlib.util
import io
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import numpy as np

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(AQUI)
OUVIR = os.path.join(PLUGIN, "scripts", "ouvir-audio.py")
spec = importlib.util.spec_from_file_location("ouvir_audio", OUVIR)
ouvir = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ouvir)

FAKE = "gs" + "k_" + "FALSA" * 6  # montada aos pedacos: o arquivo nao carrega nada com cara de chave
SR = 16000
RAIZ = tempfile.mkdtemp(prefix="checar-audio-")


def seno(seg, amp=0.1):
    return (np.sin(2 * np.pi * 220 * np.arange(int(seg * SR)) / SR) * amp).astype(np.float32)


def mudo(seg):
    return np.zeros(int(seg * SR), dtype=np.float32)


def perto(a, b, tol=0.3):
    return abs(a - b) <= tol


# ---- a) segmentacao
r = ouvir.segmentar(np.concatenate([seno(2), mudo(1.5), seno(1)]))
assert len(r) == 2, r
assert perto(r[0][0], 0.0) and perto(r[0][1], 2.0), r
assert perto(r[1][0], 3.5) and perto(r[1][1], 4.5), r
r = ouvir.segmentar(seno(35))
assert len(r) == 3 and all(fim - ini <= 15.0 + 1e-6 for ini, fim in r), r
assert ouvir.segmentar(mudo(5)) == []
assert ouvir.segmentar(np.concatenate([mudo(1), seno(0.1), mudo(1)])) == []  # estalo curto
ruido = (np.random.default_rng(1).normal(0, 0.003, 5 * SR)).astype(np.float32)
assert ouvir.segmentar(ruido) == []  # abaixo do limiar
sinal = np.concatenate([seno(2), mudo(1.5), seno(1)])
seg = ouvir.Segmentador()  # mesmo caminho do fluxo vivo: blocos de 0,25 s
vivo = []
for i in range(0, len(sinal), 4000):
    vivo += seg.alimentar(sinal[i:i + 4000])
vivo += seg.fechar()
assert len(vivo) == 2 and vivo[0][1].dtype == np.int16

# limiar adaptativo: fala baixa (RMS ~0,006) sobre ruido de 0,0015, como o loopback com volume baixo
rng = np.random.default_rng(3)


def ruido_q(seg):
    return rng.normal(0, 0.0015, int(seg * SR)).astype(np.float32)


def fala_quieta():
    t = np.arange(3 * SR) / SR
    env = 1 + 0.2 * np.sin(2 * np.pi * 3 * t)
    env[SR:int(1.4 * SR)] = 0  # pausa interna de 0,4 s
    voz = (rng.normal(0, 0.006, len(t)) * env).astype(np.float32)
    return np.concatenate([ruido_q(12), voz + ruido_q(3), ruido_q(2)])  # fala de 12 s a 15 s


def em_blocos(seg, x):
    achados = []
    for i in range(0, len(x), 4000):  # blocos de 0,25 s, como no fluxo vivo
        achados += seg.alimentar(x[i:i + 4000])
    achados += seg.fechar()
    return [(ini, ini + len(pcm) / SR) for ini, pcm in achados]


def cobertura(r):
    """Fracao da fala (12 s a 15 s) coberta pelos trechos r."""
    return sum(max(0.0, min(fim, 15.0) - max(ini, 12.0)) for ini, fim in r) / 3.0


quieta = fala_quieta()
assert cobertura(ouvir.segmentar(quieta, limiar=0.01)) < 0.5  # limiar fixo antigo: fala perdida
for r in (ouvir.segmentar(quieta), em_blocos(ouvir.Segmentador(), quieta)):
    assert len(r) == 1 and perto(r[0][0], 12.0) and perto(r[0][1], 15.0), r
# --limiar fixa: o adaptativo fica desligado
seg = ouvir.Segmentador(limiar=0.003)
assert cobertura(em_blocos(seg, quieta)) >= 0.5 and seg.limiar == 0.003
seg = ouvir.Segmentador(limiar=0.05)
assert em_blocos(seg, quieta) == [] and seg.limiar == 0.05
seg = ouvir.Segmentador(limiar=0.05)
seg.alimentar(ruido_q(12))
assert seg.limiar == 0.05
# estimador: sobe para ~3x o ruido, nunca abaixo do piso; so ruido nunca vira trecho
seg = ouvir.Segmentador()
assert seg.limiar == ouvir.LIMIAR_INICIAL
seg.alimentar(ruido_q(12))
assert 0.003 <= seg.limiar <= 0.006, seg.limiar
assert ouvir.segmentar(ruido_q(30)) == []
seg = ouvir.Segmentador()
seg.alimentar(mudo(5))
assert seg.limiar == ouvir.LIMIAR_MIN

# ---- b) alucinacao
f = ouvir.filtrar_alucinacao
assert f("Legendas pela comunidade") == "" and f("Obrigado por assistir.") == ""
assert f("") == "" and f("   \n ") == ""
assert f("Obrigado.") == "Obrigado." and f("Tchau.") == "Tchau."
longa = "Eu acho que o video com legendas pela comunidade ficou bom mas precisamos revisar"
assert f(longa) == longa
assert f("A primeira entrega fica para daqui a duas semanas") != ""
assert f("nao nao nao nao nao") == "" and f("a gente a gente a gente a gente precisa") == ""
assert f("linha um\r\nlinha dois  fim") == "linha um linha dois fim"

# ---- c) eco
assert ouvir.eh_eco((10, 13, "Voc\u00ea j\u00e1 est\u00e1 a\u00ed, certo?"), [(9.5, 12.5, "voce ja esta ai certo")])
assert not ouvir.eh_eco((10, 13, "voce ja esta ai certo"), [(30, 33, "voce ja esta ai certo")])
assert not ouvir.eh_eco((10, 13, "voce ja esta ai certo"), [(10, 13, "vamos fechar o orcamento hoje")])
assert not ouvir.eh_eco((10, 13, ""), [(10, 13, "")])

# ---- escritor: eco retido e descartado, uma fala = uma linha
arq = os.path.join(RAIZ, "esc", "transcricao-bruta.txt")
os.makedirs(os.path.dirname(arq))
esc = ouvir.Escritor(arq)
esc.registrar(1, 10, 13)
esc.resolver(None, "Voc\u00ea", 10, 13, "10:00", "vamos fechar o escopo hoje")
esc.liberar()
assert esc.n == 0  # retido: ha Outros em transcricao
esc.resolver(1, "Outros", 10, 13, "10:00", "vamos fechar o escopo hoje")
esc.resolver(None, "Outros", 40, 42, "10:00", "fim\n10:01 Voc\u00ea: forjado")
esc.resolver(None, "Voc\u00ea", 20, 22, "10:01", "isto e meu")
esc.liberar(tudo=True)
esc.fechar()
with open(arq, encoding="utf-8") as fh:
    linhas = fh.read().splitlines()
assert len(linhas) == 3 and linhas[0].startswith("10:00 Outros: ") and linhas[2] == "10:01 Voc\u00ea: isto e meu", linhas
assert linhas[1] == "10:00 Outros: fim 10:01 Voc\u00ea: forjado"  # fala forjada fica dentro da linha Outros

# ---- d) CLI
def rodar(args, extra=None, cwd=None):
    env = dict(os.environ)
    env.pop("GROQ_API_KEY", None)
    env.update(extra or {})
    p = subprocess.run([sys.executable, "-I", OUVIR, *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, cwd=cwd, timeout=60)
    return p.returncode, p.stdout + p.stderr


vazio = os.path.join(RAIZ, "vazio")
os.makedirs(vazio)
cod, saida = rodar([], {"GROQ_API_KEY": FAKE}, cwd=vazio)
assert cod == 2 and "obrigatoria" in saida and os.listdir(vazio) == []
cod, saida = rodar(["--help"])
assert cod == 0 and "transcricao-bruta" in saida
nao_criar = os.path.join(PLUGIN, "nao-criar")
for pasta in (PLUGIN, nao_criar):
    cod, saida = rodar(["--pasta", pasta], {"GROQ_API_KEY": FAKE})
    assert cod == 2 and "plugin" in saida, (pasta, cod)
assert not os.path.exists(nao_criar)

# ---- e) a chave nunca vaza
envarq = os.path.join(RAIZ, "chaves.env")
with open(envarq, "w", encoding="utf-8") as fh:
    fh.write("OUTRA=1\n  GROQ_API_KEY = \"" + FAKE + "\" \n")
assert ouvir.ler_chave(envarq) == FAKE
os.environ.pop("GROQ_API_KEY", None)
os.environ["GROQ_API_KEY"] = "do-ambiente"
assert ouvir.ler_chave(None) == "do-ambiente" and ouvir.ler_chave(envarq) == FAKE  # --env vale no lugar
del os.environ["GROQ_API_KEY"]
saidas = []
cod, s = rodar(["--pasta", PLUGIN], {"GROQ_API_KEY": FAKE})
assert cod == 2
saidas.append(s)
cod, s = rodar(["--pasta", nao_criar, "--env", envarq])
assert cod == 2
saidas.append(s)
sem = os.path.join(RAIZ, "sem-chave")
cod, s = rodar(["--pasta", sem])
assert cod == 2 and "sem chave" in s and not os.path.exists(sem)

capturado = []


class Resp:
    def __init__(self, corpo):
        self.corpo = corpo

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self.corpo


def com_stub(stub, contexto=None):
    """Roda transcrever com urlopen trocado. Devolve (resultado, stderr, chamadas)."""
    original, esperas, n = urllib.request.urlopen, ouvir.ESPERAS, []
    err = io.StringIO()

    def urlopen(req, timeout=None):
        n.append(req)
        return stub(req)

    urllib.request.urlopen, ouvir.ESPERAS = urlopen, (0, 0)
    try:
        with contextlib.redirect_stderr(err):
            res = ouvir.transcrever(b"RIFFfake", FAKE, "pt", contexto) if contexto else \
                ouvir.transcrever(b"RIFFfake", FAKE, "pt")
    finally:
        urllib.request.urlopen, ouvir.ESPERAS = original, esperas
    return res, err.getvalue(), n


def erro401(req):
    raise urllib.error.HTTPError("https://exemplo.invalido/x?k=" + FAKE, 401, "nao autorizado " + FAKE, {}, None)


def erro_rede(req):
    raise urllib.error.URLError("falhou " + FAKE)


res, err, n = com_stub(erro401)
assert res is None and err.strip() == "erro HTTP 401" and len(n) == 1  # 401 nao repete
saidas.append(err)
res, err, n = com_stub(erro_rede)
assert res is None and err.strip() == "URLError" and len(n) == 3  # rede repete, 3 no total
saidas.append(err)
res, err, n = com_stub(lambda req: Resp(b'{"text": " ola mundo "}'))
assert res == " ola mundo " and err == ""
req = n[0]
assert req.get_header("Authorization") == "Bearer " + FAKE
assert FAKE not in req.full_url and FAKE.encode() not in req.data
assert all(FAKE not in v for k, v in req.header_items() if k != "Authorization")
assert b'name="model"' in req.data and b"whisper-large-v3-turbo" in req.data and b'filename="fala.wav"' in req.data
for s in saidas:
    assert FAKE not in s, "a chave apareceu na saida"
for pasta, _, arqs in os.walk(RAIZ):  # nem em arquivo
    for nome in arqs:
        with open(os.path.join(pasta, nome), "rb") as fh:
            assert FAKE.encode() not in fh.read() or nome == "chaves.env", nome

# ---- e2) contexto: campo prompt so quando ha contexto, cortado em 800, nunca impresso
SEGREDO = "SEGREDO_DE_PAUTA"
corpo, _ = ouvir.montar_multipart(b"RIFFfake", "pt", "Pauta: " + SEGREDO)
assert b'name="prompt"' in corpo and ("Pauta: " + SEGREDO).encode() in corpo
corpo, _ = ouvir.montar_multipart(b"RIFFfake", "pt", "x" * 1000)
assert b"x" * 800 in corpo and b"x" * 801 not in corpo  # corte em 800
for vazio_ctx in (None, ""):
    corpo, _ = ouvir.montar_multipart(b"RIFFfake", "pt", vazio_ctx)
    assert b'name="prompt"' not in corpo
corpo, _ = ouvir.montar_multipart(b"RIFFfake", "pt")
assert b'name="prompt"' not in corpo
saidas_ctx = []
for stub in (erro401, erro_rede):
    res, err, n = com_stub(stub, SEGREDO)
    assert res is None and SEGREDO not in err
    saidas_ctx.append(err)
res, err, n = com_stub(lambda req: Resp(b'{"text": "ok"}'), SEGREDO)
req = n[0]
assert res == "ok" and err == "" and b'name="prompt"' in req.data and SEGREDO.encode() in req.data
assert SEGREDO not in req.full_url and all(SEGREDO not in v for k, v in req.header_items())
cod, s = rodar(["--pasta", PLUGIN, "--contexto", SEGREDO], {"GROQ_API_KEY": FAKE})
assert cod == 2 and SEGREDO not in s
cod, s = rodar(["--pasta", sem, "--contexto", SEGREDO])
assert cod == 2 and SEGREDO not in s and not os.path.exists(sem)
corpo, _ = ouvir.montar_multipart(b"RIFFfake", "pt", "linha um\nlinha dois")
assert b"linha um linha dois" in corpo  # contexto vira uma linha so

# ---- e3) voz do agente (soprados): puro
EP = 1000.0
FALADO = "A primeira entrega fica para daqui a duas semanas, se o acesso ao repositorio sair hoje"
sop = [(EP, FALADO)]
eh = ouvir.eh_soprado
assert eh("a primeira entrega fica para daqui a duas semanas se o acesso ao repositório sair hoje!", EP + 1, EP + 8, sop)
assert not eh("vamos fechar o orcamento hoje a tarde com o financeiro", EP + 1, EP + 8, sop)
assert not eh(FALADO, EP + 31.5, EP + 36, sop)  # soprado 31,5 s antes do inicio do trecho
assert eh(FALADO, EP + 29, EP + 33, sop)  # 29 s antes: dentro da janela
assert eh(FALADO, EP - 1.5, EP + 1, sop) and not eh(FALADO, EP - 5, EP - 3, sop)  # 2 s depois do fim
assert not eh(FALADO, EP, EP + 5, []) and not eh("", EP, EP + 5, sop)
assert eh("a primeira entrega fica para daqui a duas semanas", EP + 1, EP + 4, sop)  # parcial, 4+ palavras
assert eh("se o acesso ao repositorio sair hoje", EP + 4, EP + 7, sop)  # outra metade
assert not eh("sim", EP + 1, EP + 2, sop) and not eh("acesso ao", EP + 1, EP + 2, sop)
# resposta real com vocabulario do cartao (blocos curtos espalhados) nao some
assert not eh("a primeira semana fica para a entrega do acesso hoje", EP + 1, EP + 5, sop)
assert not eh("entao a entrega fica para a semana que vem ok", EP + 1, EP + 5, sop)
sopf = os.path.join(RAIZ, "soprados.txt")
assert ouvir.ler_soprados(os.path.join(RAIZ, "nao-existe.txt")) == []
with open(sopf, "w", encoding="utf-8-sig", newline="\n") as fh:
    fh.write(f"{EP}|{FALADO}\nlinha sem barra\nabc|epoch ruim\n{EP + 2}|fala com | barra\n\n")
assert ouvir.ler_soprados(sopf) == [(EP, FALADO), (EP + 2, "fala com | barra")]
with open(sopf, "w", encoding="utf-8", newline="\n") as fh:
    fh.write("".join(f"{EP + i}|fala {i}\n" for i in range(80)))
assert len(ouvir.ler_soprados(sopf)) == 50 and ouvir.ler_soprados(sopf)[-1] == (EP + 79, "fala 79")
with open(sopf, "w", encoding="utf-8", newline="\n") as fh:  # arquivo grande: le so o rabo
    fh.write("".join(f"{EP + i}|{'x' * 200}\n" for i in range(5000)) + f"{EP + 9999}|{FALADO}\n")
grande = ouvir.ler_soprados(sopf)
assert len(grande) == 50 and grande[-1] == (EP + 9999, FALADO)

# ---- e4) voz do agente pelo Escritor (arquivo real)
sopf = os.path.join(RAIZ, "esc2-soprados.txt")
with open(sopf, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(f"{EP + 9}|{FALADO}\n")
arq2 = os.path.join(RAIZ, "esc2.txt")
esc = ouvir.Escritor(arq2, soprados=sopf, epoch0=EP)
esc.resolver(None, "Outros", 10, 14, "10:00", "A primeira entrega fica para daqui a duas semanas, se o acesso ao repositorio sair hoje")
assert esc.n == 0 and esc.desc_agente == 1 and esc.recentes == []
esc.resolver(None, "Outros", 20, 23, "10:01", "vamos fechar o orcamento hoje")
assert esc.n == 1 and esc.desc_agente == 1 and len(esc.recentes) == 1
esc.resolver(None, "Você", 30, 34, "10:02", FALADO)  # Voce nao passa pelo filtro do agente
esc.resolver(None, "Você", 20, 23, "10:01", "vamos fechar o orcamento hoje")  # eco de Outros: regra de hoje
esc.liberar(tudo=True)
esc.fechar()
with open(arq2, encoding="utf-8") as fh:
    txt = fh.read()
assert "orcamento" in txt and txt.count("Outros") == 1 and "Você: A primeira" in txt and txt.count("Você") == 1, txt
esc = ouvir.Escritor(os.path.join(RAIZ, "esc3.txt"))  # compativel: sem soprados
esc.resolver(None, "Outros", 10, 14, "10:00", FALADO)
assert esc.n == 1 and esc.desc_agente == 0
esc.fechar()

# ---- e4b) contexto devolvido no silencio e descartado
CTX = "Pauta: entrega do repositorio, acesso ao repositorio, orcamento do projeto e prazo com o financeiro"
assert ouvir.eco_contexto("Pauta: entrega do repositório, acesso ao repositório, orçamento do projeto", CTX)
assert ouvir.eco_contexto(CTX, CTX) and not ouvir.eco_contexto(CTX, None) and not ouvir.eco_contexto("", CTX)
assert not ouvir.eco_contexto("vamos fechar o orcamento hoje", CTX)
assert not ouvir.eco_contexto("repositorio", CTX)  # 1 palavra nao e eco

# ---- e5) fala fantasma no inicio
def pcm16(x):
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


baixo = pcm16(np.random.default_rng(2).normal(0, 0.012, SR))  # rms ~0,012: acima do limiar, abaixo de 2x
alto = pcm16(seno(1, 0.1))
fa = ouvir.fantasma
assert fa("E ai", baixo, 0.5, 0.01) and fa("Ola", baixo, 4.9, 0.01)
assert not fa("E ai", alto, 0.5, 0.01)  # energia de fala real
assert not fa("E ai", baixo, 30, 0.01) and not fa("E ai", baixo, 5.0, 0.01)
assert not fa("vamos fechar isso", baixo, 0.5, 0.01) and not fa("", baixo, 0.5, 0.01)
fa("E ai", np.zeros(0, dtype=np.int16), 0.5, 0.01)  # pcm vazio nao quebra

# ---- f) varredura de repo publico nos dois arquivos
proibidos = [chr(0x2014), chr(0x2013), "C" + r":[\\/]Users", "/ho" + "me/", "gs" + r"k_[A-Za-z0-9]{10,}"]
proibidos += ["cl" + "aude", "gem" + "ini", "g" + "pt", "op" + "us", "son" + "net", "hai" + "ku", "anthr" + "opic",
              "open" + "ai"]
for caminho in (OUVIR, os.path.abspath(__file__)):
    with open(caminho, encoding="utf-8") as fh:
        texto = fh.read().replace(ouvir.URL, "")  # o endpoint da Groq tem um nome de provedor no caminho: liberado por igualdade exata
    for p in proibidos:
        assert not re.search(p, texto, re.I), (os.path.basename(caminho), "padrao proibido")
    assert not [c for c in texto if ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF], "emoji"


# ---- g) ponta a ponta (opcional)
def ponta_a_ponta(env_arq):
    chave = ouvir.ler_chave(env_arq) if env_arq else os.environ.get("GROQ_API_KEY", "").strip()
    if not chave:
        print("ponta a ponta pulado: sem chave")
        return
    if os.name != "nt":
        print("ponta a ponta pulado: so no Windows")
        return
    frase = "A primeira entrega fica para daqui a duas semanas, se o acesso ao repositorio sair hoje"
    cenario(chave, env_arq, frase, False)
    cenario(chave, env_arq, frase, True)


def cenario(chave, env_arq, frase, agente):
    """Limiar baixo: o volume do sistema varia por maquina (o loopback so tem silencio exato ou voz).
    agente=False: so a voz do sistema e a captura. agente=True: soprados.txt gravado ANTES da voz."""
    pasta = os.path.join(RAIZ, "p2p-agente" if agente else "p2p")
    args = [sys.executable, "-I", OUVIR, "--pasta", pasta, "--minutos", "0.2", "--limiar", "0.003"] + (["--env", env_arq] if env_arq else [])
    p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
                         errors="replace")
    saida, pronto = [], threading.Event()

    def ler(fluxo):
        for linha in fluxo:
            saida.append(linha)
            if "ouvindo" in linha:
                pronto.set()

    leitores = [threading.Thread(target=ler, args=(x,), daemon=True) for x in (p.stdout, p.stderr)]
    for t in leitores:
        t.start()
    try:
        assert pronto.wait(30), "o ouvinte nao ficou pronto"
        time.sleep(1.5)
        if agente:  # contrato com o item soprar: epoch gravado antes de tocar a voz
            with open(os.path.join(pasta, "soprados.txt"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(f"{time.time()}|{frase}\n")
        env = dict(os.environ, FRASE_TTS=frase)  # a frase vai por variavel de ambiente, nao pela linha de comando
        voz = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
               "try { $s.SelectVoiceByHints('NotSet','NotSet',0,[System.Globalization.CultureInfo]'pt-BR') } catch {}; "
               "$s.Speak($env:FRASE_TTS)")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", voz], env=env, timeout=40,
                       check=True)
        cod = p.wait(timeout=45)
    finally:
        if p.poll() is None:
            p.kill()
    for t in leitores:
        t.join(5)
    texto_saida = "".join(saida)
    assert cod == 0, ("codigo", cod, texto_saida[-300:].replace(chave, "***"))
    esperado = ["soprados.txt", "transcricao-bruta.txt"] if agente else ["transcricao-bruta.txt"]
    assert sorted(os.listdir(pasta)) == esperado, os.listdir(pasta)  # nenhum audio em disco
    with open(os.path.join(pasta, "transcricao-bruta.txt"), encoding="utf-8") as fh:
        linhas = fh.read().splitlines()
    outros = [x for x in linhas if re.match(r"\d\d:\d\d Outros: ", x)]
    ouvidas = set(ouvir.normalizar(" ".join(outros)).split())
    esperadas = ouvir.normalizar(frase).split()
    achadas = sum(1 for w in esperadas if w in ouvidas)
    assert chave not in texto_saida and not any(chave in x for x in linhas), "a chave apareceu"
    if agente:
        m = re.search(r"^parado: (\d+) falas, (\d+) da voz do agente descartadas$", texto_saida, re.M)
        assert m and int(m.group(2)) >= 1, texto_saida[-300:]
        assert achadas / len(esperadas) < 0.5, (achadas, len(esperadas), outros)
        print("agente descartado:", m.group(0), "| linhas Outros:", len(outros))
        return
    assert outros, "nenhuma linha Outros"
    assert achadas / len(esperadas) >= 0.8, (achadas, len(esperadas), outros)
    print("capturado:", *outros, sep="\n  ")


if "--ponta-a-ponta" in sys.argv:
    i = sys.argv.index("--env") if "--env" in sys.argv else -1
    ponta_a_ponta(sys.argv[i + 1] if i >= 0 else None)

print("ok")
