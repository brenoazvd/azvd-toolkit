# Cartões: tipos, regras e o porquê

## Tipos e prioridade

| Tipo | Quando | Prioridade |
|---|---|---|
| PERGUNTE | pergunta que o usuário deveria fazer (pauta pendente, lacuna) | média |
| RESPONDA | alguém fez pergunta ao usuário; resposta curta com fonte | alta |
| NÚMERO | valor citado que dá para conferir na fonte | média |
| ATENÇÃO | risco, contradição, leitura parada; sempre com `--validade` | alta, expira |
| DECIDIDO | decisão fechada em voz alta | baixa |
| IDEIA | sugestão rara, só se couber na pauta | baixa |
| AÇÃO | ação sem dono ou prazo ("Quem assume e até quando?") | média |

Formato: **até 14 palavras** no corpo e **fonte curta** (arquivo, documento, "fala de 14:32"). O script corta em 14 (texto do cartão e resposta do `--feito`), termina o corte com "…" e avisa no stderr. Tipos com ou sem acento, qualquer caixa. Pendentes são só PERGUNTE, RESPONDA e AÇÃO. Sem nome de terceiro nem dado pessoal literal (B15 do `prompt-blocks`).

## Comandos do `cartao.py`

Toda chamada: `python -I scripts/cartao.py --pasta DIR ...`. `--pasta DIR` é **obrigatória** (erro se faltar) e não pode ser a pasta do plugin nem dentro dela.

- `--iniciar`: cria `DIR/cartoes.json` se não existir, copia `painel/index.html` para `DIR` e imprime o comando do servidor em 127.0.0.1:8765. Idempotente.
- `TIPO "texto" ["fonte"] [--validade MIN]`: cria o cartão. `MIN` inteiro maior que 0; a fonte é o 3o argumento. `--validade` só vale na criação. Duplicado é recusado ("duplicado de ID"), exceto se o cartão antigo venceu sem ser respondido.
- `--pendentes`: só PERGUNTE, RESPONDA e AÇÃO em aberto; não mostra respondidos nem vencidos.
- `--listar`: tudo, com "(respondido)", "(expirado)" e "-> resposta".
- `--limpar`: zera só cartões e pauta; não apaga `transcricao-bruta.txt` nem o painel.
- `--feito ID ["resposta curta"]`: marca respondido.
- `--tirar ID [ID...]`: remove cartões.
- `--pauta "item" ["item"...]`: substitui a pauta toda.
- `--coberto N [N...]`: marca item da pauta coberto (posição 1-based), só se decidido ou respondido (ver Pauta em Regras de precisão).

## Regras de precisão

