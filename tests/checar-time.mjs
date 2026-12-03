// Confere workflows/time.js com agent e parallel falsos. Uso: node tests/checar-time.mjs
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor
const corpo = readFileSync(new URL('../workflows/time.js', import.meta.url), 'utf8').replace('export const meta', 'const meta')
const parallel = (thunks) => Promise.all(thunks.map((t) => Promise.resolve().then(t).catch(() => null)))

// cenario: { teste, seg, crit, construtor } (valor ou função (volta) => valor). Omitido = caso feliz.
async function rodar(args, cenario = {}) {
  const prompts = {}
  const voltas = {}
  let ativos = 0
  let maxAtivos = 0
  const padrao = {
    'verificador-previo': { decisao: 'SEGUIR', spec: 'spec final', motivo: '' },
    construtor: 'feito',
    'testador-web': { resultado: 'SEM FALHAS', falhas: [], provas: [] },
    'revisor-seguranca': { decisao: 'PASSA', achados: [] },
    critico: { nota: 9, aprovado: true, defeitos: [] },
    juiz: { decisao: 'APROVA', ajustes: [], resumo: 'ok' },
  }
  const chaves = { 'testador-web': 'teste', 'revisor-seguranca': 'seg', critico: 'crit', construtor: 'construtor' }
  const agent = async (prompt, opts) => {
    ativos++
    maxAtivos = Math.max(maxAtivos, ativos)
    await new Promise((r) => setTimeout(r, 2))
    ativos--
    const tipo = opts.agentType.replace('azvd-toolkit:', '')
    ;(prompts[tipo] ||= []).push(prompt)
    const chave = chaves[tipo]
    const rotina = chave && chave in cenario ? cenario[chave] : padrao[tipo]
    if (typeof rotina !== 'function') return rotina
    const k = `${opts.label}`.replace(/ v\d+:/, ':')
    voltas[k] = (voltas[k] || 0) + 1
    return rotina(voltas[k])
  }
  const fn = new AsyncFunction('args', 'agent', 'parallel', 'log', 'phase', corpo)
  const saida = await fn(args, agent, parallel, () => {}, () => {})
  return { saida, prompts, maxAtivos }
}

const item = (extra = {}) => ({ nome: 'a', spec: 'faça a', ...extra })
const primeiro = (r) => r.saida.resultados[0]

// (a) tela:true com testador null não aprova e o crítico lê INCONCLUSIVO
{
  const r = await rodar({ itens: [item({ tela: true })] }, { teste: null })
  assert.notEqual(primeiro(r).status, 'APROVADO')
  assert.match(r.prompts.critico[0], /INCONCLUSIVO/)
}

// (a2) testador INCONCLUSIVO para na volta 1 como BLOQUEADO (outra volta não resolve falta de tela)
{
  const r = await rodar({ maxVoltas: 3, itens: [item({ tela: true })] }, { teste: { resultado: 'INCONCLUSIVO', falhas: [], provas: [] } })
  assert.equal(primeiro(r).status, 'BLOQUEADO')
  assert.equal(primeiro(r).historico.length, 1)
  assert.equal(r.prompts.construtor.length, 1)
}

// (a4) teste COM FALHAS não aprova mesmo com crítico aprovado=true, e a falha volta ao construtor
{
  const r = await rodar({ maxVoltas: 2, itens: [item({ tela: true })] }, { teste: { resultado: 'COM FALHAS', falhas: ['botão sem foco visível'], provas: [] } })
  assert.notEqual(primeiro(r).status, 'APROVADO')
  assert.match(r.prompts.construtor[1], /botão sem foco visível/)
}

// (a5) COM FALHAS só externa para na volta 1 como BLOQUEADO, sem gastar outra volta
{
  const r = await rodar({ maxVoltas: 3, itens: [item({ tela: true })] }, { crit: { nota: 6, aprovado: false, defeitos: ['404 do CDN de outro time'] }, teste: { resultado: 'COM FALHAS', falhas: ['404 do CDN de outro time'], provas: [], soExternas: true } })
  assert.equal(primeiro(r).status, 'BLOQUEADO')
  assert.equal(r.prompts.construtor.length, 1)
  assert.match(r.prompts['verificador-previo'][0], /sha256/)
}

// (a6) testador escreve SEM FALHAS mas marca falha externa: não aprova, vira BLOQUEADO (caso real)
{
  const r = await rodar({ itens: [item({ tela: true })] }, { teste: { resultado: 'SEM FALHAS', falhas: ['404 do CDN da marca'], provas: [], soExternas: true } })
  assert.equal(primeiro(r).status, 'BLOQUEADO')
}

// (a8) crítico recebe a ordem de recomparar o sha256 dos protegidos; BLOQUEADO não manda perguntar à força
{
  const r = await rodar({ itens: [item({ tela: true })] }, { teste: { resultado: 'COM FALHAS', falhas: ['404 externo'], provas: [], soExternas: true } })
  assert.match(r.prompts.critico[0], /sha256 de novo/)
  assert.match(primeiro(r).motivo, /só reporte se o pedido disse para não perguntar/)
}

