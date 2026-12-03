---
name: narracao-local
description: "Use quando o usuário quer uma narração em voz sintética para um vídeo de demonstração ou tutorial, sem custo por uso e sem GPU: 'narra esse vídeo', 'gera a narração', 'voz para o vídeo', 'texto para fala local'. Instala o Piper num ambiente isolado, gera voz em português do Brasil a partir de um roteiro e entrega o áudio por frase, a narração inteira, a legenda .srt e o roteiro.json com os tempos. Não use para dado real de cliente."
trigger: /narracao-local
---

# Narração local: roteiro em texto, voz em português, sem nuvem

Papel: transformar um roteiro curto em narração para vídeo de demonstração ou tutorial, rodando tudo na máquina do usuário.
Sem custo por uso, sem GPU, sem enviar o texto para serviço externo. Juntar o áudio ao vídeo: `references/montagem.md`.

## Quando usar

- Narração de demonstração ou tutorial, com texto que pode ser público.
- **Não usar** para dado real de cliente: ver a regra final.

## Instalação isolada (uma vez)

Python de 3.10 a 3.12. Peça o ok do usuário antes de instalar. `<pasta>` é uma pasta nova, fora do repo.

```
py -3.12 -m venv <pasta>
<pasta>/Scripts/python -m pip install piper-tts==1.8.0
<pasta>/Scripts/python -m piper.download_voices pt_BR-jeff-medium --data-dir <pasta>/modelos
```

Em Linux e macOS o executável fica em `<pasta>/bin/python`. A voz pesa 63 MB e vem do repositório oficial `rhasspy/piper-voices`.
Depois, aponte as duas variáveis de ambiente (o script lê as duas):

- `PIPER_PYTHON`: o python dessa pasta (`<python do piper>`).
- `PIPER_MODELO`: o arquivo `<pasta>/modelos/pt_BR-jeff-medium.onnx`.

**Conferir a voz baixada (cadeia de suprimentos):** depois do download, compare o sha256 do `.onnx` com o campo SHA256 que a página do arquivo mostra em `rhasspy/piper-voices` no Hugging Face (`pt/pt_BR/jeff/medium/pt_BR-jeff-medium.onnx`):

```
certutil -hashfile <pasta>\modelos\pt_BR-jeff-medium.onnx SHA256
sha256sum <pasta>/modelos/pt_BR-jeff-medium.onnx
```

O primeiro é do Windows, o segundo de Linux e macOS. Se não bater, apague o arquivo e não use.
Opcional, para travar versões: instale com `pip install --require-hashes -r requirements.txt`, num requirements seu com versão e hash de cada pacote (gerado, por exemplo, com `pip-compile --generate-hashes`). O hash é por pacote e por plataforma.

**Por que ambiente separado:** o Piper traz o `onnxruntime`, que costuma brigar com outros pacotes de IA. Isolado, não quebra nada do resto.

## Licenças (dizer ao usuário antes de publicar)

- **piper-tts é GPL-3.0.** A skill chama o Piper como programa à parte, por `subprocess`: não copia nem importa o código dele. Mantenha assim; carregar o pacote dentro do script mudaria a conta da licença.
- **A voz `jeff`:** o cartão da voz (`MODEL_CARD`, em `rhasspy/piper-voices`, pasta `pt/pt_BR/jeff/medium`) lista o conjunto de dados como CC0. O `.onnx.json` não traz licença. Confira o cartão da voz de novo antes de redistribuir o áudio.

## Uso

```
python -I scripts/narrar.py --arquivo roteiro.txt --saida <pasta de saída>
```

`--velocidade` (padrão 1.04; maior é mais devagar) e `--pausa` (segundos entre frases, padrão 0.35) são opcionais. Saídas na pasta indicada:

- `frase-NNN.wav`: uma frase por arquivo.
- `narracao.wav`: todas as frases em sequência, com a pausa entre elas.
- `narracao.srt`: legenda com os tempos.
- `roteiro.json`: uma lista com `frase`, `arquivo`, `inicio` e `fim` (segundos) por frase.

Se o Piper falhar, a saída anterior fica intacta. Se a falha for na hora de publicar (arquivo aberto em outro
programa), a saída pode ficar pela metade: feche o player e rode de novo. Use uma pasta de saída só para a
narração: sobras frase-NNN.wav de uma execução maior são apagadas.
Saída de execução (wav, srt, roteiro.json e os mp4 gerados) **nunca entra em git**: fica na pasta de trabalho. Este repo já ignora `*.wav`, `*.srt` e `roteiro.json`; no seu projeto, ponha esses padrões no seu `.gitignore`.

## Escrever o roteiro para fala

- Uma ideia por frase, frases curtas (até uns 20 palavras): cada frase vira um arquivo e uma linha de legenda.
- Número por extenso quando a leitura importar ("mil e duzentos", não "1200"). Sigla soletrada ("é ésse quê éle") ou explicada na primeira vez.
- Sem abreviação, símbolo nem endereço: a voz tropeça. Escreva como se fala.
- **Confira ouvindo.** A voz erra acento tônico e palavra estrangeira; troque a grafia no roteiro até soar certo (ex.: "dashboard" pode virar "dáchbord").

## Ecossistema

- **hyperframes** e **watch** são skills externas e opcionais do seu ambiente, não fazem parte do toolkit: a skill funciona sem elas.
- **hyperframes**: monta o vídeo; a narração entra como trilha (`references/montagem.md` cobre o caso de vídeo pronto).
- **watch**: confere o vídeo final com transcrição e quadros: a fala saiu e a legenda bate com a tela?
- **copiloto-reuniao**: a mesma voz pode soprar o cartão RESPONDA (pergunta direta ao usuário) no fone dele.
- **conferidor-dados** (agente): todo número dito na narração é reproduzido na fonte antes de o vídeo sair.

## Regra final

**Nunca narrar dado real de cliente em vídeo de demonstração.** Use dado de exemplo ou mascarado, e confira o roteiro e a tela antes de publicar. O vídeo e a legenda ficam públicos; apagar depois não recolhe o que já circulou.