- No máximo 1 cartão por janela de 60 s; pergunta direta ao usuário fura a fila.
- **Um cartão por dúvida**: cada cartão carrega uma dúvida só; duas perguntas diferentes viram dois cartões (o segundo espera a janela de 60 s, ou a pergunta direta fura a fila). Nunca juntar ("Prazo e custo mensal"): se a fala responde só uma metade, o cartão não fecha com prova e fica aberto ou fecha pela metade. Vale para AÇÃO: uma ação, um dono e prazo.
- **Pauta**: item só é coberto (`--coberto`) quando foi decidido ou respondido; a palavra aparecer na fala não basta. Item com AÇÃO ou pergunta em aberto sobre ele (`--pendentes`) continua aberto. Antes de dizer "pauta toda coberta" ou soltar "Faltam N itens", cruze com `--pendentes`.
- **Transcrição duvidosa**: frase estranha, condição ("se", "caso") ou número vindo da transcrição pode estar errado. No cartão, no "O que eu perdi?" e na ata, escreva "(transcrição duvidosa)" em vez de afirmar; o marcador conta nas 14 palavras do cartão (ou fica na fonte). Na ata, número e condição soltos vão para "Não confirmado"; uma decisão com número duvidoso continua em "Decisões", marcada "(conferir)", para não sumir (visto na simulação: a decisão saiu da lista e a ata disse "nenhuma decisão"). Não marque quando o próprio usuário disse a condição ou o número, ou quando outra fala já o confirmou.
- Antes de criar, confira `--pendentes` e `--listar`; resolvida na fala vira `--feito`.
- **Respondido com prova**: só `--feito` quando a fala nova contém a resposta; a resposta curta é a evidência (até 14 palavras, com a hora, ex.: "14:32 prazo sexta"). Na dúvida, fica pendente. Menção posterior ao tema não resolve sozinha.
- **ATENÇÃO** sempre com `--validade` é regra do agente; o script não força.
- **RESPONDA** dispara com pergunta citando o nome do usuário (pista explícita) ou pergunta direta logo depois da fala dele (pista implícita). O benchmark Meeting Delegate (https://arxiv.org/html/2502.04376v1) distingue pista explícita e implícita; a regra do implícito "pergunta direta logo depois da fala dele" é decisão de projeto desta skill, como a de pauta e ata.
- **Painel de relance**: uma informação principal por zona, cor sempre junto da palavra (o tipo escrito), nada de parágrafo; som só no fone escolhido, opcional. São regras de projeto desta skill. A página citada em "Pesquisa adicional" sustenta só o princípio de informação de relance, sem pedir foco, em que a pista ignorada fica passiva.
- **Cartão falado no fone** (opcional, só em (d)): só o RESPONDA de pergunta direta ao usuário, em até 14 palavras, e só no fone que ele escolheu; nunca em alto-falante. O painel continua sendo a fonte: o cartão falado é cópia, não substitui. Detalhe em `references/entradas.md`.
- "Faltam N itens da pauta" nos últimos 10 min, como aviso passivo no painel.
- Sem fonte, o cartão diz "não sei, confirmo depois".
- Padrão de mercado que seguimos: detectar a pergunta e resolver a pendência (fechar o ciclo), em vez de despejar resumo contínuo.

## Por que (fontes conferidas)

- arXiv 2505.10742, "Precision Proactivity: Measuring Cognitive Load in Real-World AI-Assisted Work": a troca de tarefa iniciada pelo modelo (sugestão não pedida) foi o maior preditor de queda de qualidade, e carga extrínseca piora o resultado. Sustenta **precisão acima de volume**.
- arXiv 2504.01082, "Are We On Track? AI-Assisted Active and Passive Goal Reflection During Meetings": com metas claras as pessoas notam o desvio; feedback passivo ajuda o foco sem interromper; prompt ativo provoca reflexão rápida mas pode interromper a conversa. Sustenta o cartão de pauta e o "Faltam N itens" como aviso **passivo, não falado**.
- Pauta antes e ata depois é **decisão de projeto desta skill**, não afirmação desses estudos.

## Pesquisa adicional

Páginas lidas; sustentam só o que está dito aqui, o resto é decisão de projeto desta skill.

- https://arxiv.org/html/2502.04376v1 (Meeting Delegate): cenários de pista explícita (nome do usuário citado) e implícita. Não define o implícito como "pergunta logo depois da fala do usuário"; essa regra é nossa.
- https://www.hemory.com/blog/ai-agents/ai-agents-open-questions-meeting-transcripts : menção posterior não é resolução automática; só resposta, decisão aceita ou condição mudada fecha a pergunta; ausência de resposta nos registros lidos não prova que não houve.
- https://www.nayak.ai/answers/use-cases/ui-ux-for-real-time-guidance : informação de relance, sem pedir foco; pista ignorada fica passiva. "Uma informação por zona", "cor junto da palavra" e "sem parágrafo" não estão na página.

## Caso real (sem nomes)

Numa reunião real o painel recebeu **52 cartões**. Observação do usuário, sem número medido: a maioria não foi lida e parte atrapalhou. Falhas medidas na construção:

- coletor que fechava o bloco em 2 s perdeu texto (milhares de atualizações ignoradas);
- botão da região de legenda foi lido como fala;
- o texto do turno cresce e é corrigido para trás;
- a conversa ficou retida na região por minutos e só foi recuperada depois de uma pausa da leitura;
- aba em segundo plano atrasa timers.

## Consentimento

Anunciar a gravação ou o acompanhamento, **esperar o sim** de cada pessoa, e lembrar que **bot na lista de participantes não é consentimento**. Recusou: parar. Reunião com dado pessoal de terceiros: B15 e LGPD valem; guarde o mínimo e apague o bruto com o usuário.
