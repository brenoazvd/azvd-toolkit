export const meta = {
  name: 'time',
  description: 'Time de qualidade do azvd-toolkit: contexto, construção, captura e teste, segurança, crítica e juiz, por item',
  whenToUse: 'Construir 1 ou mais itens com qualidade verificada (skill orchestrator). args: {objetivo, regua, itens:[{nome, spec, tela?, sensivel?}], maxVoltas?}',
  phases: [
    { title: 'Contexto', detail: 'verificador-previo por item: precisa? já existe? critério de aceite' },
    { title: 'Construir', detail: 'construtor por item, com os defeitos da volta anterior' },
    { title: 'Captura e teste', detail: 'testador-web, só item com tela, um por vez no navegador' },
    { title: 'Segurança', detail: 'revisor-seguranca, só item sensível (B15)' },
    { title: 'Crítica', detail: 'critico com régua fixa, só vê o resultado real' },
    { title: 'Juiz', detail: 'juiz julga o conjunto no fim' },
  ],
}

// ponytail: modelo e esforço vêm do frontmatter de cada agente (agents/*.md), que a ordem do host
// respeita; quem quiser outro modelo sobrescreve o agente em ~/.claude/agents/, sem mexer aqui.
const A = (nome) => `azvd-toolkit:${nome}`

// A sessão às vezes manda args como texto JSON em vez de objeto.
let ENTRADA = args === undefined ? {} : args
if (typeof ENTRADA === 'string') {
  try { ENTRADA = JSON.parse(ENTRADA) } catch (e) { throw new Error(`args não é JSON válido: ${e.message}`) }
}
if (!ENTRADA || typeof ENTRADA !== 'object' || Array.isArray(ENTRADA)) {
  throw new Error('args precisa ser um objeto {objetivo, regua, itens, maxVoltas?}')
}
// Nome e spec são conferidos aqui, antes de irmaos() listar os nomes dos outros itens.
const ITENS = (Array.isArray(ENTRADA.itens) ? ENTRADA.itens : []).map((item, i) => {
  if (!item || typeof item !== 'object' || Array.isArray(item)) throw new Error(`item ${i + 1} não é um objeto {nome, spec, tela?, sensivel?}`)
  const nome = item.nome || `item ${i + 1}`
  if (typeof item.spec !== 'string' || !item.spec.trim()) throw new Error(`item "${nome}" sem spec: descreva o pedido do item`)
  return { ...item, nome }
})
// Nome repetido esconderia o gêmeo em irmaos() e misturaria os rótulos no painel.
const repetido = ITENS.map((i) => i.nome).find((n, i, todos) => todos.indexOf(n) !== i)
if (repetido) throw new Error(`nome de item repetido: "${repetido}"; dê um nome único a cada item`)
const MAX_VOLTAS = Number.isInteger(Number(ENTRADA.maxVoltas)) && Number(ENTRADA.maxVoltas) > 0 ? Number(ENTRADA.maxVoltas) : 3
const OBJETIVO = ENTRADA.objetivo || '(objetivo não informado)'
const REGUA = ENTRADA.regua || 'critério de aceite do verificador-previo'
if (!ITENS.length) throw new Error('args.itens vazio: passe [{nome, spec, tela?, sensivel?}]')

const SAIDA_CURTA = 'Devolva só o pedido no formato do schema, sem colar arquivos inteiros.'

