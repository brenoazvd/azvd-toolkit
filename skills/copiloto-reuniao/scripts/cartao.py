"""Cartoes da reuniao. Sempre com --pasta DIR (pasta de trabalho, fora da pasta do plugin):
  python -I cartao.py --pasta DIR --iniciar
  python -I cartao.py --pasta DIR TIPO "texto" ["fonte"] [--validade MIN]
  python -I cartao.py --pasta DIR --pendentes | --listar | --limpar
  python -I cartao.py --pasta DIR --feito ID ["resposta curta"] | --tirar ID [ID...]
  python -I cartao.py --pasta DIR --pauta "item" ["item" ...] | --coberto N [N...]
TIPO: PERGUNTE, RESPONDA, NUMERO, ATENCAO, DECIDIDO, ACAO, IDEIA (com ou sem acento, qualquer caixa).
Estado em DIR/cartoes.json (gravacao atomica); o painel DIR/index.html le o arquivo a cada 2 s.
Chamar uma vez por vez: nao ha trava entre chamadas."""
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unicodedata
from datetime import datetime, timedelta

AQUI = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(AQUI)  # pasta do plugin: pai de scripts/
TIPOS = ("PERGUNTE", "RESPONDA", "NÚMERO", "ATENÇÃO", "DECIDIDO", "AÇÃO", "IDEIA")
PENDENTES = ("PERGUNTE", "RESPONDA", "AÇÃO")
MAX_PALAVRAS = 14
PORTA = 8765


class Erro(Exception):
    def __init__(self, msg, cod=2):
        super().__init__(msg)
        self.cod = cod


def agora():
    return datetime.now().astimezone()


_AGORA = agora  # main() tem o parametro "agora"; este alias guarda o relogio real


def sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def normalizar(s):
    s = sem_acento(s).lower()
    return " ".join(re.sub(r"[\W_]+", " ", s).split())


def expirado(c, agora):
    try:
        exp = datetime.fromisoformat(c["expira"]).astimezone()
    except (KeyError, TypeError, ValueError):
        return False
    return agora >= exp


def ler(arq):
    try:
        with open(arq, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("cartoes"), list):
            if not isinstance(d.get("pauta"), list):
                d["pauta"] = []
            return d
    except FileNotFoundError:
        return {"cartoes": [], "pauta": []}
    except (OSError, ValueError):
        pass
    print("AVISO: cartoes.json ilegivel, tratado como vazio (a leitura nao sobrescreve)", file=sys.stderr)
    return {"cartoes": [], "pauta": []}


def gravar(arq, d, t):
    d["atualizado"] = t.isoformat(timespec="seconds")
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(arq), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        for i in range(10):  # Windows recusa replace enquanto o servidor le o arquivo
            try:
                os.replace(tmp, arq)
                return
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(0.1)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    # ponytail: ler-alterar-gravar sem trava; duas chamadas simultaneas podem perder uma escrita.
    # A skill manda uma chamada por vez. Se virar problema, trava por arquivo (msvcrt/fcntl).


def tipo_valido(t):
    return {sem_acento(x): x for x in TIPOS}.get(sem_acento(t.strip().upper()))


def cortar(texto, o):
    p = texto.split()
    if len(p) > MAX_PALAVRAS:
        print(f"AVISO: {o} com {len(p)} palavras, cortado em {MAX_PALAVRAS}", file=sys.stderr)
        p = p[:MAX_PALAVRAS]
        p[-1] += "…"  # quem lê de relance vê que foi cortado; colado na palavra, segue em 14
    return " ".join(p)


def tirar_opcao(a, nome):
    """Remove 'nome VALOR' de a (em qualquer posicao); devolve (valor ou None, resto)."""
    if nome not in a:
        return None, a
    i = a.index(nome)
    if i + 1 >= len(a):
        raise Erro(f"{nome} precisa de um valor")
    return a[i + 1], a[:i] + a[i + 2:]


def inteiros(vals):
    try:
        return [int(x) for x in vals]
    except ValueError:
        raise Erro("esperava numeros inteiros, recebi: " + " ".join(vals))


def dentro_do_plugin(pasta):
    p = os.path.normcase(os.path.realpath(pasta))
    q = os.path.normcase(os.path.realpath(PLUGIN))
    try:
        return os.path.commonpath([p, q]) == q
    except ValueError:  # discos diferentes no Windows
        return False


def iniciar(pasta, arq, t):
    painel = os.path.join(PLUGIN, "painel", "index.html")
    if not os.path.isfile(painel):
        raise Erro("painel/index.html nao encontrado em " + PLUGIN)
    os.makedirs(pasta, exist_ok=True)
    if not os.path.exists(arq):  # idempotente: nao apaga estado existente
        gravar(arq, {"cartoes": [], "pauta": []}, t)
    shutil.copyfile(painel, os.path.join(pasta, "index.html"))
    alvo = f'"{pasta}"' if " " in pasta else pasta
    print(f"pronto em {pasta}. Servir (so local):")
    print(f"python -I -m http.server {PORTA} --bind 127.0.0.1 --directory {alvo}")


