/*
 * leitor-legenda-meet.js: le a legenda do Google Meet, so leitura, modelo de puxar.
 * Injete na pagina da reuniao; repetir e seguro (IIFE idempotente). Estado em window.__leitor.
 *
 *   novos()   o que apareceu desde a ultima chamada: [{id, hora, quem, texto, tipo}], na ordem da tela.
 *             tipo 'novo'     = trecho acrescentado ao bloco (ou bloco inteiro, se for a primeira vez).
 *             tipo 'correcao' = o Meet reescreveu palavras ja exibidas; texto = bloco inteiro, substitui o anterior.
 *   estado()  {regiao, blocos, correcoes, ultimaLeitura}.
 *   parar()   novos() passa a devolver [] ate limpar().
 *   limpar()  zera ids, textos lidos e contadores e religa a leitura.
 *
 * Modelo de puxar: quem chama novos() a cada 10 a 15 s decide o ritmo. Por isso nao existe timer nem
 * observador de mutacao: nada roda sozinho dentro da pagina, e uma chamada so le o DOM, sem clicar,
 * sem escrever, sem rede, sem armazenamento. O estado fica em estruturas desta funcao, nunca em
 * atributo ou dataset de elemento. Um bloco nunca fecha por tempo: o que conta e o texto ja entregue.
 * Relogio: window.__agora() quando existir (devolve Date), senao new Date().
 */
(function () {
  "use strict";
  if (window.__leitor) return;

  // medido no Meet em 02/12/2026; classes ofuscadas, podem mudar sem aviso; trocar so aqui
  var SELETORES = {
    regiao: '[role="region"]',
    rotulo: /legendas|captions|subtitles/i, // aria-label da regiao, sem diferenciar maiusculas
    texto: ".ygicle",
    nome: ".NWpY1d"
  };

  var ids = new WeakMap(); // elemento -> id
  var info = new Map();    // id -> {el, quem, lido (texto completo da ultima leitura), hora (primeira vez visto)}
  var seq = 0, correcoes = 0, ultima = null, parado = false;

  function norm(s) { return String(s == null ? "" : s).replace(/\s+/g, " ").trim(); }
  function p2(n) { return (n < 10 ? "0" : "") + n; }
  function hora() {
    var d = typeof window.__agora === "function" ? window.__agora() : new Date();
    return p2(d.getHours()) + ":" + p2(d.getMinutes()) + ":" + p2(d.getSeconds());
  }

  // A regiao e achada a cada chamada: o Meet pode recria-la.
  function achar() {
    var l = document.querySelectorAll(SELETORES.regiao), i, r;
    for (i = 0; i < l.length; i++) {
      r = l[i].getAttribute("aria-label");
      if (r && SELETORES.rotulo.test(r)) return l[i];
    }
    return null;
  }

  // Redesenho: o Meet remove blocos e os recria como elementos novos com o mesmo texto. Um elemento sem id
  // cujo quem+texto e igual ou prefixo do que um id antigo ja entregou, e cujo elemento antigo saiu do DOM,
  // herda esse id e nao gera fala. A regiao recriada cai no mesmo filtro.
  // limite: repeticao identica (ex.: 'Certo.' duas vezes) depois que o bloco antigo saiu do DOM e lida como
  // redesenho e nao como fala nova. Com o bloco antigo ainda no DOM, a repeticao passa normalmente.
  function adotar(el, quem, texto) {
    var achado = null;
    for (var par of info) {
      var i = par[1];
      if (i.el.isConnected || i.quem !== quem || !i.lido.startsWith(texto)) continue;
      if (!achado) achado = par;
      if (i.lido === texto) { achado = par; break; } // igual vence prefixo
    }
    if (!achado) return false;
    ids.set(el, achado[0]);
    achado[1].el = el;
    return true;
  }

  function item(id, i, tipo, texto) {
    return { id: id, hora: i.hora, quem: i.quem, texto: texto, tipo: tipo };
  }

  function novos() {
    if (parado) return [];
    var agora = hora(), reg = achar(), saida = [], filhos, k;
    ultima = agora;
    if (!reg) return [];
    filhos = reg.children; // bloco = filho direto da regiao que contem o texto; o resto nunca e bloco
    for (k = 0; k < filhos.length; k++) {
      var el = filhos[k], t = el.querySelector(SELETORES.texto);
      if (!t) continue;
      var texto = norm(t.textContent);
      if (!texto) continue;
      var n = el.querySelector(SELETORES.nome);
      var quem = (n && norm(n.textContent)) || "?";
      var id = ids.get(el), i = id === undefined ? undefined : info.get(id);

      if (i === undefined) {
        if (adotar(el, quem, texto)) continue;
      } else if (i.quem !== quem) {
        i = undefined; // troca de quem no mesmo elemento: bloco novo
      }
      if (i === undefined) {
        id = ++seq;
        i = { el: el, quem: quem, lido: texto, hora: agora };
        info.set(id, i);
        ids.set(el, id);
        saida.push(item(id, i, "novo", texto));
        continue;
      }

      if (texto === i.lido) continue;
      if (texto.startsWith(i.lido)) {
        // limite: se o texto lido terminava no meio de uma palavra, o resto da palavra vem como trecho novo.
        saida.push(item(id, i, "novo", texto.slice(i.lido.length).trim()));
      } else {
        correcoes++; // palavra corrigida para tras: entrega o bloco inteiro, nunca tambem como 'novo'
        saida.push(item(id, i, "correcao", texto));
      }
      i.lido = texto;
    }
    return saida;
  }

  function estado() {
    return { regiao: achar() !== null, blocos: info.size, correcoes: correcoes, ultimaLeitura: ultima };
  }
  function parar() { parado = true; }
  function limpar() {
    ids = new WeakMap();
    info.clear();
    seq = 0; correcoes = 0; ultima = null; parado = false;
  }

  window.__leitor = { novos: novos, estado: estado, parar: parar, limpar: limpar };
})();
