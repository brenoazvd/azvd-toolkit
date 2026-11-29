# Modo Orquestração

> Blocos citados (B1-B15) ficam em `../../prompt-blocks/blocks/` (catálogo: `../../prompt-blocks/SKILL.md`; blocos pessoais em `blocks/local/`).

Para pedidos **multi-agente/multi-etapa** (dashboard multi-aba, ETL, N frentes), o formato padrão é
**UM prompt em prosa, na voz do usuário: 3 parágrafos curtos, alvo 120 a 250 palavras, teto ~300**. Molde de
tom e tamanho: o bloco de código do `b12-gauntlet-loop.md` (~170 palavras). O agente executor vira o
diretor: decide os itens sozinho e usa as skills que já tem. Frases imperativas, sem listas, sem títulos,
sem seção PREMISSAS dentro do prompt: premissas e caminhos a trocar vão FORA do bloco, na resposta ao usuário.
Limites (push, produção, apagar dado): o ponto 3 da Passada serve para a skill conhecê-los; no prompt eles
valem pelas regras globais do host e só entram, em uma frase, se o alvo não tiver essas regras (avise na
resposta, fora do bloco). Passou do teto? Tire o que o diretor descobre sozinho ou que já é regra global;
fato de domínio que não couber vai para a ficha de contexto (ver Contrato na SKILL.md). Crítico "aceitar" o excesso não é motivo.

1. **O quê e a barra:** o que construir/resolver e a régua por parte (padrão AAA: referência real nomeada só nas
   partes com tela, dizendo o que se compara e com que dados; critério medido onde há dado ou fluxo, ex.: "o
   número bate exato com o script de origem"; sistema com tela, dado e migração usa as duas), mais só os fatos que o agente não descobre
   sozinho, em 1 ou 2 frases.
2. **Como:** distribua sub-agentes, um por item; o diretor decide os itens (o prompt não os lista); verbo de
   loop do host em cada item; crítico separado e rígido que verifica [CHECK] (as verificações que o usuário
   pediu, ex.: visual, código, regra de negócio) e, se não passar, continua.
3. **Orquestrador.** A referência nomeada fica no §1; aqui o crítico só compara com "a referência". Esqueleto: "Você é o orquestrador e diretor-chefe. Não pare até o crítico ficar
   impressionado (comparando às cegas lado a lado, quando há referência) e um juiz aprovar o conjunto.
   Registre o plano e o andamento em documento. Reporte no fim em [FORMATO]. Distribua os sub-agentes pelas regras de custo (B11). [LOOP_VERB] até ficar perfeito[FECHO]."
   Sem usuário para o ok, a parada é esse critério; com usuário, apresente o plano antes e siga depois do ok,
   e pergunte antes de qualquer mudança grande (tela, tabela, fluxo ou regra nova) que o plano não previa.

Perguntas (em lote, regra 1 da SKILL.md):

1. **Passada de domínio** (SKILL.md, passo 3): faça as perguntas dela. O prompt não lista itens e leva só
   os fatos que o diretor não descobre sozinho (números, fonte única).
2. **Há usuário para dar o ok do plano?** Se não (rodar à noite, `-p`): a parada é o critério do §3 (juiz
   aprova o conjunto ou N voltas sem progresso); a Passada vira premissas declaradas na resposta, fora do bloco (não para, sem acréscimos); liste lá o que fica para o usuário decidir.
3. **Qual verbo de loop o host tem?** (nunca assuma `/loop`) Mais o fecho do host (modo intenso), se houver.
4. **O agente-alvo tem o azvd-toolkit instalado e sub-agentes?**

Regras:
- Toolkit instalado: cite bloco, skill e agente pelo nome (B11, B13, `critico`, `juiz`) e não cole o texto.
  Sem ele: cole o texto real dos blocos.
- Run longo com agentes em loop → cite/inclua o bloco B13 (orçamento de tokens).
- **Exceção:** task graph + um prompt por ticket (`graph-engineering` → `references/task-graphs.md`, cada
  ticket no Modo correspondente) só se o usuário pedir prompts separados ou o agente-alvo não tiver sub-agentes.

Entregável: **1 bloco de código com o prompt único em prosa**; premissas e caminhos a trocar, fora dele.

Critério de parada: **"cada item aprovado pelo crítico + juiz aprova o conjunto"**.