def novo_cartao(a, arq, t, validade):
    if not 2 <= len(a) <= 3:
        raise Erro(__doc__)
    tipo = tipo_valido(a[0])
    if not tipo:
        raise Erro(f"tipo invalido: {a[0]!r}. Use: {', '.join(TIPOS)}")
    texto = cortar(a[1], "texto")
    if not texto:
        raise Erro("texto vazio")
    if validade is not None:
        try:
            minutos = int(validade)
        except ValueError:
            minutos = 0
        if minutos <= 0:
            raise Erro(f"--validade deve ser inteiro > 0 (minutos), recebi {validade!r}")
    d = ler(arq)
    chave = normalizar(texto)
    for c in d["cartoes"]:  # abertos ou respondidos barram; vencidos nao (a atencao pode voltar)
        if (c.get("feito") or not expirado(c, t)) and normalizar(c.get("texto", "")) == chave:
            print(f"duplicado de {c['id']}")
            return 0
    # id nunca é reaproveitado depois de --tirar: um --feito antigo não pode cair em cartão novo (teste real de 02/12)
    novo_id = max([d.get("ultimo_id", 0)] + [c["id"] for c in d["cartoes"]]) + 1
    d["ultimo_id"] = novo_id
    c = {"id": novo_id, "hora": t.strftime("%H:%M"), "tipo": tipo, "texto": texto,
         "fonte": a[2].strip() if len(a) == 3 else ""}
    if validade is not None:
        c["expira"] = (t + timedelta(minutes=minutos)).isoformat(timespec="seconds")
    d["cartoes"].append(c)
    gravar(arq, d, t)
    print(f"cartao {novo_id} gravado ({tipo})")
    return 0


def main(argv, agora=None):
    t = (agora or _AGORA()).astimezone()
    try:
        return _executar(list(argv), t)
    except Erro as e:
        print(f"ERRO: {e}", file=sys.stderr)
        return e.cod


def _executar(a, t):
    if a[:1] in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    pasta, a = tirar_opcao(a, "--pasta")
    if pasta is None:
        raise Erro("--pasta DIR e obrigatoria em todo comando")
    validade, a = tirar_opcao(a, "--validade")
    if dentro_do_plugin(pasta):
        raise Erro("--pasta nao pode ser a pasta do plugin nem ficar dentro dela")
    arq = os.path.join(pasta, "cartoes.json")
    if a and a[0] == "--iniciar":
        iniciar(pasta, arq, t)
        return 0
    if not a:
        raise Erro(__doc__)
    if not os.path.isfile(arq):
        raise Erro(f"{arq} nao existe: rode --iniciar primeiro")
    cmd, resto = a[0], a[1:]
    if cmd == "--limpar":
        gravar(arq, {"cartoes": [], "pauta": []}, t)
        print("cartoes e pauta zerados")
    elif cmd == "--listar":
        d = ler(arq)
        for c in d["cartoes"]:
            print(f'{c["id"]:>3} {c["hora"]} {c["tipo"]:<8} {c["texto"]}' + (f' [{c["fonte"]}]' if c.get("fonte") else "")
                  + (" (respondido)" if c.get("feito") else "") + (" (expirado)" if expirado(c, t) else "")
                  + (f' -> {c["resposta"]}' if c.get("resposta") else ""))
        for i, p in enumerate(d["pauta"], 1):
            print(f'[{"x" if p.get("coberto") else " "}] {i} {p.get("texto", "")}')
        if not d["cartoes"] and not d["pauta"]:
            print("vazio")
    elif cmd == "--pendentes":
        d = ler(arq)
        ls = [f'{c["id"]} {c["tipo"]} {c["texto"]}' for c in d["cartoes"]
              if c.get("tipo") in PENDENTES and not c.get("feito") and not expirado(c, t)]
        print("\n".join(ls) if ls else "nenhum pendente")
    elif cmd == "--feito":
        if not 1 <= len(resto) <= 2:
            raise Erro('uso: --feito ID ["resposta curta"]')
        (i,) = inteiros(resto[:1])
        d = ler(arq)
        c = next((c for c in d["cartoes"] if c.get("id") == i), None)
        if not c:
            raise Erro(f"cartao {i} nao existe", 1)
        c["feito"] = True
        if len(resto) == 2 and resto[1].strip():
            c["resposta"] = cortar(resto[1], "resposta")
        gravar(arq, d, t)
        print(f"cartao {i} marcado como respondido")
    elif cmd == "--tirar":
        if not resto:
            raise Erro("uso: --tirar ID [ID...]")
        ids = set(inteiros(resto))
        d = ler(arq)
        achados = {c.get("id") for c in d["cartoes"]} & ids
        d["cartoes"] = [c for c in d["cartoes"] if c.get("id") not in ids]
        gravar(arq, d, t)
        faltam = sorted(ids - achados)
        print(f"{len(achados)} cartao(oes) tirado(s)" + (f"; nao achados: {faltam}" if faltam else ""))
    elif cmd == "--pauta":
        itens = [x.strip() for x in resto if x.strip()]
        if not itens:
            raise Erro('uso: --pauta "item" ["item" ...]')
        d = ler(arq)
        d["pauta"] = [{"texto": x, "coberto": False} for x in itens]
        gravar(arq, d, t)
        print(f"pauta com {len(itens)} item(ns)")
    elif cmd == "--coberto":
        if not resto:
            raise Erro("uso: --coberto N [N...]")
        ns = inteiros(resto)
        d = ler(arq)
        ruins = [n for n in ns if not 1 <= n <= len(d["pauta"])]
        if ruins:
            raise Erro(f"posicao fora da pauta ({len(d['pauta'])} item(ns)): {ruins}", 1)
        for n in ns:
            d["pauta"][n - 1]["coberto"] = True
        gravar(arq, d, t)
        print(f"{len(set(ns))} item(ns) da pauta cobertos")
    else:
        return novo_cartao(a, arq, t, validade)
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        _s.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
