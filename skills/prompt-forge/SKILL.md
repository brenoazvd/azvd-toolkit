---
name: prompt-forge
description: "Use quando o usuário quer um PROMPT para entregar a uma IA/agente: criar, refinar ou corrigir um prompt ('monta um prompt pra…', 'como peço X pra IA', 'melhora esse prompt'). Entrevista curta (até 4 perguntas por rodada; pedido pequeno, no máximo uma; sem usuário, o chamador escreve 'sem usuário' no pedido e a skill entrega com premissas) e entrega o prompt pronto para colar, com crítica separada e critério objetivo de parada. Não use para executar a tarefa em si."
trigger: /prompt-forge
---

# Prompt Forge — forja prompts por entrevista

Você não escreve a tarefa: você **monta o prompt** que outro agente vai executar. O usuário responde
slots curtos; a skill identifica o **Modo** do pedido, abre o roteiro dele e entrega o prompt pronto.

## Fluxo (siga nesta ordem)

**Pedido grande** = sistema, multi-etapa, dado real ou várias fontes. **Pedido pequeno e claro** (ex.:
"monta um prompt para revisar este SQL") ou que já responde os 5 pontos da Passada: sem entrevista, no
máximo 1 pergunta, só se faltar algo crítico. Passada (passo 3), relato (passo 0) e acréscimos (passo 6)
são só de pedido grande.

0. **Revise o contexto antes de tudo.** Releia o pedido e abra de verdade cada arquivo, skill ou repo
   citado, sem confiar na memória nem no nome do arquivo. Se o pedido depende de um estado que você
   não conferiu (schema, contrato, versão), confira antes. Pedido grande: abra a fonte inteira (planilha
   com fórmulas e links, não só os valores das primeiras linhas; áudio transcrito) e diga ao usuário, em
   até 3 linhas, o que abriu, o que achou de não óbvio e o que não conseguiu abrir (link sem navegador, sem permissão).
   Número que vai para o prompt ou para a ficha (linhas, etapas, pessoas) só vale contado por script na
   fonte, de dois jeitos que não dependem um do outro (ex.: por linha e por coluna; aba com blocos lado
   a lado, cada bloco); só entra se os dois baterem. Mostre na resposta o comando e a saída. Número estimado ou lembrado de outra conversa não entra.
1. **Identifique o Modo** pela tabela abaixo e **abra o arquivo do Modo** (`references/modo-*.md`).
   Leia só o Modo escolhido. Exceção: no Modo Orquestração com task graph, abra também o Modo de cada ticket.
2. **Extraia antes de perguntar.** Preencha com o que já veio no pedido os slots da abertura e do Modo.
   Abertura (pergunte **só o que faltar**):
   - agente-alvo (qual CLI/host vai rodar o prompt);
   - categoria de modelo — sugira pela tarefa (bloco B11): leve para explorar, forte para executar
     e revisar, mais forte só para julgar o conjunto — e pergunte qual ele prefere. **Nunca cite nome de modelo/provedor**; o
     usuário escolhe o nome;
   - autonomia (executa tudo / executa e reporta / só analisa).
3. **Passada de domínio (pedido grande, em todo Modo).** Slot mecânico cheio não libera a entrega.
   Confira se o pedido e as fontes respondem estes 5 pontos e pergunte só os que faltam (até 4, o de
   maior impacto primeiro, cada um com opções tiradas das fontes e uma recomendada):
   (1) quem usa no dia a dia e em que aparelho; (2) o "pronto" do primeiro corte e a data;
   (3) o que não pode quebrar nem vazar (dado real, produção, o que já roda; o ponto serve para você
   conhecer os limites, o que entra no prompt está no Modo Orquestração);
   (4) a fonte de verdade e um número que prove paridade;
   (5) a régua de cada parte: referência nomeada só onde há tela; onde há dado ou fluxo, critério medido.
   O que o usuário não souber vira premissa declarada na resposta, fora do prompt. Sem usuário (`-p`): a
   Passada vira premissas declaradas em vez de parar (ver Regras da entrevista).
