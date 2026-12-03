"""Ouvir o audio da reuniao (entrada de audio do copiloto). Sempre com --pasta DIR (fora da pasta do plugin):
  python -I ouvir-audio.py --pasta DIR [--env ARQUIVO] [--lingua pt] [--so-outros] [--minutos N] [--limiar N]
                           [--contexto "texto"]
Capta a saida de audio (loopback, vira "Outros") e o microfone (vira "Voce"), corta as falas por energia,
transcreve cada trecho na Groq (whisper-large-v3-turbo) e acrescenta uma linha por fala em
DIR/transcricao-bruta.txt no formato "hh:mm Quem: texto". Audio nunca vai para o disco: so memoria.
Chave: variavel GROQ_API_KEY; com --env ARQUIVO (linha GROQ_API_KEY=...) o arquivo vale no lugar do ambiente.
--so-outros: nao abre o microfone. --minutos N: para sozinho. Ctrl+C tambem para, fecha o trecho aberto e grava.
--limiar N: fixa o RMS abaixo do qual conta como silencio e desliga o adaptativo. Sem ele, o limiar se adapta ao
ruido de cada fluxo (3x o percentil 10 do RMS dos ultimos 10 s sem fala, piso 0,003; 0,01 ate haver 2 s de amostra).
--contexto "texto": termos da pauta (nomes, siglas); vai como dica (campo prompt) a cada transcricao, cortado
em 800 caracteres, vai tambem para a nuvem da Groq e nunca e impresso; trecho transcrito quase igual a ele
(o modelo pode devolver a dica no silencio) e descartado. Tambem vale a variavel OUVIR_CONTEXTO (a linha de
comando aparece na lista de processos).
Voz do agente: se existir DIR/soprados.txt (UTF-8, uma linha por fala "epoch_segundos|texto", com o epoch
(time.time()) gravado ANTES de tocar a voz e o texto falado; divide na primeira "|"), a fala Outros quase igual a
uma linha recente dele e descartada em vez de gravada; o total sai em "parado: N falas, M da voz do agente
descartadas". Limite: a janela e de 30 s a partir do epoch; voz do agente mais longa que isso deixa o fim
passar como Outros. Fala de 1 ou 2 palavras, baixa, nos primeiros 5 s da captura, tambem e descartada (fantasma).
Dependencias ja instaladas: soundcard, numpy (e cffi, via soundcard). Rede so com urllib.
Avise os participantes: a fala de terceiros sai do computador para a nuvem da Groq."""
import argparse
import difflib
import io
import itertools
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections import deque
from datetime import datetime, timedelta

import numpy as np

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)  # com python -I o diretorio do script nao entra sozinho
from cartao import dentro_do_plugin, normalizar  # noqa: E402

SR = 16000
BLOCO = 4000  # 0,25 s por record: deixa checar o evento de parada sem travar
QUADRO = int(SR * 0.03)  # quadros de 30 ms para medir energia
MODELO = "whisper-large-v3-turbo"
URL = "https://api.groq.com/openai/v1/audio/transcriptions"  # endpoint da Groq; liberado na varredura por igualdade exata
ESPERAS = (0.5, 1.5)  # espera antes da 2a e da 3a tentativa
MAX_PEND = 20  # acima disso o trecho e descartado com aviso
TRABALHADORES = 3
PRAZO_ECO = 4.0  # segundos que a fala do microfone espera pelas falas Outros
GRACA_ECO = 1.0  # espera minima mesmo sem nada em transcricao
CONTEXTO_MAX = 800  # caracteres do --contexto enviados como prompt
SOPRADOS_ULTIMAS = 50  # so as ultimas linhas de soprados.txt contam
TAIL_BYTES = 64 * 1024  # le so o fim de soprados.txt
BLOCO_MIN = 12  # caracteres: bloco igual menor que isso nao prova trecho cortado
JANELA_SOPRADO = 30.0  # s antes do trecho em que o texto soprado ainda pode estar sendo ouvido
SOPRADO_DEPOIS = 2.0  # s depois do fim do trecho (relogios nao sincronizados)
# ponytail: fantasma = fala de 1-2 palavras, baixa, nos primeiros INICIO_S s; o Whisper inventa 'E ai' no
# loopback ligado com a placa ainda estabilizando. Heuristica fixa: FATOR_FANTASMA * limiar efetivo do fluxo
# (o fixo do --limiar ou o adaptativo). Custo conhecido: um 'sim' baixinho nos 5 s iniciais some (com limiar
# adaptativo ~0,0045 o corte e RMS < 0,009).
INICIO_S = 5.0
FATOR_FANTASMA = 2.0
# ponytail: lista fixa de frases que o Whisper inventa no silencio; ampliar quando aparecer outra
# limiar adaptativo do Segmentador (sem --limiar)
LIMIAR_INICIAL = 0.01  # valor seguro ate haver amostra de ruido
LIMIAR_MIN = 0.003  # piso: silencio digital exato (RMS 0) nao vira limiar 0
FATOR_RUIDO = 3.0  # limiar = FATOR_RUIDO * percentil do RMS dos quadros sem fala
PERCENTIL_RUIDO = 10
JANELA_RUIDO_S = 10.0  # janela do estimador
AMOSTRA_MIN_S = 2.0  # amostra minima para sair do LIMIAR_INICIAL
ALUCINACOES = (
    "legendas pela comunidade", "legendas pela comunidade amara org", "obrigado por assistir",
    "obrigado por assistir ate a proxima", "inscreva se no canal", "se inscreva no canal",
    "tchau tchau", "amara org", "deixe seu like", "ate a proxima",
)


