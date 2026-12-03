"""Narra um texto com o Piper, uma frase por wav, e monta narracao.wav, narracao.srt e roteiro.json.
Rodar: python -I narrar.py "Texto a narrar." --saida PASTA
       python -I narrar.py --arquivo TEXTO.txt --saida PASTA
Precisa do Python do ambiente onde o Piper esta instalado (--piper-python ou PIPER_PYTHON) e do modelo
.onnx (--modelo ou PIPER_MODELO, com o .onnx.json ao lado). Este script so usa a biblioteca padrao:
o Piper roda como processo separado (python -m piper). Sem rede.
Saida em PASTA: frase-001.wav ..., narracao.wav, narracao.srt, roteiro.json.
Codigo 0 = ok, 2 = argumento ou configuracao faltando, 1 = falha na geracao."""
import argparse
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path

TIMEOUT_PIPER = 600  # segundos para o processo inteiro do Piper

# ponytail: divisao por regex e lista curta de abreviacoes, sem biblioteca de PLN. 'etc.' so junta com a
# frase seguinte se ela comecar em minuscula; 'etc.' no fim de frase real seguido de maiuscula quebra.
# Abreviacao fora da lista (ex.: 'Gen.', 'Cel.') quebra a frase no ponto.
# ponytail: frase muito longa vira um wav longo; nao ha corte por tamanho.
ABREVIACOES = {"sr", "sra", "srta", "dr", "dra", "prof", "profa", "ex", "exa", "etc", "av", "obs",
               "nº", "n°", "n", "pág", "cap", "art", "sto", "sta"}


class Erro(Exception):
    """Erro com mensagem pronta para o usuario; codigo 2 = configuracao, 1 = execucao."""

    def __init__(self, msg, codigo=1):
        super().__init__(msg)
        self.codigo = codigo


def _junta(atual, prox):
    """True se o ponto no fim de `atual` nao encerra a frase (abreviacao ou reticencias no meio)."""
    ultima = atual.split()[-1]
    if ultima.endswith("..."):
        return prox[0].islower()
    if not ultima.endswith("."):
        return False
    palavra = ultima.rstrip(".").lstrip("(\"'").lower()
    if palavra == "etc":
        return prox[0].islower()
    return palavra in ABREVIACOES


def dividir_frases(texto):
    """Quebra apos . ? ! seguido de espaco e em quebra de linha; 3.5 e 1.200,50 ficam inteiros."""
    frases = []
    for linha in texto.splitlines():
        atual = None
        for pedaco in re.split(r"(?<=[.?!])\s+", linha.strip()):
            if not pedaco:
                continue
            if atual is None:
                atual = pedaco
            elif _junta(atual, pedaco):
                atual += " " + pedaco
            else:
                frases.append(atual)
                atual = pedaco
        if atual:
            frases.append(atual)
    return [re.sub(r"\s+", " ", f) for f in frases]


def formatar_tempo_srt(segundos):
    """Segundos -> HH:MM:SS,mmm (arredonda em ms; 0.9996 vira 00:00:01,000)."""
    ms = round(segundos * 1000)
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def calcular_tempos(duracoes, pausa):
    """[(inicio, fim)] por frase: inicio_k = soma(duracoes[:k]) + k*pausa; pausa so entre frases."""
    tempos = []
    for k, dur in enumerate(duracoes):
        inicio = sum(duracoes[:k]) + k * pausa
        tempos.append((inicio, inicio + dur))
    return tempos


def montar_srt(frases, duracoes, pausa):
    blocos = []
    for k, ((ini, fim), frase) in enumerate(zip(calcular_tempos(duracoes, pausa), frases), start=1):
        blocos.append(f"{k}\n{formatar_tempo_srt(ini)} --> {formatar_tempo_srt(fim)}\n{frase}\n")
    return "\n".join(blocos)


WROTE = re.compile(r"^\S*:Wrote (.+)$")  # linha do log do Piper: INFO:__main__:Wrote <caminho>