const S_VERIF = {
  type: 'object',
  properties: {
    decisao: { type: 'string', enum: ['SEGUIR', 'AJUSTAR', 'PARAR'] },
    spec: { type: 'string', description: 'especificação final para o construtor, com critério de aceite verificável' },
    motivo: { type: 'string' },
  },
  required: ['decisao', 'spec', 'motivo'],
}
const S_TESTE = {
  type: 'object',
  properties: {
    resultado: { type: 'string', enum: ['SEM FALHAS', 'COM FALHAS', 'INCONCLUSIVO'] },
    falhas: { type: 'array', items: { type: 'string' } },
    provas: { type: 'array', items: { type: 'string' }, description: 'caminhos das capturas e saídas' },
    soExternas: { type: 'boolean', description: 'true se existe pelo menos uma falha e todas já existiam antes ou vêm de algo que o item não pode mexer (outro time, arquivo protegido, serviço de fora); sem falha nenhuma, false. Falha externa nunca é SEM FALHAS.' },
  },
  required: ['resultado', 'falhas', 'provas', 'soExternas'],
}
const S_SEG = {
  type: 'object',
  properties: {
    decisao: { type: 'string', enum: ['BLOQUEIA', 'INCONCLUSIVO', 'PASSA COM HARDENING', 'PASSA'] },
    achados: { type: 'array', items: { type: 'string' } },
  },
  required: ['decisao', 'achados'],
}
const S_CRIT = {
  type: 'object',
  properties: {
    nota: { type: 'number' },
    aprovado: { type: 'boolean' },
    defeitos: { type: 'array', items: { type: 'string' } },
  },
  required: ['nota', 'aprovado', 'defeitos'],
}
const S_JUIZ = {
  type: 'object',
  properties: {
    decisao: { type: 'string', enum: ['APROVA', 'REPROVA'] },
    ajustes: { type: 'array', items: { type: 'string' } },
    resumo: { type: 'string' },
  },
  required: ['decisao', 'ajustes', 'resumo'],
}

// Um testador-web por vez: dois no mesmo navegador derrubam as capturas (agents/testador-web.md).
let filaNavegador = Promise.resolve()
const umPorVez = (fn) => {
  const vez = filaNavegador.then(fn, fn)
  filaNavegador = vez.catch(() => null)
  return vez
}

// Sem saber dos irmãos, o verificador escreveu "a pasta só pode ter este arquivo" e o
// item girou até o teto. O critério de cada item limita só o que ele entrega.
const irmaos = (nome) => {
  const outros = ITENS.map((i) => i.nome).filter((n) => n !== nome)
  return outros.length
    ? `Outros itens deste conjunto, feitos em paralelo por outros agentes: ${outros.join(', ')}. O critério deste item limita só o que ele entrega; arquivo dos outros itens não é defeito dele.\n`
    : ''
}