def aviso(msg):
    print(msg, file=sys.stderr, flush=True)


def uma_linha(texto):
    """Uma fala vira uma linha so: sem \\r, \\n nem espacos repetidos (nao forja linha 'Voce:' falsa)."""
    return " ".join(str(texto).split())


# ---------------------------------------------------------------- segmentacao (pura, sem placa)
class Segmentador:
    """Corta o sinal em falas por energia. alimentar(bloco float32) devolve trechos fechados
    [(t_ini_seg, int16)]; fechar() devolve o trecho aberto. Fecha apos silencio_s de silencio
    (RMS < limiar) ou ao chegar em max_s; descarta trecho com menos de min_s de fala.
    limiar=None: adaptativo por fluxo (self.limiar mostra o valor efetivo); numero: fixo, sem estimador.
    ponytail: o estimador so ve quadros fora de trecho aberto; ruido que sobe de repente e fica acima do limiar
    mantem o trecho aberto ate max_s (botao de saida: --limiar fixo). Fala continua > 10 s sem pausa e rara; o
    percentil 10 absorve."""

    def __init__(self, limiar=None, silencio_s=0.8, max_s=15.0, min_s=0.4, sr=SR, pre_s=0.2):
        self.adaptativo = limiar is None
        self.limiar, self.sr = (LIMIAR_INICIAL if limiar is None else limiar), sr
        self.ruido = deque(maxlen=max(1, round(JANELA_RUIDO_S / 0.03)))
        self.min_ruido = max(1, round(AMOSTRA_MIN_S / 0.03))
        self.novos = 0  # quadros de ruido desde a ultima estimativa
        self.n = int(sr * 0.03)
        self.max_sil = max(1, round(silencio_s / 0.03))
        self.max_q = int(max_s * sr) // self.n
        self.min_q = max(1, round(min_s / 0.03))
        self.pre = deque(maxlen=max(1, round(pre_s / 0.03)))  # pre-rolagem: nao corta a 1a silaba
        self.resto = np.zeros(0, dtype=np.float32)
        self.nq = 0  # quadros ja vistos
        self.aberto = False
        self.buf, self.ini, self.fala, self.sil = [], 0, 0, 0

    def alimentar(self, bloco):
        x = np.concatenate([self.resto, np.asarray(bloco, dtype=np.float32)])
        k = len(x) // self.n
        self.resto = x[k * self.n:]
        saida = []
        for i in range(k):
            q = x[i * self.n:(i + 1) * self.n]
            self._quadro(q, float(np.sqrt(np.mean(q * q))), saida)
            self.nq += 1
        return saida

    def fechar(self):
        saida = []
        if self.aberto:
            self._fechar_trecho(saida)
        self.pre.clear()
        self.resto = np.zeros(0, dtype=np.float32)
        return saida

    def _quadro(self, q, rms, saida):
        if self.adaptativo and not self.aberto:  # inclui o quadro que abre o trecho: o ruido pode subir
            self.ruido.append(rms)
            self.novos += 1
            if self.novos >= 10 and len(self.ruido) >= self.min_ruido:
                self.novos = 0
                self.limiar = max(LIMIAR_MIN, FATOR_RUIDO * float(np.percentile(self.ruido, PERCENTIL_RUIDO)))
        voz = rms >= self.limiar
        if not self.aberto:
            if voz:
                self.aberto = True
                self.ini = self.nq - len(self.pre)
                self.buf = list(self.pre) + [q]
                self.pre.clear()
                self.fala, self.sil = 1, 0
            else:
                self.pre.append(q)
            return
        self.buf.append(q)
        if voz:
            self.fala, self.sil = self.fala + 1, 0
        else:
            self.sil += 1
        if self.sil >= self.max_sil or len(self.buf) >= self.max_q:
            self._fechar_trecho(saida)

    def _fechar_trecho(self, saida):
        self.aberto = False
        if self.fala >= self.min_q:
            ate = len(self.buf) - self.sil + min(self.sil, 3)  # cauda de ~0,1 s
            pcm = (np.clip(np.concatenate(self.buf[:ate]), -1.0, 1.0) * 32767).astype(np.int16)
            saida.append((self.ini * self.n / self.sr, pcm))
        self.buf, self.fala, self.sil = [], 0, 0