def _rodar_piper(frases, piper_python, modelo, velocidade, stage):
    """Um processo Piper para todas as frases; a frase k vira stage/frase-k.wav, em ordem, por construcao."""
    # ponytail: depende do log INFO 'Wrote <caminho>' do piper-tts 1.8.0 (stderr). Se o formato mudar, o
    # Piper vivo sem log trava ate o TIMEOUT_PIPER e o morto vira erro com o log. Descartados:
    # --output-dir-naming text (o nome vem de lib de terceiro e colide) e --output-raw (sem fronteira).
    # O Piper roda com cwd=stage: caminho relativo do chamador tem de virar absoluto aqui.
    modelo = os.path.abspath(modelo)
    if os.path.dirname(piper_python):
        piper_python = os.path.abspath(piper_python)
    cmd = [piper_python, "-m", "piper", "-m", modelo, "-d", stage, "--length-scale", str(velocidade),
           "--sentence-silence", "0"]
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                             cwd=stage)
    except OSError as e:
        raise Erro(f"Não consegui executar o Python do Piper: {e}")
    fila = queue.Queue()

    def ler_stderr():
        try:
            for linha in p.stderr:
                fila.put(linha.decode("utf-8", errors="replace").rstrip("\r\n"))
        finally:
            fila.put(None)  # fim do stderr

    threading.Thread(target=ler_stderr, daemon=True).start()
    prazo = time.monotonic() + TIMEOUT_PIPER

    def restante():
        return max(0.0, prazo - time.monotonic())

    log = ""  # so o final, para a mensagem de erro
    try:
        for k, frase in enumerate(frases, start=1):
            try:  # bytes: o console do Windows corromperia o acento
                p.stdin.write(frase.encode("utf-8") + b"\n")
                p.stdin.flush()
            except OSError:
                pass  # Piper morreu: a fila entrega o log e o fim logo abaixo
            while True:
                try:
                    linha = fila.get(timeout=restante())
                except queue.Empty:
                    raise Erro(f"O Piper passou de {TIMEOUT_PIPER} s e foi interrompido.")
                if linha is None:
                    raise Erro(f"O Piper encerrou antes de gerar o áudio da frase {k} "
                               f"(frase só com pontuação não gera áudio):\n{log.strip()}")
                m = WROTE.match(linha)
                if m:
                    break
                log = (log + linha + "\n")[-2000:]
            try:  # so o basename: o caminho do log vem relativo ao -d; renomeia antes da proxima frase
                os.replace(os.path.join(stage, os.path.basename(m.group(1))),
                           os.path.join(stage, f"frase-{k:03d}.wav"))
            except OSError as e:
                raise Erro(f"Não achei o áudio da frase {k} que o Piper disse ter gravado: {e}")
        p.stdin.close()
        try:
            codigo = p.wait(timeout=restante())
        except subprocess.TimeoutExpired:
            raise Erro(f"O Piper passou de {TIMEOUT_PIPER} s e foi interrompido.")
        if codigo != 0:
            while True:  # junta o resto do log
                try:
                    linha = fila.get(timeout=2)
                except queue.Empty:
                    break
                if linha is None:
                    break
                log = (log + linha + "\n")[-2000:]
            raise Erro(f"O Piper falhou (código {codigo}):\n{log.strip()}")
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


def _ler_wav(caminho):
    with wave.open(str(caminho), "rb") as w:
        n = w.getnframes()
        return (w.getnchannels(), w.getsampwidth(), w.getframerate()), n, w.readframes(n)


def narrar(frases, saida, piper_python, modelo, velocidade=1.04, pausa=0.35):
    saida = Path(saida).resolve()  # absoluto: o stage e o -d do Piper nao podem depender do cwd
    try:
        saida.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise Erro(f"Não consegui criar a pasta de saída {saida}: {e}", 2)
    nomes = [f"frase-{i:03d}.wav" for i in range(1, len(frases) + 1)]
    try:
        # Tudo e gerado no stage, dentro de saida (mesmo volume: os.replace atomico por arquivo); a saida
        # antiga so e tocada depois que a nova esta completa. O stage some sempre.
        with tempfile.TemporaryDirectory(dir=saida, prefix=".narrar-") as stage:
            stage = Path(stage)
            _rodar_piper(frases, piper_python, modelo, velocidade, str(stage))
            lidos = [_ler_wav(stage / n) for n in nomes]
            formatos = {p for p, _, _ in lidos}
            if len(formatos) != 1:
                raise Erro(f"Os wavs têm formatos diferentes (canais, largura, taxa): {sorted(formatos)}")
            canais, largura, taxa = formatos.pop()
            pausa_frames = round(pausa * taxa)
            pausa_s = pausa_frames / taxa  # a pausa usada nos tempos e a que de fato entra no wav
            duracoes = [n / taxa for _, n, _ in lidos]
            silencio = b"\x00" * (pausa_frames * canais * largura)  # 16 bits: zero e silencio
            with wave.open(str(stage / "narracao.wav"), "wb") as w:
                w.setnchannels(canais)
                w.setsampwidth(largura)
                w.setframerate(taxa)
                for k, (_, _, dados) in enumerate(lidos):
                    if k:
                        w.writeframes(silencio)
                    w.writeframes(dados)
            tempos = calcular_tempos(duracoes, pausa_s)
            (stage / "narracao.srt").write_text(montar_srt(frases, duracoes, pausa_s), encoding="utf-8",
                                                newline="\n")
            roteiro = [{"frase": f, "arquivo": n, "inicio": round(i, 3), "fim": round(t, 3)}
                       for f, n, (i, t) in zip(frases, nomes, tempos)]
            (stage / "roteiro.json").write_text(json.dumps(roteiro, ensure_ascii=False, indent=2) + "\n",
                                                encoding="utf-8", newline="\n")
            try:
                for nome in nomes + ["narracao.wav", "narracao.srt", "roteiro.json"]:  # roteiro por ultimo
                    os.replace(stage / nome, saida / nome)
                for antigo in saida.glob("frase-*.wav"):  # sobra de uma execucao anterior maior
                    m = re.fullmatch(r"frase-(\d+)\.wav", antigo.name)
                    if m and int(m.group(1)) > len(frases):
                        antigo.unlink()
            except OSError as e:  # ponytail: sem rollback; avisa que a troca pode ter ficado pela metade
                raise Erro(f"Falha ao publicar na pasta de saída {saida}: a saída pode ter ficado parcial "
                           f"(algum arquivo aberto em outro programa?). Feche-o e rode de novo: {e}")
    except OSError as e:
        raise Erro(f"Não consegui gravar na pasta de saída {saida} (algum arquivo está aberto em outro programa?): {e}")
    return tempos[-1][1], saida


