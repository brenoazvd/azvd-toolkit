# Montagem: juntar a narração ao vídeo com ffmpeg

Cada receita traz o comando e o que conferir. Nomes genéricos: `video.mp4`, `narracao.wav`, `narracao.srt`, `roteiro.json`, `frase-001.wav`.
Todas foram rodadas com o ffmpeg 9 (build essentials) num vídeo sintético de 8 s e uma narração de 6,3 s. Rode na pasta dos arquivos, sem caminho absoluto.

Regras para todas:

- **Confira sempre com `ffprobe`**: duração e streams do arquivo novo (`ffprobe -v error -show_entries format=duration -of csv=p=0 saida.mp4`).
- **A duração da narração define o fim do vídeo** quando se usa `-shortest`: o vídeo é cortado quando a voz acaba. Para manter o vídeo inteiro, preencha o áudio com silêncio (`-af apad`, receita 1b).
- **Sincronia: `-itsoffset` ou `adelay`, nunca os dois** na mesma frase: o atraso soma e a voz sai fora do ponto.
- Áudio, vídeo, legenda (srt) e `roteiro.json` gerados ficam na pasta de trabalho, **fora do repo** e nunca em git. No seu projeto, ponha `*.wav`, `*.srt`, `roteiro.json` e os `.mp4` gerados no seu `.gitignore`.
- Leia ou ouça a legenda e a fala antes de publicar: a voz e o roteiro erram, e o vídeo público não se recolhe.

## 1. Trocar o áudio do vídeo pela narração

1a. O vídeo termina quando a narração termina:

```
ffmpeg -y -i video.mp4 -i narracao.wav -map 0:v -map 1:a -c:v copy -c:a aac -shortest saida1.mp4
```

1b. O vídeo fica inteiro, com silêncio depois da voz:

```
ffmpeg -y -i video.mp4 -i narracao.wav -map 0:v -map 1:a -c:v copy -c:a aac -af apad -shortest saida1b.mp4
```

O que conferir: `ffprobe` mostra um stream de vídeo e um de áudio (`-show_entries stream=codec_type,codec_name`); a duração é a da narração em 1a e a do vídeo em 1b; o áudio original sumiu.

## 2. Misturar a narração com a trilha original, em volume baixo

```
ffmpeg -y -i video.mp4 -i narracao.wav -filter_complex "[0:a]volume=0.2[trilha];[1:a]volume=1.0[voz];[trilha][voz]amix=inputs=2:duration=first:normalize=0[a]" -map 0:v -map "[a]" -c:v copy -c:a aac saida2.mp4
```

`normalize=0` existe do ffmpeg 7 em diante. Em versão anterior, tire `normalize=0` e acrescente `,volume=2` depois do `amix` (o `amix` divide o nível pelo número de entradas).

O que conferir: duração igual à do vídeo (`duration=first` segue a trilha original); a voz audível sobre a trilha: ouça, ou meça com `ffmpeg -i saida2.mp4 -af volumedetect -f null -` no trecho com voz e no trecho só com trilha (`-ss` perto do fim). Se a trilha cobrir a voz, baixe `0.2` para `0.1`.

## 3. Queimar a legenda no vídeo

```
ffmpeg -y -i video.mp4 -vf "subtitles=narracao.srt:force_style='FontSize=18,Outline=1'" -c:a copy saida3.mp4
```

No Windows, o filtro `subtitles` quebra com caminho absoluto (os `:` e as barras exigem escape): **rode na pasta dos arquivos e use o nome relativo**, como acima.

O que conferir: extraia um quadro no tempo de uma frase (`ffmpeg -y -ss 1 -i saida3.mp4 -frames:v 1 quadro.png`) e olhe a imagem: legenda legível, dentro da tela, sem corte. Leia o texto contra o roteiro.

## 4. Anexar a legenda como faixa (sem queimar)

```
ffmpeg -y -i video.mp4 -i narracao.srt -map 0 -map 1 -c copy -c:s mov_text -metadata:s:s:0 language=por saida4.mp4
```

`mov_text` é o formato de legenda do mp4; em `.mkv` use `-c:s srt`.

O que conferir: `ffprobe -v error -show_entries stream=index,codec_type,codec_name -of csv=p=0 saida4.mp4` lista um stream `subtitle` com `mov_text`. O player precisa ligar a faixa.

## 5. Alinhar cada frase a um momento do vídeo

O `roteiro.json` traz, por frase, o arquivo (`frase-NNN.wav`) e o `inicio` em segundos. Edite o `inicio` para o momento do vídeo em que a frase deve começar e converta para milissegundos:

```
python -c "import json;[print(f['arquivo'], round(f['inicio']*1000)) for f in json.load(open('roteiro.json'))]"
```

Com os valores já editados (no exemplo, 1500 e 4200 ms), cada frase entra atrasada com `adelay` e as duas se juntam:

```
ffmpeg -y -i video.mp4 -i frase-001.wav -i frase-002.wav -filter_complex "[1:a]adelay=1500:all=1[a1];[2:a]adelay=4200:all=1[a2];[a1][a2]amix=inputs=2:duration=longest:normalize=0[voz]" -map 0:v -map "[voz]" -c:v copy -c:a aac saida5.mp4
```

`all=1` aplica o mesmo atraso a todos os canais (serve para áudio mono e estéreo). Uma frase a mais: um `-i` novo, outro `adelay` e `inputs=` com o novo total.

O que conferir: duração coerente (a do vídeo, pois o vídeo é copiado); o primeiro som sai no instante pedido: `ffmpeg -i saida5.mp4 -af silencedetect=noise=-40dB:d=0.3 -f null -` mostra o fim do primeiro silêncio em `atraso + silêncio inicial da própria frase`. A frase tem uns 0,2 s de silêncio no começo: veja o valor dela sozinha (`ffmpeg -i frase-001.wav -af silencedetect=noise=-40dB:d=0.1 -f null -`, 0,24 s no teste) e some ao atraso (1,5 + 0,24 = 1,74 s medido; a segunda frase, 4,2 + 0,22 = 4,42 s). Ouça o ponto da segunda frase contra a imagem.

## 6. Som de clique opcional

Gere um clique curto (1 kHz, 50 ms) e coloque no instante com `adelay`:

```
ffmpeg -y -f lavfi -i "sine=frequency=1000:duration=0.05" -af "afade=t=out:st=0.03:d=0.02,volume=0.5" clique.wav
ffmpeg -y -i video.mp4 -i narracao.wav -i clique.wav -filter_complex "[2:a]adelay=7500:all=1[c];[1:a][c]amix=inputs=2:duration=longest:normalize=0[a]" -map 0:v -map "[a]" -c:v copy -c:a aac saida6.mp4
```

Troque `7500` pelo instante do clique em ms. No exemplo ele cai depois do fim da fala (narração de 7 s ou menos, vídeo de 8 s), para aparecer sozinho na conferência.

O que conferir: `ffmpeg -i saida6.mp4 -af silencedetect=noise=-40dB:d=0.3 -f null -` mostra o clique logo após o silêncio que segue a voz (`silence_end` perto de 7,5 s); ouça para ver se o clique não cobre a fala quando cair no meio dela.
