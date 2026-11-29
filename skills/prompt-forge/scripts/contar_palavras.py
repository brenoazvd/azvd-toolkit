"""Conta as palavras de um prompt sem caminhos e URLs (o teto da prompt-forge não conta endereço).
Uso: python contar_palavras.py prompt.txt   (ou texto pela entrada padrão; --teste roda a autoverificação)"""
import re
import sys

ENDERECO = re.compile(
    r'https?://\S+'                      # URL
    r'|"[^"]*[\\/][^"]*"'                # caminho entre aspas (pode ter espaço)
    r'|[A-Za-z]:[\\/]\S+'                # caminho do Windows sem aspas
    r'|(?<!\w)/(?:[\w.-]+/)+[\w.-]*'     # caminho com barras (/docs/k/x.md)
)


def contar(texto):
    return len(texto.split()), len(ENDERECO.sub(' ', texto).split())


if __name__ == '__main__':
    if sys.argv[1:] == ['--teste']:
        exemplo = 'Leia "C:\\Pasta X\\a b.xlsx" e https://ex.com/a?b=1 em /docs/k/x.md agora.'
        assert contar(exemplo) == (9, 4), contar(exemplo)
        print('ok')
        sys.exit()
    texto = open(sys.argv[1], encoding='utf-8').read() if len(sys.argv) > 1 else sys.stdin.read()
    total, sem = contar(texto)
    print(f'total: {total} | sem caminhos e URLs: {sem}')