def _validar_ambiente(piper_python, modelo):
    if not piper_python:
        raise Erro("Falta o Python do Piper: use --piper-python ou defina a variável PIPER_PYTHON.", 2)
    if not (os.path.isfile(piper_python) or shutil.which(piper_python)):
        raise Erro(f"O Python do Piper não existe: {piper_python}", 2)
    if not modelo:
        raise Erro("Falta o modelo de voz: use --modelo ou defina a variável PIPER_MODELO.", 2)
    if not os.path.isfile(modelo):
        raise Erro(f"O modelo de voz não existe: {modelo}", 2)
    if not os.path.isfile(modelo + ".json"):
        raise Erro(f"Falta o arquivo de configuração do modelo (.onnx.json) ao lado dele: {modelo}.json", 2)


def main():
    for fluxo in (sys.stdout, sys.stderr):
        fluxo.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description="Narra um texto com o Piper (uma frase por wav + SRT + roteiro).")
    ap.add_argument("texto", nargs="?", help="texto a narrar (ou use --arquivo)")
    ap.add_argument("--arquivo", help="arquivo .txt em UTF-8 com o texto")
    ap.add_argument("--saida", help="pasta de saída (criada se não existir)")
    ap.add_argument("--piper-python", default=os.environ.get("PIPER_PYTHON"),
                    help="Python do ambiente do Piper (padrão: variável PIPER_PYTHON)")
    ap.add_argument("--modelo", default=os.environ.get("PIPER_MODELO"),
                    help="modelo .onnx (padrão: variável PIPER_MODELO)")
    ap.add_argument("--velocidade", type=float, default=1.04,
                    help="length-scale do Piper; maior = mais devagar (padrão 1.04)")
    ap.add_argument("--pausa", type=float, default=0.35, help="segundos de silêncio entre frases (padrão 0.35)")
    a = ap.parse_args()
    if (a.texto is None) == (a.arquivo is None):
        ap.error("informe o texto OU --arquivo (um dos dois, não os dois nem nenhum).")
    if not a.saida:
        ap.error("falta --saida PASTA.")
    if not math.isfinite(a.pausa):
        ap.error("--pausa precisa ser um número finito.")
    if not math.isfinite(a.velocidade):
        ap.error("--velocidade precisa ser um número finito.")
    if a.pausa < 0:
        ap.error("--pausa não pode ser negativa.")
    if a.velocidade <= 0:
        ap.error("--velocidade precisa ser maior que zero.")
    try:
        _validar_ambiente(a.piper_python, a.modelo)
        if a.arquivo is not None:
            try:
                texto = Path(a.arquivo).read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError) as e:
                raise Erro(f"Não consegui ler {a.arquivo} como UTF-8: {e}", 2)
        else:
            texto = a.texto
        frases = dividir_frases(texto)
        if not frases:
            raise Erro("O texto está vazio: não há frases para narrar.", 2)
        total, saida = narrar(frases, a.saida, a.piper_python, a.modelo, a.velocidade, a.pausa)
    except Erro as e:
        print(f"erro: {e}", file=sys.stderr)
        sys.exit(e.codigo)
    print(f"{len(frases)} frases, duração total {total:.2f} s")
    for nome in ("narracao.wav", "narracao.srt", "roteiro.json"):
        print(saida.resolve() / nome)


if __name__ == "__main__":
    main()