async function rodarItem(item) {
  const nome = item.nome
  const etq = (papel) => `${papel}: ${nome}`

  const verif = await agent(
    `Objetivo do conjunto: ${OBJETIVO}\nItem: ${nome}\nPedido do item: ${item.spec}\nRégua: ${REGUA}\n${irmaos(nome)}` +
    `Verifique antes de construir e devolva a especificação final com critério de aceite verificável. ` +
    `Se o pedido proíbe mexer em arquivos, rode agora o sha256 de cada um e ponha os valores na especificação, para o crítico comparar depois. ${SAIDA_CURTA}`,
    { label: etq('verificador-previo'), phase: 'Contexto', agentType: A('verificador-previo'), schema: S_VERIF })
  if (!verif) return { nome, status: 'ERRO', motivo: 'verificador-previo não respondeu' }
  if (verif.decisao === 'PARAR') return { nome, status: 'PARADO', motivo: verif.motivo }

  const historico = []
  let defeitos = []
  let semMelhora = 0
  for (let volta = 1; volta <= MAX_VOLTAS; volta++) {
    const construcao = await agent(
      `Item: ${nome} (volta ${volta}/${MAX_VOLTAS})\nEspecificação:\n${verif.spec}\n` +
      (defeitos.length ? `Corrija estes defeitos da volta anterior:\n- ${defeitos.join('\n- ')}\n` : '') +
      'Devolva em até 10 linhas: arquivos tocados, checks rodados e a saída deles.',
      { label: etq(`construtor v${volta}`), phase: 'Construir', agentType: A('construtor') })
    if (!construcao) return { nome, status: 'ERRO', motivo: `construtor não respondeu na volta ${volta}`, historico }

    const teste = item.tela
      ? await umPorVez(() => agent(
          `Teste de verdade no navegador o item "${nome}" e capture as telas.\nCritério de aceite:\n${verif.spec}\n${SAIDA_CURTA}`,
          { label: etq(`testador-web v${volta}`), phase: 'Captura e teste', agentType: A('testador-web'), schema: S_TESTE }))
      : null

    const seg = item.sensivel
      ? await agent(
          // Escopo explícito: sem a especificação e os arquivos tocados, o revisor não acha o item e devolve INCONCLUSIVO (run real de 02/12).
          `Revise a segurança do item "${nome}". Escopo: os arquivos e mudanças desta volta, descritos abaixo; abra cada arquivo citado.\n` +
          `Especificação do item:\n${verif.spec}\nO que o construtor relatou (arquivos tocados e checks):\n${String(construcao).slice(0, 2000)}\n${SAIDA_CURTA}`,
          { label: etq(`revisor-seguranca v${volta}`), phase: 'Segurança', agentType: A('revisor-seguranca'), schema: S_SEG })
      : null

    // O crítico lê só critério e resultado real: teste e segurança entram, o relato do construtor não.
    const crit = await agent(
      `Avalie o item "${nome}" contra a régua, abrindo o resultado real (arquivos, checks, capturas).\n` +
      `Régua: ${REGUA}\nCritério de aceite:\n${verif.spec}\n${irmaos(nome)}` +
      (item.tela ? `Resultado do testador-web: ${teste ? JSON.stringify(teste) : 'INCONCLUSIVO (não respondeu)'}\n` : '') +
      (item.sensivel ? `Resultado do revisor-seguranca: ${seg ? JSON.stringify(seg) : 'INCONCLUSIVO (não respondeu)'}\n` : '') +
      `Se o critério traz sha256 de arquivos protegidos, rode o sha256 de novo e compare: valor diferente é defeito. aprovado=true exige o critério batendo, teste SEM FALHAS (se o item tem tela) e segurança PASSA ou PASSA COM HARDENING (se o item é sensível). ${SAIDA_CURTA}`,
      { label: etq(`critico v${volta}`), phase: 'Crítica', agentType: A('critico'), schema: S_CRIT })
    if (!crit) return { nome, status: 'ERRO', motivo: `critico não respondeu na volta ${volta}`, historico }

    // Portão no código (B15): o aprovado do crítico não basta; teste e segurança exigidos têm de passar.
    // Falha externa marcada pelo testador nunca aprova, mesmo que ele escreva SEM FALHAS (visto em run real).
    const externa = !!(teste && teste.soExternas === true && (teste.falhas || []).length > 0)
    const testeOk = !item.tela || (teste && teste.resultado === 'SEM FALHAS' && !externa)
    const segOk = !item.sensivel || (seg && ['PASSA', 'PASSA COM HARDENING'].includes(seg.decisao))
    const ok = !!crit.aprovado && !!testeOk && !!segOk

    historico.push({ volta, nota: crit.nota, teste: teste && teste.resultado, seguranca: seg && seg.decisao, construcao: String(construcao).slice(0, 400) })
    log(`${nome}: volta ${volta}, nota ${crit.nota}${ok ? ', aprovado' : ''}`)
    // Veredito de teste e segurança no topo do resultado: o juiz não recebe o histórico.
    const vereditos = { teste: teste ? teste.resultado : (item.tela ? 'INCONCLUSIVO' : null), seguranca: seg ? seg.decisao : (item.sensivel ? 'INCONCLUSIVO' : null) }
    if (ok) return { nome, status: 'APROVADO', voltas: volta, nota: crit.nota, ...vereditos, historico }

    // INCONCLUSIVO é falta de tela, login ou ambiente: outra volta não resolve. Pare e devolva a pergunta
    // a quem orquestra (regra do loop de conserto da skill orchestrator).
    if (vereditos.teste === 'INCONCLUSIVO' || vereditos.seguranca === 'INCONCLUSIVO') {
      const quem = vereditos.teste === 'INCONCLUSIVO' ? 'testador-web' : 'revisor-seguranca'
      return { nome, status: 'BLOQUEADO', motivo: `${quem} INCONCLUSIVO: falta tela, login ou ambiente, ou a marcação tela/sensível está errada. Não aprovado; a decisão é do usuário (pergunte, ou só reporte se o pedido disse para não perguntar)`, nota: crit.nota, ...vereditos, falhas: (teste && teste.falhas) || [], achados: (seg && seg.achados) || [], historico }
    }
    // Falha só externa (outro time, arquivo protegido, serviço de fora): outra volta gasta e não muda nada.
    if (externa) {
      return { nome, status: 'BLOQUEADO', motivo: 'testador-web COM FALHAS só por causa externa ao item. Não aprovado; a decisão de quem corrige é do usuário (pergunte, ou só reporte se o pedido disse para não perguntar)', nota: crit.nota, ...vereditos, falhas: teste.falhas, achados: (seg && seg.achados) || [], historico }
    }

    const anterior = historico.length > 1 ? historico[historico.length - 2].nota : -1
    semMelhora = crit.nota > anterior ? 0 : semMelhora + 1
    // B13: 2 voltas seguidas sem melhora no mesmo item, pare e mude a abordagem.
    if (semMelhora >= 2) return { nome, status: 'SEM MELHORA', nota: crit.nota, defeitos: crit.defeitos, historico }
    defeitos = [
      ...crit.defeitos,
      ...((teste && teste.falhas) || []),
      ...((seg && seg.achados) || []),
      ...(item.tela && (!teste || teste.resultado === 'INCONCLUSIVO') ? ['testador-web inconclusivo'] : []),
      ...(item.sensivel && (!seg || seg.decisao === 'INCONCLUSIVO') ? ['revisor-seguranca inconclusivo'] : []),
    ]
  }
  const ultima = historico[historico.length - 1]
  return { nome, status: 'TETO DE VOLTAS', nota: ultima && ultima.nota, defeitos, historico }
}

