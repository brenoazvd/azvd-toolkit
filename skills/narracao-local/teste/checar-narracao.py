"""Check da narracao local. Rodar: python -I skills/narracao-local/teste/checar-narracao.py
Sem Piper, sem rede; tudo em pasta temporaria; nada e escrito no repo. Termina com 'ok' (codigo 0) ou AssertionError.
Opcional, precisa do Piper instalado (roda de verdade e confere wavs, SRT e roteiro com wave):
  PIPER_PYTHON=<python do ambiente do Piper> PIPER_MODELO=<modelo .onnx> python -I checar-narracao.py --real
Sem as duas variaveis (ou sem os arquivos), --real imprime 'real: pulado...' e sai 0 sem 'ok'."""
import glob
import importlib.util
import json
import locale
import os
import re
import subprocess
import sys
import tempfile
import wave

sys.dont_write_bytecode = True  # nao deixar __pycache__ no repo
AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(AQUI)
NARRAR = os.path.join(PLUGIN, "scripts", "narrar.py")
spec = importlib.util.spec_from_file_location("narrar", NARRAR)
narrar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(narrar)

# ---- a) dividir_frases
dividir = narrar.dividir_frases
assert dividir("Olá. Tudo bem? Sim!") == ["Olá.", "Tudo bem?", "Sim!"]
assert dividir("O Sr. Silva e a Dra. Ana chegaram. Foi bom.") == ["O Sr. Silva e a Dra. Ana chegaram.", "Foi bom."]
assert dividir("O valor é 3.5 e depois 1.200,50 no total. Fim.") == ["O valor é 3.5 e depois 1.200,50 no total.", "Fim."]
assert dividir("A versão 2.0 saiu. Boa.") == ["A versão 2.0 saiu.", "Boa."]
assert dividir("Linha um\nLinha dois") == ["Linha um", "Linha dois"]
assert dividir("\n\n  Um   com   espaços.  \n\n   \nDois.\n") == ["Um com espaços.", "Dois."]
assert dividir("") == [] and dividir("  \n \n") == []
assert dividir("Bem... depois eu vou. Fim.") == ["Bem... depois eu vou.", "Fim."]
assert dividir("Comprei pão, leite etc. e tal. Fim.") == ["Comprei pão, leite etc. e tal.", "Fim."]
assert dividir("Comprei de tudo etc. Depois saí.") == ["Comprei de tudo etc.", "Depois saí."]  # limite documentado

# ---- b) formatar_tempo_srt
fmt = narrar.formatar_tempo_srt
assert fmt(0) == "00:00:00,000"
assert fmt(1.5) == "00:00:01,500"
assert fmt(61.001) == "00:01:01,001"
assert fmt(3725.25) == "01:02:05,250"
assert fmt(0.9996) == "00:00:01,000", fmt(0.9996)  # rola para o segundo seguinte, sem ",1000"
assert fmt(59.9996) == "00:01:00,000", fmt(59.9996)

# ---- c) montar_srt com duracoes inventadas
esperado = (
    "1\n00:00:00,000 --> 00:00:01,000\nfrase a\n\n"
    "2\n00:00:01,350 --> 00:00:03,350\nfrase b\n\n"
    "3\n00:00:03,700 --> 00:00:04,200\nfrase c\n"
)
srt = narrar.montar_srt(["frase a", "frase b", "frase c"], [1.0, 2.0, 0.5], 0.35)
assert srt == esperado, srt
assert srt.endswith("\n") and not srt.endswith("\n\n")

# ---- d) erros de configuracao: codigo 2, mensagem em PT-BR, sem traceback
RAIZ = tempfile.TemporaryDirectory(prefix="checar-narracao-")
SAIDA = os.path.join(RAIZ.name, "saida")


def rodar(args, env_extra=None, sem=(), cwd=None):
    env = {k: v for k, v in os.environ.items() if k not in ("PIPER_PYTHON", "PIPER_MODELO") and k not in sem}
    env.update(env_extra or {})
    return subprocess.run([sys.executable, "-I", NARRAR] + args, capture_output=True, env=env, timeout=120, cwd=cwd)


def deve_falhar(r, trecho):
    err = r.stderr.decode(locale.getpreferredencoding(False), errors="replace")  # saida do console, nao UTF-8
    assert r.returncode == 2, (r.returncode, err)
    assert "Traceback" not in err, err
    assert trecho in err, (trecho, err)


deve_falhar(rodar(["Oi.", "--saida", SAIDA]), "PIPER_PYTHON")
deve_falhar(rodar(["Oi.", "--saida", SAIDA], {"PIPER_PYTHON": sys.executable}), "PIPER_MODELO")
deve_falhar(rodar(["Oi.", "--saida", SAIDA], {"PIPER_PYTHON": sys.executable, "PIPER_MODELO": os.path.join(RAIZ.name, "nao-existe.onnx")}),
            "modelo de voz não existe")
