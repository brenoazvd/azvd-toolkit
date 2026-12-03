"""Soprar no fone: fala um texto curto com a voz local Piper SO no dispositivo de saida escolhido.
  python -I soprar.py --listar
  python -I soprar.py --pasta DIR --dispositivo PARTE_DO_NOME [--sei-que-e-fone]
       [--piper-python EXE] [--modelo ARQ.onnx] [--velocidade 1.0] [--volume 0.6] -- "texto curto"
O '--' antes do texto e OBRIGATORIO: assim uma fala que comece com '--' nunca vira opcao (nem a que libera
alto-falante). Sem o '--' o script recusa.
--piper-python e --modelo tem como padrao as variaveis PIPER_PYTHON e PIPER_MODELO.
Nunca cai na saida padrao sozinho: --dispositivo e obrigatorio. Recusa alto-falante (caixa de som) a menos que
venha --sei-que-e-fone, porque a reuniao ouviria a voz. Antes de tocar, acrescenta 'epoch|texto' em
DIR/soprados.txt: o ouvir-audio le esse arquivo para descartar essa voz da transcricao.
O texto vai ao Piper so pelo stdin (nunca na linha de comando). O Piper (GPL-3.0) roda como processo separado,
nunca e importado aqui. O filho recebe so um ambiente enxuto (sem chaves) e roda numa pasta vazia, para nao
carregar codigo plantado na pasta atual. DIR/soprados.txt guarda texto de reuniao em claro e nao e rotacionado:
apague-o ao fim da reuniao. Dependencias: soundcard, numpy, cffi e biblioteca padrao. Texto com mais de 14 palavras e cortado."""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)  # com python -I o diretorio do script nao entra sozinho
from cartao import Erro, cortar, dentro_do_plugin, normalizar  # noqa: E402

TAXA_PADRAO = 22050  # Hz, usada se o .json do modelo nao disser outra
# comparados ja normalizados (sem acento, sem hifen). ponytail: lista de nomes que costumam ser caixa/tela, nao
# prova de fone; saida com outro nome passa sem a flag. Se isso falhar na pratica, trocar por lista de permissao.
ALTO_FALANTE = ("alto falante", "speaker", "caixa", "hdmi", "digital output", "saida digital", "displayport",
                "spdif", "monitor")