def segmentar(sinal, sr=SR, **param):
    """Roda o Segmentador sobre um sinal inteiro. Devolve [(ini_s, fim_s)]."""
    s = Segmentador(sr=sr, **param)
    achados = []
    for i in range(0, len(sinal), s.n):
        achados += s.alimentar(sinal[i:i + s.n])
    achados += s.fechar()
    return [(ini, ini + len(pcm) / sr) for ini, pcm in achados]


# ---------------------------------------------------------------- filtros de texto (puros)
def filtrar_alucinacao(texto):
    """Texto limpo (uma linha) ou '' se for vazio, frase que o Whisper inventa no silencio
    ou repeticao degenerada. 'obrigado' ou 'tchau' soltos e texto longo passam."""
    limpo = uma_linha(texto)
    n = normalizar(limpo)
    if not n:
        return ""
    palavras = n.split()
    if len(palavras) <= 6 and any(n == f or f" {f} " in f" {n} " for f in ALUCINACOES):
        return ""
    for k in range(1, min(8, len(palavras) // 4) + 1):  # mesma palavra ou frase 4+ vezes seguidas
        for i in range(len(palavras) - 4 * k + 1):
            if all(palavras[i + j * k:i + (j + 1) * k] == palavras[i:i + k] for j in range(1, 4)):
                return ""
    return limpo


def rms(pcm):
    x = np.asarray(pcm, dtype=np.float32) / 32768.0
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def fantasma(texto, pcm, ini, limiar):
    """True se o texto (1 ou 2 palavras) veio de um trecho baixo (RMS < FATOR_FANTASMA * limiar) nos
    primeiros INICIO_S s da captura. pcm int16, ini em segundos desde o inicio da captura."""
    n = len(normalizar(texto).split())
    return 1 <= n <= 2 and ini < INICIO_S and rms(pcm) < FATOR_FANTASMA * limiar


def sobrepoe(a, b, folga=2.0):
    """Intervalos (ini, fim) em segundos se tocam, com folga de +-folga."""
    return a[0] - folga <= b[1] and b[0] <= a[1] + folga


def eh_eco(mic, outros, limiar=0.8, folga=2.0):
    """mic = (ini, fim, texto) do microfone; outros = [(ini, fim, texto)] do loopback.
    True se algum trecho de Outros que sobrepoe o intervalo do mic (+-folga s) tem texto parecido:
    difflib.SequenceMatcher.ratio() sobre o texto normalizado >= limiar.
    ponytail: similaridade de texto; eco com a transcricao muito diferente escapa."""
    a = normalizar(mic[2])
    if not a:
        return False
    for ini, fim, texto in outros:
        if sobrepoe(mic[:2], (ini, fim), folga):
            if difflib.SequenceMatcher(None, a, normalizar(texto)).ratio() >= limiar:
                return True
    return False


def ler_soprados(arq):
    """[(epoch, texto)] das ultimas linhas validas de arq ("epoch|texto", UTF-8). Ausente, ilegivel, sem '|'
    ou epoch nao numerico = ignorado. Le so o rabo do arquivo (arquivo grande nao atrasa)."""
    try:
        with open(arq, "rb") as f:
            f.seek(0, os.SEEK_END)
            f.seek(max(0, f.tell() - TAIL_BYTES))
            linhas = f.read().decode("utf-8-sig", errors="replace").splitlines()[-SOPRADOS_ULTIMAS:]
    except OSError:
        return []
    achados = []
    for linha in linhas:
        ts, sep, texto = linha.partition("|")
        if not sep:
            continue
        try:
            achados.append((float(ts), texto))
        except ValueError:
            continue
    return achados


def quase_igual(a, b, limiar=0.8):
    """a, b normalizados. True se ratio >= limiar ou, com 4+ palavras em a, se os blocos iguais de pelo menos
    BLOCO_MIN caracteres cobrem >= limiar de a (trecho cortado de um texto maior). Blocos curtos espalhados
    (vocabulario em comum) nao contam."""
    if not a or not b:
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if m.ratio() >= limiar:
        return True
    return len(a.split()) >= 4 and sum(x.size for x in m.get_matching_blocks() if x.size >= BLOCO_MIN) / len(a) >= limiar


def eco_contexto(texto, contexto):
    """True se o texto e quase igual ao contexto (o modelo devolve a dica no silencio)."""
    return bool(contexto) and quase_igual(normalizar(texto), normalizar(uma_linha(contexto)[:CONTEXTO_MAX]))


def eh_soprado(texto, ini_ep, fim_ep, soprados, limiar=0.8, janela=JANELA_SOPRADO):
    """True se algum soprado (epoch, texto) em [ini_ep - janela, fim_ep + SOPRADO_DEPOIS] e quase igual ao
    texto normalizado (ver quase_igual: inclui o trecho cortado de uma fala maior).
    ponytail: similaridade de texto; a transcricao muito diferente da fala escapa."""
    a = normalizar(texto)
    return bool(a) and any(ini_ep - janela <= ts <= fim_ep + SOPRADO_DEPOIS and quase_igual(a, normalizar(f), limiar)
                           for ts, f in soprados)


# ---------------------------------------------------------------- Groq
def para_wav(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def montar_multipart(wav, lingua, contexto=None):
    b = uuid.uuid4().hex
    corpo = b""
    campos = [("model", MODELO), ("language", lingua), ("response_format", "json"), ("temperature", "0")]
    if contexto:
        campos.append(("prompt", uma_linha(contexto)[:CONTEXTO_MAX]))
    for k, v in campos:
        corpo += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    corpo += (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="fala.wav"\r\n'
              f"Content-Type: audio/wav\r\n\r\n").encode() + wav + f"\r\n--{b}--\r\n".encode()
    return corpo, f"multipart/form-data; boundary={b}"


def transcrever(wav, chave, lingua="pt", contexto=None):
    """Texto transcrito ou None. A chave so vai no cabecalho Authorization; erro imprime so o codigo
    HTTP ou o nome da classe da excecao (nunca o contexto). 3 tentativas so para timeout, erro de rede,
    429 e 5xx."""
    corpo, tipo = montar_multipart(wav, lingua, contexto)
    req = urllib.request.Request(URL, data=corpo, method="POST", headers={
        "Authorization": "Bearer " + chave, "Content-Type": tipo, "Accept": "application/json",
        "User-Agent": "ouvir-audio/1.0"})  # o UA padrao do urllib pode ser barrado pela Cloudflare
    for tent in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return str(json.loads(r.read().decode("utf-8")).get("text", ""))
        except urllib.error.HTTPError as e:
            if (e.code == 429 or e.code >= 500) and tent < 2:
                time.sleep(ESPERAS[tent])
                continue
            aviso(f"erro HTTP {e.code}")
            return None
        except (TimeoutError, urllib.error.URLError, ConnectionError) as e:
            if tent < 2:
                time.sleep(ESPERAS[tent])
                continue
            aviso(type(e).__name__)
            return None
        except Exception as e:  # resposta ilegivel: nao repete
            aviso(type(e).__name__)
            return None
    return None


def ler_chave(env):
    """GROQ_API_KEY do ambiente; com env (arquivo) o arquivo vale no lugar do ambiente."""
    if not env:
        return os.environ.get("GROQ_API_KEY", "").strip()
    with open(env, encoding="utf-8-sig") as f:
        for linha in f:
            m = re.match(r"\s*(?:export\s+)?GROQ_API_KEY\s*=\s*(.*)$", linha)
            if m:
                return m.group(1).strip().strip("'\"").strip()
    return ""


# ---------------------------------------------------------------- escritor unico (com trava)
class Escritor:
    """Unico dono do arquivo. Outros e gravado ao ser transcrito; Voce fica retido ate as falas Outros
    sobrepostas terminarem (GRACA_ECO minimo) ou ate PRAZO_ECO, para descartar o eco antes de gravar."""

    def __init__(self, arq, soprados=None, epoch0=None):
        """soprados: caminho do arquivo de falas do agente; epoch0: time.time() do inicio da captura."""
        self.soprados, self.epoch0, self.desc_agente = soprados, epoch0, 0
        self.f = open(arq, "a", encoding="utf-8", newline="\n")
        self.lock = threading.Lock()
        self.voo = {}  # id -> (ini, fim) de trecho Outros ainda em transcricao
        self.recentes = []  # (ini, fim, texto) de Outros ja gravados
        self.retidos = []  # fala do microfone esperando comparacao
        self.n = 0
        self.fechado = False

    def _gravar(self, hora, quem, texto):
        self.f.write(f"{hora} {quem}: {uma_linha(texto)}\n")
        self.f.flush()
        self.n += 1

    def registrar(self, jid, ini, fim):
        with self.lock:
            self.voo[jid] = (ini, fim)

    def resolver(self, jid, quem, ini, fim, hora, texto):
        agente = False
        if texto and quem == "Outros" and self.soprados and self.epoch0 is not None:  # fora do lock: difflib e leitura
            agente = eh_soprado(texto, self.epoch0 + ini, self.epoch0 + fim, ler_soprados(self.soprados))
        with self.lock:
            self.voo.pop(jid, None)
            if not texto or self.fechado:
                return
            if agente:
                self.desc_agente += 1  # voz do agente captada pelo loopback
                return
            if quem == "Outros":
                self._gravar(hora, quem, texto)
                self.recentes = (self.recentes + [(ini, fim, texto)])[-50:]
            else:
                self.retidos.append((time.monotonic(), ini, fim, hora, texto))

    def liberar(self, tudo=False):
        agora = time.monotonic()
        with self.lock:
            if self.fechado:
                return
            ficam = []
            for r in self.retidos:
                pronto, ini, fim, hora, texto = r
                livre = (tudo or agora >= pronto + PRAZO_ECO or
                         (agora >= pronto + GRACA_ECO and not any(sobrepoe((ini, fim), v) for v in self.voo.values())))
                if not livre:
                    ficam.append(r)
                elif not eh_eco((ini, fim, texto), self.recentes):
                    self._gravar(hora, "Você", texto)
            self.retidos = ficam

    def fechar(self):
        with self.lock:
            self.fechado = True
            self.f.close()


# ---------------------------------------------------------------- captura
def capturar(sc, quem, abrir, segm, parar, pronto, enfileirar, t0):
    """Uma thread por fluxo. abrir() devolve o dispositivo ou levanta/None se nao houver."""
    try:
        disp = abrir()
        if disp is None:
            aviso(f"sem dispositivo para {quem}: seguindo sem ele")
            return
        with disp.recorder(samplerate=SR, channels=1) as gravador:
            off = time.monotonic() - t0
            pronto.set()
            while not parar.is_set():
                bloco = np.asarray(gravador.record(numframes=BLOCO), dtype=np.float32)
                x = bloco.reshape(len(bloco), -1)[:, 0]
                for ini, pcm in segm.alimentar(x):
                    enfileirar(quem, off + ini, off + ini + len(pcm) / SR, pcm, segm.limiar)
            for ini, pcm in segm.fechar():
                enfileirar(quem, off + ini, off + ini + len(pcm) / SR, pcm, segm.limiar)
    except Exception as e:  # nunca str(e)
        aviso(f"captura {quem} parou: {type(e).__name__}")
    finally:
        pronto.set()


def trabalhador(fila, chave, lingua, esc, parar, contexto=None):
    while True:
        try:
            quem, jid, ini, fim, hora, pcm, limiar = fila.get(timeout=0.25)  # limiar efetivo do fluxo
        except queue.Empty:
            if parar.is_set():
                return
            continue
        texto = ""
        try:
            texto = filtrar_alucinacao(transcrever(para_wav(pcm), chave, lingua, contexto) or "")
            if fantasma(texto, pcm, ini, limiar) or eco_contexto(texto, contexto):
                texto = ""
        except Exception as e:
            aviso(type(e).__name__)
        esc.resolver(jid, quem, ini, fim, hora, texto)
        fila.task_done()


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="ouvir-audio.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pasta")
    ap.add_argument("--env")
    ap.add_argument("--lingua", default="pt")
    ap.add_argument("--so-outros", action="store_true")
    ap.add_argument("--minutos", type=float)
    ap.add_argument("--limiar", type=float, default=None)
    ap.add_argument("--contexto")
    a = ap.parse_args(argv)
    a.contexto = a.contexto or os.environ.get("OUVIR_CONTEXTO") or None
    if not a.pasta:
        aviso("ERRO: --pasta DIR e obrigatoria")
        return 2
    if dentro_do_plugin(a.pasta):
        aviso("ERRO: --pasta nao pode ser a pasta do plugin nem ficar dentro dela")
        return 2
    if not re.fullmatch(r"[A-Za-z]{2,3}", a.lingua):
        aviso("ERRO: --lingua deve ser um codigo curto, como pt")
        return 2
    try:
        chave = ler_chave(a.env)
    except OSError as e:
        aviso("ERRO: nao consegui ler --env (" + type(e).__name__ + ")")
        return 2
    if not chave:
        aviso("ERRO: sem chave (GROQ_API_KEY ou --env)")
        return 2
    try:
        import soundcard as sc
        import warnings
        warnings.filterwarnings("ignore", category=sc.SoundcardRuntimeWarning)  # 'data discontinuity' enche a tela
    except ImportError:
        aviso("ERRO: falta o pacote soundcard (com numpy e cffi)")
        return 2
    os.makedirs(a.pasta, exist_ok=True)
    t0, relogio0 = time.monotonic(), datetime.now().astimezone()
    esc = Escritor(os.path.join(a.pasta, "transcricao-bruta.txt"),
                   soprados=os.path.join(a.pasta, "soprados.txt"), epoch0=relogio0.timestamp())
    fila, ids = queue.Queue(), itertools.count()
    parar, parar_w = threading.Event(), threading.Event()

    def enfileirar(quem, ini, fim, pcm, limiar):
        if fila.qsize() >= MAX_PEND:
            aviso("fila cheia: trecho descartado")
            return
        jid = next(ids)
        hora = (relogio0 + timedelta(seconds=ini)).strftime("%H:%M")  # horario local do inicio do trecho
        if quem == "Outros":
            esc.registrar(jid, ini, fim)
        fila.put((quem, jid, ini, fim, hora, pcm, limiar))

    def loopback():
        return sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)

    def microfone():
        try:
            return sc.default_microphone()
        except Exception:
            return None

    fluxos = [("Outros", loopback)] + ([] if a.so_outros else [("Você", microfone)])
    for _ in range(TRABALHADORES):
        threading.Thread(target=trabalhador, args=(fila, chave, a.lingua, esc, parar_w, a.contexto),
                         daemon=True).start()
    capt = []
    for quem, abrir in fluxos:
        pronto = threading.Event()
        t = threading.Thread(target=capturar, args=(sc, quem, abrir, Segmentador(limiar=a.limiar), parar,
                                                    pronto, enfileirar, t0), daemon=True)
        t.start()
        capt.append((t, pronto))
    print("Aviso: grava a saida de audio e o microfone, envia trechos a Groq para transcrever e nao guarda "
          "audio; avise os participantes." + (" O contexto tambem vai para a Groq." if a.contexto else ""),
          flush=True)
    for _, pronto in capt:
        pronto.wait(10)
    print("ouvindo (Ctrl+C para parar)", flush=True)
    fim = time.monotonic() + a.minutos * 60 if a.minutos else None
    morreram = False
    try:
        while fim is None or time.monotonic() < fim:
            time.sleep(0.25)
            esc.liberar()
            if not any(t.is_alive() for t, _ in capt):
                morreram = True
                break
    except KeyboardInterrupt:
        pass
    parar.set()
    for t, _ in capt:
        t.join(3)
    limite = time.monotonic() + 15
    while fila.unfinished_tasks and time.monotonic() < limite:
        time.sleep(0.1)
    parar_w.set()
    esc.liberar(tudo=True)
    esc.fechar()
    print(f"parado: {esc.n} falas, {esc.desc_agente} da voz do agente descartadas", flush=True)
    return 1 if morreram and esc.n == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