deve_falhar(rodar(["Oi.", "--saida", SAIDA], {"PIPER_PYTHON": os.path.join(RAIZ.name, "nao-existe-python"), "PIPER_MODELO": "x.onnx"}),
            "Python do Piper não existe")
falso = os.path.join(RAIZ.name, "falso.onnx")
open(falso, "wb").close()
deve_falhar(rodar(["Oi.", "--saida", SAIDA], {"PIPER_PYTHON": sys.executable, "PIPER_MODELO": falso}), ".onnx.json")
open(falso + ".json", "wb").close()  # a partir daqui o ambiente e valido: so o isfinite pode recusar nan/inf
ambiente_ok = {"PIPER_PYTHON": sys.executable, "PIPER_MODELO": falso}
deve_falhar(rodar([], ambiente_ok), "informe o texto")
deve_falhar(rodar(["Oi.", "--arquivo", "x.txt", "--saida", SAIDA], ambiente_ok), "informe o texto")
deve_falhar(rodar(["Oi."], ambiente_ok), "--saida")
deve_falhar(rodar(["Oi.", "--saida", SAIDA, "--pausa", "-1"], ambiente_ok), "--pausa")
for opcao in ("--pausa=nan", "--pausa=inf", "--pausa=-inf", "--velocidade=nan", "--velocidade=inf"):
    deve_falhar(rodar(["Oi.", "--saida", SAIDA, opcao], ambiente_ok), opcao.split("=")[0])
assert not os.path.exists(SAIDA)  # erro de configuracao nao cria pasta

# ---- d2) Piper falso (um piper.py em tempdir, roda com 'python -m piper'): le linhas do stdin e grava um wav
# por linha com nome DESCENDENTE (prova que a ordem nao depende do nome), avisando 'Wrote' no stderr.
FALSO_DIR = os.path.join(RAIZ.name, "falso-piper")
os.mkdir(FALSO_DIR)
with open(os.path.join(FALSO_DIR, "piper.py"), "w", encoding="utf-8", newline="\n") as f:
    f.write('''import os, sys, wave
d = sys.argv[sys.argv.index("-d") + 1]
if not os.path.isfile(sys.argv[sys.argv.index("-m") + 1]):  # modelo relativo mal resolvido
    print("modelo nao achado", file=sys.stderr)
    sys.exit(4)
k = 0
for linha in sys.stdin.buffer:
    texto = linha.decode("utf-8").rstrip("\\r\\n")
    k += 1
    caminho = os.path.join(d, f"{9999 - k}.wav")
    with wave.open(caminho, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\\x01\\x00" * (100 * len(texto)))
    print(f"INFO:__main__:Wrote {caminho}", file=sys.stderr, flush=True)
    if os.environ.get("FALSO_MODO") == "falha_apos_1":
        print("falha simulada do piper falso", file=sys.stderr, flush=True)
        sys.exit(3)
''')
amb_falso = {"PIPER_PYTHON": sys.executable, "PIPER_MODELO": falso, "PYTHONPATH": FALSO_DIR}
PAUSA_F = 0.35
TEXTO_F = "Oi. Esta é uma frase bem mais longa do que a primeira, com várias palavras juntas. Frase média aqui."
frases_f = dividir(TEXTO_F)
assert len(frases_f) == 3, frases_f
NOMES_F = ["frase-001.wav", "frase-002.wav", "frase-003.wav"]