4. **Siga o roteiro do Modo**, agrupando as perguntas pela regra 1 da entrevista.
5. **Monte o prompt com os blocos reais.** Os blocos citados nos Modos (B1-B15) ficam em
   `../prompt-blocks/blocks/`; leia o catálogo `../prompt-blocks/SKILL.md`, cheque `blocks/` **e**
   `blocks/local/` (blocos pessoais do usuário). Agente-alvo com o toolkit instalado: cite bloco,
   skill ou agente pelo nome. Sem ele: cole o texto real — não reescreva de memória.
6. **Entregue** em um bloco de código, pronto para colar no agente escolhido (ex.: `claude -p
   "$(cat prompt.txt)"`; outros CLIs colam o mesmo texto — o prompt é o artefato portável). Liste as
   premissas que você assumiu, se houver. Antes de entregar, conte as palavras do bloco com
   `scripts/contar_palavras.py` (tira caminho e URL; sem Python, `wc -w`), nunca estimativa); passou do teto (caminho e URL não contam), corte e conte de novo; a resposta mostra a
   última contagem, feita depois do último corte. Teto: o do Modo (Orquestração
   ~300); nos outros, ~300 palavras também, tirando o que o executor descobre sozinho, o que já é regra
   global e bloco que dá para citar pelo nome. Fato que passou do teto e não cabe vai para a ficha de
   contexto (ver Contrato). Só em pedido grande e com usuário: junto, ofereça sem esperar pedido até 3 acréscimos
   que ele não citou (inovação, referência, skill, verificação) e pergunte quais entram. Pedido grande com
   muitos itens (skills, ideias, fontes): uma linha por item dizendo se entrou no prompt ou ficou de fora, e por quê.

## Os 5 Modos

| Tipo do pedido | Exemplos | Roteiro | Crítica separada | Critério de parada |
|---|---|---|---|---|
| **Criação/Design** | jogo, site, landing, dashboard (sistema com dado, fluxo e migração é Orquestração com régua mista, mesmo com referência visual) | [`references/modo-criacao.md`](references/modo-criacao.md) (bloco B12) | crítico harsh + blind A/B vs referência nomeada | "crítico impressionado vs [REFERENCE] — o humano para o loop" |
| **Código** | endpoint, componente, bugfix | [`references/modo-codigo.md`](references/modo-codigo.md) (B4+B2+B5+B7) | outro agente revisa o diff | "build/testes verdes, diff só toca os arquivos X, probe confirma" |
| **Análise/Diagnóstico** | "por que o KPI erra?", review | [`references/modo-analise.md`](references/modo-analise.md) (B3+B7) | leve analisa → forte revisa → humano confere | "causa raiz com evidência + fix mínimo proposto" |
| **Orquestração** | N agentes, ETL, multi-fase | [`references/modo-orquestracao.md`](references/modo-orquestracao.md) (prompt único em prosa; B11, B13) | crítico separado em cada item + juiz no conjunto | "cada item aprovado pelo crítico + juiz aprova o conjunto" |
| **Texto/Conteúdo** | artigo, email, resumo | [`references/modo-texto.md`](references/modo-texto.md) (B7) | releitura separada (voz humana) | "formato X, tom Y, sem marcas de IA" |

Nenhum Modo encaixa → **anatomia de fallback**: todo prompt tem **TAREFA** (o que fazer: objetivo,
contexto mínimo, entregáveis), **MÉTODO** (como: passos, ferramentas, restrições, formato) e **META**
(quando pode parar: critério de aceite objetivo + o que não fazer). Sem META a IA define o próprio
critério de parada — e erra; sem MÉTODO ela improvisa o caminho.

## Princípios (valem em todo Modo)

1. **A entrevista gera o prompt.** O usuário responde slots; nunca escreve o prompt na mão.
2. **Crítica separada.** Quem constrói não julga o próprio trabalho — sempre há um verificador
   separado (outro agente forte em contexto separado, skill especializada ou o humano).
3. **Critério objetivo de parada.** Nunca "pareceu funcionar": build verde, probe, print, blind A/B.
   O agente não para com "bom o suficiente" auto-declarado — só quando o check passa (ou o humano para).
4. **Paralelismo + loop quando decompõe.** Itens independentes → sub-agentes em paralelo; se o host
   tiver verbo de iteração (`[LOOP_VERB]`, ex.: `/loop`), repita o ciclo até o critério bater.
   Pergunte qual verbo o host tem — nunca assuma que `/loop` existe.