// ponytail: teto de 3 itens em paralelo (cada item abre vários agentes; B13). Suba só medindo custo.
const MAX_ITENS_PARALELOS = 3
const saidas = new Array(ITENS.length).fill(null)
let proximo = 0
const trabalhador = async () => {
  while (proximo < ITENS.length) {
    const i = proximo++
    try { saidas[i] = await rodarItem(ITENS[i]) } catch (e) { log(`${ITENS[i].nome}: ${e && e.message}`) }
  }
}
await parallel(Array.from({ length: Math.min(MAX_ITENS_PARALELOS, ITENS.length) }, () => trabalhador))
const resultados = saidas.map((r, i) => r || { nome: ITENS[i].nome, status: 'ERRO', motivo: 'item caiu' })

const juizo = await agent(
  `Julgue o conjunto entregue para o objetivo: ${OBJETIVO}\nRégua: ${REGUA}\n` +
  // O juiz só lê: sem o relato do construtor (checks rodados e saída) ele reprova por "falta de prova" (run real de 02/12).
  `Resultado por item (relato = o que o construtor rodou na última volta):\n${JSON.stringify(resultados.map(({ historico, ...r }) =>
    (historico && historico.length ? { ...r, relato: historico[historico.length - 1].construcao } : r)), null, 1)}\n` +
  `Abra os arquivos entregues antes de decidir. ${SAIDA_CURTA}`,
  { label: 'juiz do conjunto', phase: 'Juiz', agentType: A('juiz'), schema: S_JUIZ })

return { resultados, juiz: juizo }