def frames_wav(caminho):
    with wave.open(caminho, "rb") as w:
        assert (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (22050, 2, 1)
        return w.getnframes()


# ---- b) falso feliz: ordem do texto, duracao proporcional ao tamanho, soma + 2 pausas, SRT consistente
PASTA_F = os.path.join(RAIZ.name, "saida-falso")
r = rodar([TEXTO_F, "--saida", PASTA_F, "--pausa", str(PAUSA_F)], amb_falso)
assert r.returncode == 0, r.stderr
assert sorted(os.listdir(PASTA_F)) == sorted(NOMES_F + ["narracao.wav", "narracao.srt", "roteiro.json"]), os.listdir(PASTA_F)
assert not [n for n in os.listdir(PASTA_F) if n.startswith(".narrar-")]
frames = [frames_wav(os.path.join(PASTA_F, n)) for n in NOMES_F]
assert frames == [100 * len(fr) for fr in frases_f], (frames, frases_f)  # cada arquivo e a frase certa
pausa_frames = round(PAUSA_F * 22050)
assert frames_wav(os.path.join(PASTA_F, "narracao.wav")) == sum(frames) + 2 * pausa_frames
durs_f = [n / 22050 for n in frames]
with open(os.path.join(PASTA_F, "roteiro.json"), encoding="utf-8") as f:
    rot = json.load(f)
assert [i["frase"] for i in rot] == frases_f and [i["arquivo"] for i in rot] == NOMES_F, rot
ini_esp = [sum(durs_f[:k]) + k * pausa_frames / 22050 for k in range(3)]
assert all(abs(i["inicio"] - e) <= 0.0015 and abs(i["fim"] - e - d) <= 0.0015
           for i, e, d in zip(rot, ini_esp, durs_f)), rot
with open(os.path.join(PASTA_F, "narracao.srt"), encoding="utf-8") as f:
    assert f.read() == narrar.montar_srt(frases_f, durs_f, pausa_frames / 22050)

# ---- c) saida antiga intacta quando o Piper falha depois de gerar parte
PASTA_C = os.path.join(RAIZ.name, "saida-antiga")
os.mkdir(PASTA_C)
antigos = {"frase-001.wav": b"wav antigo 1", "narracao.wav": b"narracao antiga", "narracao.srt": b"srt antigo",
           "roteiro.json": b"[]", "alheio.txt": b"nao e da skill"}
for nome, dados in antigos.items():
    with open(os.path.join(PASTA_C, nome), "wb") as f:
        f.write(dados)
r = rodar([TEXTO_F, "--saida", PASTA_C], dict(amb_falso, FALSO_MODO="falha_apos_1"))
err = r.stderr.decode(locale.getpreferredencoding(False), errors="replace")
assert r.returncode == 1 and "Traceback" not in err and "falha simulada" in err, (r.returncode, err)
assert sorted(os.listdir(PASTA_C)) == sorted(antigos), os.listdir(PASTA_C)  # nada de .narrar-*, nem meia saida
for nome, dados in antigos.items():
    with open(os.path.join(PASTA_C, nome), "rb") as f:
        assert f.read() == dados, nome

# variante feliz sobre pasta antiga com sobra: frase-009 some, o alheio fica, o resto reflete a nova execucao
with open(os.path.join(PASTA_C, "frase-009.wav"), "wb") as f:
    f.write(b"sobra")
r = rodar([TEXTO_F, "--saida", PASTA_C, "--pausa", str(PAUSA_F)], amb_falso)
assert r.returncode == 0, r.stderr
assert sorted(os.listdir(PASTA_C)) == sorted(NOMES_F + ["narracao.wav", "narracao.srt", "roteiro.json", "alheio.txt"]), os.listdir(PASTA_C)
with open(os.path.join(PASTA_C, "alheio.txt"), "rb") as f:
    assert f.read() == b"nao e da skill"
assert [frames_wav(os.path.join(PASTA_C, n)) for n in NOMES_F] == frames
with open(os.path.join(PASTA_C, "roteiro.json"), encoding="utf-8") as f:
    assert [i["frase"] for i in json.load(f)] == frases_f

# ---- g) caminhos relativos (o uso comum): --saida e --modelo relativos, cwd = tempdir
r = rodar(["Oi. Tudo bem aqui.", "--saida", "saida-rel", "--modelo", os.path.basename(falso)], {k: v for k, v in amb_falso.items() if k != "PIPER_MODELO"}, cwd=RAIZ.name)
assert r.returncode == 0, r.stderr.decode(errors="replace")
assert sorted(os.listdir(os.path.join(RAIZ.name, "saida-rel"))) == sorted(
    ["frase-001.wav", "frase-002.wav", "narracao.wav", "narracao.srt", "roteiro.json"])

# ---- h) falha NA PUBLICACAO (os.replace): frase-002.wav e uma pasta no destino -> codigo 1, aviso de saida
# parcial, sem Traceback, sem .narrar-*, roteiro.json (o ultimo a ser trocado) e narracao.wav antigos intactos
PASTA_H = os.path.join(RAIZ.name, "saida-publicacao")
os.makedirs(os.path.join(PASTA_H, "frase-002.wav"))
for nome in ("narracao.wav", "roteiro.json"):
    with open(os.path.join(PASTA_H, nome), "wb") as f:
        f.write(b"antigo " + nome.encode())
r = rodar([TEXTO_F, "--saida", PASTA_H], amb_falso)
err = r.stderr.decode(locale.getpreferredencoding(False), errors="replace")
assert r.returncode == 1 and "Traceback" not in err and "parcial" in err, (r.returncode, err)
assert not [n for n in os.listdir(PASTA_H) if n.startswith(".narrar-")], os.listdir(PASTA_H)
assert os.path.isdir(os.path.join(PASTA_H, "frase-002.wav"))
for nome in ("narracao.wav", "roteiro.json"):
    with open(os.path.join(PASTA_H, nome), "rb") as f:
        assert f.read() == b"antigo " + nome.encode(), nome

# ---- e) auditoria: nenhum script da skill importa o piper (ele roda como processo separado)
IMPORTA_PIPER = re.compile(r"^\s*(import|from)\s+piper\b", re.M)
scripts = glob.glob(os.path.join(PLUGIN, "scripts", "*.py"))
assert scripts, "nenhum script encontrado"
for caminho in scripts:
    with open(caminho, encoding="utf-8") as f:
        assert not IMPORTA_PIPER.search(f.read()), f"{caminho} importa piper"

# ---- f) real (opcional)
if "--real" in sys.argv:
    py, modelo = os.environ.get("PIPER_PYTHON", ""), os.environ.get("PIPER_MODELO", "")
    if not (os.path.isfile(py) and os.path.isfile(modelo)):
        print("real: pulado, defina PIPER_PYTHON e PIPER_MODELO")
        sys.exit(0)
    TEXTO = ("Pronto. Esta segunda frase é bem mais longa porque reúne muitas palavras para o áudio durar "
             "claramente mais do que as outras duas frases do texto. Esta aqui é média, com oito palavras.")
    PAUSA = 0.35
    frases = dividir(TEXTO)
    assert len(frases) == 3, frases
    with tempfile.TemporaryDirectory(prefix="checar-narracao-real-") as pasta:
        r = rodar([TEXTO, "--saida", pasta, "--pausa", str(PAUSA)], dict(os.environ))
        assert r.returncode == 0, r.stderr

        def info(nome):
            with wave.open(os.path.join(pasta, nome), "rb") as w:
                return (w.getframerate(), w.getsampwidth(), w.getnchannels()), w.getnframes() / w.getframerate()

        nomes = ["frase-001.wav", "frase-002.wav", "frase-003.wav"]
        assert sorted(n for n in os.listdir(pasta) if n.startswith("frase-")) == nomes
        infos = [info(n) for n in nomes]
        assert all(i[0] == (22050, 2, 1) for i in infos), infos
        durs = [i[1] for i in infos]
        # a ordem das duracoes bate com a dos tamanhos: cada wav e a frase certa
        assert sorted(range(3), key=lambda i: len(frases[i])) == sorted(range(3), key=lambda i: durs[i]), (frases, durs)
        assert durs[0] < durs[2] < durs[1], durs
        geral, dur_geral = info("narracao.wav")
        assert geral == (22050, 2, 1), geral
        assert abs(dur_geral - (sum(durs) + 2 * PAUSA)) <= 0.05, (dur_geral, durs)

        def seg(h, m, s, ms):
            return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000

        with open(os.path.join(pasta, "narracao.srt"), "rb") as f:
            bruto = f.read()
        assert not bruto.startswith(b"\xef\xbb\xbf") and bruto.endswith(b"\n")
        blocos = bruto.decode("utf-8").strip("\n").split("\n\n")
        assert len(blocos) == 3, blocos
        tempos = []
        for k, bloco in enumerate(blocos):
            m = re.fullmatch(r"(\d+)\n(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})\n(.+)", bloco)
            assert m, bloco
            assert int(m.group(1)) == k + 1 and m.group(10) == frases[k]
            ini, fim = seg(*m.groups()[1:5]), seg(*m.groups()[5:9])
            assert abs((fim - ini) - durs[k]) <= 0.05, (k, ini, fim, durs[k])
            tempos.append((ini, fim))
        assert all(tempos[k][0] < tempos[k + 1][0] and tempos[k][1] <= tempos[k + 1][0] for k in range(2)), tempos
        assert abs(tempos[-1][1] - dur_geral) <= 0.05, (tempos[-1][1], dur_geral)

        with open(os.path.join(pasta, "roteiro.json"), encoding="utf-8") as f:
            roteiro = json.load(f)
        assert len(roteiro) == 3
        for k, item in enumerate(roteiro):
            assert set(item) == {"frase", "arquivo", "inicio", "fim"}, item
            assert item["frase"] == frases[k] and item["arquivo"] == nomes[k]
            assert os.path.isfile(os.path.join(pasta, item["arquivo"]))
            assert abs(item["inicio"] - tempos[k][0]) <= 0.0015 and abs(item["fim"] - tempos[k][1]) <= 0.0015, (item, tempos[k])
    print(f"real: frases {[round(d, 3) for d in durs]} s, soma {sum(durs):.3f} s, "
          f"narracao.wav {dur_geral:.3f} s, fim do ultimo bloco SRT {tempos[-1][1]:.3f} s")

RAIZ.cleanup()
print("ok")
