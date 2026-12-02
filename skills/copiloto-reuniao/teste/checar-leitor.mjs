// Confere scripts/leitor-legenda-meet.js contra teste/mock-meet.html. Uso: node skills/copiloto-reuniao/teste/checar-leitor.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

let chromium;
try {
  ({ chromium } = await import('playwright'));
} catch {
  console.error('instale o playwright (npm i playwright; npx playwright install chromium)');
  process.exit(1);
}

const urlMock = new URL('mock-meet.html', import.meta.url).href;
const fonte = readFileSync(new URL('../scripts/leitor-legenda-meet.js', import.meta.url), 'utf8');

const prova = (rotulo) => console.log(`ok - ${rotulo}`);
const REGIAO = `(() => [...document.querySelectorAll('[role="region"]')].find(r => /legendas|captions|subtitles/i.test(r.getAttribute('aria-label') || '') ))()`;

const browser = await chromium.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.goto(urlMock);

  // a) estrutura antes de injetar: a regiao tem filhos que nao sao bloco (div vazio e botao de ir para o fim)
  const semTexto = await page.evaluate(`${REGIAO}.children.length && [...${REGIAO}.children].filter(c => !c.querySelector('.ygicle')).length`);
  assert.ok(semTexto >= 1, 'a regiao do mock precisa ter filho sem .ygicle');

  // g) so leitura: observador na pagina inteira; cada chamada e medida por takeRecords antes e depois
  await page.evaluate(`
    window.__obs = new MutationObserver(() => {});
    window.__obs.observe(document, { childList: true, attributes: true, characterData: true, subtree: true });
    window.__gaps = [];
    const orig = window.__avancar;
    window.__avancar = (ms) => { window.__gaps.push(ms); orig(ms); };
    window.__medir = (nome) => {
      const reg = ${REGIAO};
      window.__obs.takeRecords();
      const antes = reg.outerHTML;
      const r = window.__leitor[nome]();
      const regs = window.__obs.takeRecords().length;
      return { r, regs, igual: antes === reg.outerHTML };
    };
  `);

  // b) injecao dupla
  await page.addScriptTag({ content: fonte });
  await page.evaluate(() => { window.__leitor.__marca = 'primeira'; });
  await page.addScriptTag({ content: fonte });
  assert.equal(await page.evaluate(() => window.__leitor.__marca), 'primeira', 'a 2a injecao nao pode recriar __leitor');

  const total = await page.evaluate(() => window.__passos.length);
  const ciclos = []; // {desc, itens}
  let registrosEmChamadas = 0, regiaoMudou = 0, estadoFinal;
  const medir = async (nome) => {
    const m = await page.evaluate((n) => window.__medir(n), nome);
    registrosEmChamadas += m.regs;
    if (!m.igual) regiaoMudou++;
    return m.r;
  };
  assert.deepEqual(await medir('novos'), [], 'sem blocos ainda, novos() devolve []');
  for (let k = 0; k < total; k++) {
    const desc = await page.evaluate(() => window.__proximo());
    await medir('estado');
    const itens = await medir('novos');
    estadoFinal = await medir('estado');
    ciclos.push({ desc, itens });
  }
  const todos = ciclos.flatMap(c => c.itens);
  const esperado = await page.evaluate(() => window.__esperado);

  // a) depois do roteiro
  assert.ok(todos.length > 0);
  for (const it of todos) {
    assert.ok(it.texto.length > 0, 'texto vazio entregue');
    assert.notEqual(it.quem, 'Ir para o fim');
    assert.ok(!/Ir para o fim/.test(it.texto), 'botao entregue como fala');
    assert.notEqual(it.quem, '?', 'bloco sem nome entregue');
  }
  const idsDistintos = new Set(todos.map(i => i.id));
  assert.equal(idsDistintos.size, esperado.turnos.length, 'ids distintos != turnos esperados');
  assert.equal(estadoFinal.blocos, esperado.turnos.length);
  const lixo = todos.filter(i => !i.texto || i.quem === 'Ir para o fim' || i.quem === '?' || /Ir para o fim/.test(i.texto)).length;
  assert.equal(lixo, esperado.blocosLixo);
  prova('estrutura: vazio e botao nunca viram bloco, ids == turnos, blocosLixo 0');

  // b) nada em dobro
  const chaves = todos.map(i => `${i.id}|${i.tipo}|${i.texto}`);
  assert.equal(new Set(chaves).size, chaves.length, 'item entregue em dobro');
  prova('injecao dupla: __leitor preservado, nenhum item em dobro');

  // c) reconstituicao por id
  const acc = new Map(), quemDe = new Map();
  for (const it of todos) {
    if (it.tipo === 'novo') acc.set(it.id, acc.has(it.id) ? `${acc.get(it.id)} ${it.texto}` : it.texto);
    else if (it.tipo === 'correcao') acc.set(it.id, it.texto);
    else assert.fail(`tipo desconhecido: ${it.tipo}`);
    quemDe.set(it.id, it.quem);
  }
  [...acc.keys()].sort((a, b) => a - b).forEach((id, n) => {
    assert.equal(quemDe.get(id), esperado.turnos[n].quem, `quem do turno ${n}`);
    assert.equal(acc.get(id), esperado.turnos[n].texto, `texto do turno ${n}`);
  });
  prova('reconstituicao: cada turno inteiro, sem sobreposicao entre trechos novos');

  // d) correcoes
  assert.equal(estadoFinal.correcoes, esperado.correcoes);
  assert.equal(todos.filter(i => i.tipo === 'correcao').length, esperado.correcoes);
  for (const c of ciclos) {
    for (const cor of c.itens.filter(i => i.tipo === 'correcao')) {
      assert.ok(!c.itens.some(i => i.tipo === 'novo' && (i.id === cor.id || i.texto === cor.texto)), 'correcao tambem entregue como novo');
    }
  }
  prova(`correcoes: estado().correcoes == ${esperado.correcoes} == itens do tipo correcao, nunca tambem como novo`);

  // e) pausas
  const gaps = await page.evaluate(() => window.__gaps);
  const longas = gaps.filter(ms => ms > 2000);
  assert.ok(longas.length >= 2 && longas.some(ms => ms >= 5000 && ms <= 10000), 'roteiro precisa de pausas > 2 s');
  const turno0 = todos.filter(i => i.id === Math.min(...idsDistintos));
  assert.equal(turno0.length, 3);
  assert.ok(turno0.every(i => i.tipo === 'novo'));
  prova(`pausas: ${longas.length} pausas > 2 s e o turno de 3 etapas chegou inteiro (nao fechou por tempo)`);

  // f) redesenho e regiao recriada
  const cicloDe = (inicio) => ciclos.filter(c => c.desc.startsWith(inicio));
  const redesenho = cicloDe('redesenho');
  const recriada = cicloDe('região recriada');
  assert.equal(redesenho.length, 1);
  assert.equal(recriada.length, 1);
  assert.deepEqual(redesenho[0].itens, [], 'redesenho nao pode gerar fala');
  assert.equal(recriada[0].itens.length, 1, 'so o bloco novo chega apos recriar a regiao');
  assert.equal(recriada[0].itens[0].texto, esperado.turnos.at(-1).texto);
  assert.equal(todos.filter(i => i.texto === 'Certo.').length, 2, 'Certo. legitimo chega as duas vezes');
  prova('redesenho e regiao recriada: nenhum eco; so o bloco genuinamente novo; Certo. x2 preservado');

  // g) resultado
  assert.equal(registrosEmChamadas, 0, 'novos()/estado() geraram mutacoes');
  assert.equal(regiaoMudou, 0, 'outerHTML da regiao mudou dentro de uma chamada');
  prova('so leitura: zero mutacoes e regiao identica em cada chamada de novos()/estado()');

  // h) higiene
  assert.ok(!/fetch|XMLHttpRequest|localStorage|sessionStorage|eval\(|\.click\(|\.innerHTML\s*=|WebSocket|sendBeacon/.test(fonte), 'higiene do script');
  prova('higiene: sem rede, storage, eval, click nem escrita de HTML');

  console.log('ok');
} catch (e) {
  console.error('FALHOU:', e.message);
  process.exitCode = 1;
} finally {
  await browser.close();
}