# o filho (Piper) nao precisa das chaves do ambiente: so estas variaveis (e PIPER_*) passam
ENV_FILHO = {"PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME",
             "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "PYTHONPATH",
             "PYTHONIOENCODING", "LANG", "LC_ALL", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"}
TEMPO_PRIMEIRO_BLOCO = 30.0  # s: Piper sem nenhum audio ate aqui e morto (modelo travado, disco lento)
TEMPO_BASE, TEMPO_POR_PALAVRA = 60.0, 10.0  # s: teto da geracao inteira = base + por palavra (prende o fone se travar)
VELOCIDADE_MIN, VELOCIDADE_MAX = 0.5, 2.0  # --length-scale do Piper: fora disso a fala vira ruido ou arrasta
# ponytail: o descarte feito pelo ouvir-audio (por texto e por tempo) e heuristico: o Whisper pode ouvir a voz do
# Piper com palavras trocadas e escapar do casamento. A tolerancia fica no ouvir-audio, nao aqui.


def aviso(msg):
    print(msg, file=sys.stderr, flush=True)


def listar_saidas():
    """[(saida, eh_padrao)]. Funcao propria para o teste poder trocar."""
    try:
        import soundcard as sc
        import warnings
        warnings.filterwarnings("ignore", category=sc.SoundcardRuntimeWarning)
    except ImportError:
        raise Erro("falta o pacote soundcard (com numpy e cffi)")
    try:
        padrao = sc.default_speaker().name
        return [(s, s.name == padrao) for s in sc.all_speakers()]
    except Exception as e:
        raise Erro("nao consegui listar as saidas de audio (" + type(e).__name__ + ")")


def eh_alto_falante(s):
    n = normalizar(s)
    return any(m in n for m in ALTO_FALANTE)


def resolver(parte, saidas, sei_fone):
    """Devolve a unica saida cujo nome contem PARTE (sem acento, minuscula). Zero ou varias: erro, nunca adivinha."""
    if not sei_fone and eh_alto_falante(parte):
        raise Erro(f"--dispositivo {parte!r} parece alto-falante: a reuniao ouviria a voz. "
                   "Use o fone, ou --sei-que-e-fone se for isso mesmo")
    p = normalizar(parte)
    nomes = ", ".join(repr(s.name) for s, _ in saidas) or "nenhuma"
    achadas = [s for s, _ in saidas if p and p in normalizar(s.name)]
    if not achadas:
        raise Erro(f"nenhuma saida de audio contem {parte!r}. Saidas: {nomes}")
    if len(achadas) > 1:
        raise Erro(f"--dispositivo {parte!r} e ambiguo, achou: " + ", ".join(repr(s.name) for s in achadas))
    if not sei_fone and eh_alto_falante(achadas[0].name):
        raise Erro(f"{achadas[0].name!r} parece alto-falante: a reuniao ouviria a voz. "
                   "Use o fone, ou --sei-que-e-fone se for isso mesmo")
    return achadas[0]


def taxa_do_modelo(modelo):
    try:
        with open(modelo + ".json", encoding="utf-8") as f:
            return int(json.load(f)["audio"]["sample_rate"])
    except (OSError, ValueError, KeyError, TypeError):
        return TAXA_PADRAO


def gerar(piper_python, modelo, texto, velocidade):
    """Gerador de blocos bytes (PCM int16 mono) lidos do Piper assim que chegam. Texto so pelo stdin."""
    env = {k: v for k, v in os.environ.items() if k.upper() in ENV_FILHO or k.upper().startswith("PIPER_")}
    neutra = tempfile.mkdtemp(prefix="soprar-")  # 'python -m' poe a pasta atual no sys.path: que seja vazia
    try:
        p = subprocess.Popen([piper_python, "-m", "piper", "-m", modelo, "--output-raw",
                              "--length-scale", str(velocidade)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                             cwd=neutra)
    except OSError as e:
        os.rmdir(neutra)
        raise Erro("nao consegui iniciar o Piper (" + type(e).__name__ + ")")
    cauda = deque(maxlen=4)
    alvo = normalizar(texto)

    def drenar():  # esvazia o stderr para o Piper nao travar; guarda so as ultimas linhas, sem o texto
        for linha in p.stderr:
            linha = linha.decode("utf-8", "replace").strip()
            cauda.append("(linha omitida)" if alvo in normalizar(linha) else linha)

    travou = threading.Timer(TEMPO_PRIMEIRO_BLOCO, p.kill)  # cancelado quando o primeiro bloco chega
    travou.daemon = True
    travou.start()
    limite = threading.Timer(TEMPO_BASE + TEMPO_POR_PALAVRA * len(texto.split()), p.kill)  # teto total
    limite.daemon = True
    limite.start()

    threading.Thread(target=drenar, daemon=True).start()
    total, resto = 0, b""
    try:
        try:
            p.stdin.write((texto + "\n").encode("utf-8"))
            p.stdin.close()
        except OSError:
            pass  # o Piper caiu logo: o codigo de saida abaixo explica
        while True:
            b = p.stdout.read1(4096)
            if not b:
                break
            b = resto + b
            n = len(b) - len(b) % 2  # int16: nunca ceder meio amostra
            resto = b[n:]
            if n:
                travou.cancel()
                total += n
                yield b[:n]
        try:
            rc = p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            rc = None
        if rc != 0 or total == 0:
            raise Erro("o Piper falhou" + (f" (codigo {rc})" if rc else "") + ": " + (" | ".join(cauda) or "sem audio"))
    finally:
        travou.cancel()
        limite.cancel()
        if p.poll() is None:
            p.kill()
        for f in (p.stdin, p.stdout):
            try:
                f.close()
            except OSError:
                pass
        try:
            p.wait(timeout=5)
            os.rmdir(neutra)
        except (subprocess.TimeoutExpired, OSError):
            pass  # pasta vazia no temp: inofensivo


def tocar(saida, blocos, taxa, volume):
    """Toca cada bloco assim que chega: a primeira frase sai antes do fim da geracao."""
    import numpy as np
    with saida.player(samplerate=taxa, channels=1) as p:
        for b in blocos:
            p.play(np.frombuffer(b, dtype="<i2").astype(np.float32) / 32768 * volume)


def falar(saida, piper_python, modelo, texto, velocidade, volume):
    """Gera e toca, sem registrar nada (quem chama decide)."""
    tocar(saida, gerar(piper_python, modelo, texto, velocidade), taxa_do_modelo(modelo), volume)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="soprar.py", description=__doc__, allow_abbrev=False,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("texto", nargs="*")
    ap.add_argument("--listar", action="store_true")
    ap.add_argument("--dispositivo")
    ap.add_argument("--pasta")
    ap.add_argument("--piper-python", default=os.environ.get("PIPER_PYTHON"))
    ap.add_argument("--modelo", default=os.environ.get("PIPER_MODELO"))
    ap.add_argument("--velocidade", type=float, default=1.0)
    ap.add_argument("--volume", type=float, default=0.6)
    ap.add_argument("--sei-que-e-fone", action="store_true")
    argv = sys.argv[1:] if argv is None else list(argv)
    a = ap.parse_args(argv)
    try:
        return _executar(a, argv)
    except Erro as e:
        aviso(f"ERRO: {e}")
        return 2


def _executar(a, argv):
    if a.listar:
        for s, padrao in listar_saidas():
            print(("* " if padrao else "  ") + s.name)
        return 0
    texto = " ".join(" ".join(a.texto).split())
    faltam = [n for n, v in (("--dispositivo", a.dispositivo), ("--pasta", a.pasta), ("o texto", texto),
                             ("--piper-python (ou PIPER_PYTHON)", a.piper_python),
                             ("--modelo (ou PIPER_MODELO)", a.modelo)) if not v]
    if faltam:
        raise Erro("faltando: " + ", ".join(faltam))
    if "--" not in argv:  # sem o '--' uma fala como '--sei-que-e-fone' viraria opcao e liberaria o alto-falante
        raise Erro("coloque '--' antes do texto (ex.: ... -- \"texto curto\")")
    if dentro_do_plugin(a.pasta):
        raise Erro("--pasta nao pode ser a pasta do plugin nem ficar dentro dela")
    if not a.sei_que_e_fone and eh_alto_falante(a.dispositivo):
        resolver(a.dispositivo, [], False)  # recusa ja pela parte informada
    if not os.path.isfile(a.piper_python):
        raise Erro("--piper-python nao existe")
    if not os.path.isfile(a.modelo):
        raise Erro("--modelo nao existe")
    if not VELOCIDADE_MIN <= a.velocidade <= VELOCIDADE_MAX:
        raise Erro(f"--velocidade deve ficar entre {VELOCIDADE_MIN} e {VELOCIDADE_MAX}")
    saida = resolver(a.dispositivo, listar_saidas(), a.sei_que_e_fone)
    texto = cortar(texto, "texto")
    volume = min(1.0, max(0.0, a.volume))
    try:
        os.makedirs(a.pasta, exist_ok=True)
        with open(os.path.join(a.pasta, "soprados.txt"), "a", encoding="utf-8", newline="\n") as f:
            f.write(f"{time.time():.3f}|{texto}\n")  # registrado e fechado ANTES de o Piper comecar
            f.flush()
    except OSError as e:
        raise Erro("nao consegui gravar soprados.txt em --pasta (" + type(e).__name__ + ")")
    try:
        falar(saida, a.piper_python, a.modelo, texto, a.velocidade, volume)
    except Erro:
        raise
    except Exception as e:
        raise Erro("falha ao tocar (" + type(e).__name__ + ")")
    print("soprado em:", saida.name)
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