// (a7) SEM FALHAS sem falha nenhuma aprova, mesmo com soExternas true por engano
{
  const r = await rodar({ itens: [item({ tela: true })] }, { teste: { resultado: 'SEM FALHAS', falhas: [], provas: [], soExternas: true } })
  assert.equal(primeiro(r).status, 'APROVADO')
}

// (a3) aprovado traz o veredito de segurança no topo (o juiz não recebe o histórico)
{
  const r = await rodar({ itens: [item({ sensivel: true })] }, { seg: { decisao: 'PASSA COM HARDENING', achados: [] } })
  assert.equal(primeiro(r).status, 'APROVADO')
  assert.equal(primeiro(r).seguranca, 'PASSA COM HARDENING')
  assert.match(r.prompts.juiz[0], /PASSA COM HARDENING/)
  // o revisor recebe a especificação e o relato do construtor (escopo explícito)
  assert.match(r.prompts['revisor-seguranca'][0], /spec final/)
  assert.match(r.prompts['revisor-seguranca'][0], /feito/)
  // o juiz recebe o relato do construtor (prova dos checks)
  assert.match(r.prompts.juiz[0], /relato/)
}

// (b) sensivel:true com BLOQUEIA não aprova, mesmo com crítico aprovado=true
{
  const r = await rodar({ itens: [item({ sensivel: true })] }, { seg: { decisao: 'BLOQUEIA', achados: ['vaza token'] } })
  assert.notEqual(primeiro(r).status, 'APROVADO')
  assert.match(r.prompts.construtor[1], /vaza token/)
}

// caso feliz: tela SEM FALHAS e seg PASSA aprovam
{
  const r = await rodar({ itens: [item({ tela: true, sensivel: true })] })
  assert.equal(primeiro(r).status, 'APROVADO')
  assert.equal(primeiro(r).voltas, 1)
  assert.equal(r.saida.juiz.decisao, 'APROVA')
}

// (c) args como texto JSON dá o mesmo resultado que objeto
{
  const obj = { objetivo: 'x', itens: [item({ tela: true })] }
  const a = await rodar(obj)
  const b = await rodar(JSON.stringify(obj))
  assert.deepEqual(b.saida, a.saida)
}

const sobe = (volta) => ({ nota: volta, aprovado: false, defeitos: ['falta algo'] })

// (d) maxVoltas '4' vira 4: nota crescente, 4 voltas, TETO DE VOLTAS
{
  const r = await rodar({ maxVoltas: '4', itens: [item()] }, { crit: sobe })
  assert.equal(primeiro(r).status, 'TETO DE VOLTAS')
  assert.equal(primeiro(r).historico.length, 4)
}

// (e) notas iguais com maxVoltas 5 param em SEM MELHORA
{
  const r = await rodar({ maxVoltas: 5, itens: [item()] }, { crit: { nota: 5, aprovado: false, defeitos: ['x'] } })
  assert.equal(primeiro(r).status, 'SEM MELHORA')
  assert.ok(primeiro(r).historico.length < 5)
}

// (f) entrada inválida rejeita com mensagem em PT-BR
await assert.rejects(rodar({ itens: [] }), /itens vazio/)
await assert.rejects(rodar({ itens: [{ nome: 'sem spec' }] }), /sem spec/)
await assert.rejects(rodar({ itens: [{ nome: 'x', spec: '   ' }] }), /"x" sem spec/)
await assert.rejects(rodar({ itens: ['texto'] }), /item 1 não é um objeto/)
await assert.rejects(rodar('{quebrado'), /args não é JSON válido/)
await assert.rejects(rodar('42'), /args precisa ser um objeto/)
await assert.rejects(rodar({ itens: [{ nome: 'a', spec: 'x' }, { nome: 'a', spec: 'y' }] }), /nome de item repetido: "a"/)

// item sem nome vira "item 1"
{
  const r = await rodar({ itens: [{ spec: 'faça' }] })
  assert.equal(primeiro(r).nome, 'item 1')
}

// construtor null dá ERRO, sem teste nem crítica
{
  const r = await rodar({ itens: [item({ tela: true })] }, { construtor: null })
  assert.equal(primeiro(r).status, 'ERRO')
  assert.match(primeiro(r).motivo, /construtor não respondeu na volta 1/)
  assert.equal(r.prompts.critico, undefined)
  assert.equal(r.prompts['testador-web'], undefined)
}

// com 5 itens, no máximo 3 em paralelo
{
  const itens = Array.from({ length: 5 }, (_, i) => item({ nome: `i${i}` }))
  const r = await rodar({ itens })
  assert.ok(r.maxAtivos <= 3, `concorrência ${r.maxAtivos}`)
  assert.ok(r.maxAtivos >= 2)
  assert.equal(r.saida.resultados.length, 5)
  assert.ok(r.saida.resultados.every((x) => x.status === 'APROVADO'))
}

console.log('ok')