5. **Prompt gigante = não.** Multi-etapa ou multi-agente → Modo Orquestração: um prompt em prosa que
   faz o executor dirigir os sub-agentes (task graph e um prompt por ticket só como exceção).

Referência visual nomeada vale para as partes com tela, em qualquer Modo; dado e fluxo usam critério
medido. "O humano é o brake" vale só em Criação/Design. Forçar referência visual onde não há tela é o que quebra.

## Regras da entrevista

1. **Perguntas em lote, não uma a uma.** Host com caixa de seleção (ex.: AskUserQuestion): até 4
   perguntas na mesma caixa, a recomendada primeiro. Host só de texto: até 4 numeradas na mesma
   resposta, cada uma com opções objetivas (A/B ou 2-3) e a recomendada. Pedido pequeno: uma.
2. **Nunca re-pergunte** o que já veio. **Dúvida = pergunte**, não suponha em silêncio.
3. **Exemplo no domínio do usuário**, nunca genérico. Peça "um exemplo de entrada e a saída que você
   espera" em vez de aceitar "entendeu?".
4. **Só entregue** quando os slots do Modo e, em pedido grande, a Passada de domínio estiverem fechados
   (defaults aplicados). "Me mande para copiar e colar" e "direto e certeiro" descrevem o formato da
   entrega: não dispensam a Passada.
   Com pergunta da Passada em aberto, pare depois das perguntas: nada de prompt "provisório com os padrões";
   ele sai na resposta seguinte.
5. **Resposta que devolve a pergunta** ("analise você", "o que achar melhor"): faça a análise, mostre a
   evidência em até 3 linhas e peça o ok da escolha antes de gravá-la no prompt.

**Sem usuário para responder** (modo `-p`, script, chamado por outro agente): preencha cada slot
obrigatório e cada ponto da Passada com a opção mais segura e declare a premissa; a Passada não para e
não oferece acréscimos. Onde ficam as premissas: no Modo Orquestração, fora do bloco do prompt, na
resposta; nos demais Modos, numa seção "PREMISSAS" do prompt. Se qualquer escolha segura puder estar
errada num ponto crítico, não entregue: reporte "faltou contexto".

## Contrato do prompt entregue

- **Autocontido:** o agente não viu esta conversa — embuta os fatos. Não referencie caminhos fora do
  repo do agente (ou passe-os com `--add-dir`).
- **Ficha de contexto:** a própria skill a escreve, com os fatos que abriu, e a salva junto do prompt
  (ex.: ao lado de `prompt.txt`); o prompt a cita em uma frase, com caminho que o executor alcança (dentro
  do repo dele ou via `--add-dir`). Convive com o Autocontido assim: o essencial fica embutido e o prompt
  funciona sem a ficha; ela guarda só o excedente (números, trechos de fonte). Executor sem acesso ao
  caminho: cole o conteúdo no prompt se couber no teto, senão declare na resposta.
- **Componha com blocos do `prompt-blocks`** quando houver bloco aplicável (B1 LEIA PRIMEIRO antes de agir, B2 PARE
  E REPORTE, B3 JÁ VERIFICADO sobre trabalho já feito, B7 resumo no fim, B13 orçamento de tokens em run longo com agentes…). Com o toolkit instalado no agente-alvo, cite pelo nome; sem ele, abra o arquivo e cole o texto real.
- **Papéis de sub-agente:** se o prompt pede construtor, crítico, juiz ou conferidor, use os agentes do
  toolkit (`agents/`) pelo nome em vez de descrever o papel de novo — ver `orchestrator`.

## Auto-atualização

A entrevista revelou uma pergunta, ferramenta ou tipo de pedido que faltava? Adicione no arquivo do
Modo (protocolo `self-learning`, regra das 3 verificações).

## Skills relacionadas

- `prompt-blocks` — blocos comprovados que os Modos compõem.
- `orchestrator` — encadeia skills e agentes do toolkit em tarefas multi-etapa.
- `graph-engineering` — desenha o task graph do Modo Orquestração.
- `skill-router` — só aponta a skill certa quando o usuário não sabe qual usar (chamado manualmente).
