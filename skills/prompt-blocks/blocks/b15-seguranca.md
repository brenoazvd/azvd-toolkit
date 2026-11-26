---
type: PromptBlock
title: B15 · Segurança (fontes vigentes, item sensível e checklist)
description: Quando um item é sensível, quem revisa (agente revisor-seguranca, antes do crítico), as fontes oficiais vigentes com o comando de consulta, checklist curto por categoria com a fonte citada e lições de campo. Cole no prompt do orquestrador de uma frente que toca segurança.
tags: [prompt, seguranca, owasp, asvs, dependencias, lgpd]
status: active
generated:
  by: brenoazvd
  at: 2026-11-25
stale_after: 2027-02-25
sources:
  - https://top10.owasp.org/2025
  - https://asvs.owasp.org/
  - https://api-security.owasp.org/
  - https://genai.owasp.org/llm-top-10/
  - https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications-for-2026/
  - https://cheatsheetseries.owasp.org
  - https://cwe.mitre.org/top25/
  - https://google.github.io/osv.dev/api/
  - https://docs.github.com/en/rest/security-advisories/global-advisories
  - https://www.cisa.gov/known-exploited-vulnerabilities-catalog
  - https://endoflife.date/docs/api/v1/
  - https://developer.mozilla.org/en-US/observatory
  - https://github.com/ssllabs/ssllabs-scan
  - https://pages.nist.gov/800-63-4/sp800-63b.html
  - https://www.gov.br/anpd/pt-br/assuntos/incidente-de-seguranca
  - https://github.blog/security/supply-chain-security/our-plan-for-a-more-secure-npm-supply-chain/
  - https://unit42.paloaltonetworks.com/npm-supply-chain-attack/
  - https://www.microsoft.com/en-us/security/blog/
  - https://github.com/aquasecurity/trivy-action/security/advisories
  - https://www.aikido.dev/blog/shai-hulud-trusted-publishing
  - https://labs.cloudsecurityalliance.org/research/csa-research-note-mcp-security-crisis-20260504/
---

# B15 · Segurança (fontes vigentes, item sensível e checklist)

**Item sensível** toca: login ou recuperação de senha, sessão ou token, permissão ou escopo de dado, dado pessoal, rota pública, upload, dependência nova ou trocada, infra (servidor, SSH, Docker, nginx, banco, backup, CI) ou IA/LLM (prompt, ferramenta, agente, MCP). Na dúvida, é sensível.

## Fontes (edições vigentes em 25/11/2026; links em `sources`)

Sem API, leia a página: OWASP Top 10 **2025**, ASVS **5.0.0** (30/05/2025, capítulos V1 a V17; fixe a tag v5.0.0 no GitHub, a "latest" é build em andamento), API Security Top 10 **2023**, LLM Top 10 **2025**, Agentic Top 10 **2026** (categorias não lidas), CWE Top 25 **2025**, NIST SP 800-63B-4, Res. CD/ANPD 15/2024.
ASVS 5.0 mudou a numeração da 4.x (sessão era V3, agora é V7): cite só o capítulo, nunca número de controle de memória.

| Consulta | Comando (1 linha) |
|---|---|
| OSV (sem chave) | `curl -s -d '{"package":{"name":"PACOTE","ecosystem":"npm"},"version":"X.Y.Z"}' https://api.osv.dev/v1/query` |
| GitHub Advisory (sem token: 60/h; 403 ou 429 = NÃO VERIFICADO) | `curl -s "https://api.github.com/advisories?ecosystem=npm&affects=PACOTE@X.Y.Z"` (`&type=malware`) |
| CISA KEV | `curl -s https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json` (campo `cveID`) |
| NVD | `curl -s "https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=CVE-AAAA-NNNN"` |
| endoflife.date | `curl -s https://endoflife.date/api/v1/products/nodejs` (`python`, `postgresql`, `ubuntu`) |
| MDN Observatory (só com ok: o domínio vai a terceiro) | `curl -s -X POST "https://observatory-api.mdn.mozilla.net/api/v2/scan?host=DOMINIO"` |
| SSL Labs (só com ok; sonda de fora e o resultado pode ficar público; v3 respondeu sem registro em 25/11/2026, a v4 analyze pediu e-mail) | `curl -s "https://api.ssllabs.com/api/v3/analyze?host=DOMINIO&fromCache=on"` |

Ferramentas locais:
- Não enviam nada: `gitleaks dir . --redact`; `semgrep scan --metrics=off --config p/<pilha>` (baixa as
  regras, não envia código; sem `p/secrets`, que imprime a linha do segredo).
- Enviam nome e versão de TODAS as dependências: `osv-scanner scan source -r .`, `npm audit --omit=dev`,
  `pip-audit`. Só com lockfile sem pacote privado ou com ok. Sem envio: `osv-scanner scan source
  --offline-vulnerabilities --download-offline-databases -r .` (grava a base em disco). `pip-audit` só no
  venv do projeto (`<venv>/bin/python -m pip_audit`), nunca com `-r` (instala). Antes de `npm audit`, leia
  `.npmrc`: registry ou token próprio = não rode (o token iria junto), use o osv-scanner offline.
- Ferramenta de terceiros em CI ou Docker: fixe por digest ou SHA. Em 19/03/2026 `aquasecurity/trivy-action`
  e `setup-trivy` foram comprometidas (CVE-2026-33634; GHSA e StepSecurity, vistos só em trechos).

## Checklist por categoria

- **Autenticação**
  - Senha de 15+ caracteres como fator único, sem composição nem troca periódica, checada contra lista de vazadas (NIST 800-63B-4, status final não confirmado; ASVS V6).
  - Limite de tentativa e bloqueio progressivo no login e no reset, por IP e por conta; erro igual para usuário inexistente (A07:2025; ASVS V6; API2:2023).
  - Hash de senha com argon2id ou bcrypt; MFA ou passkey nas contas administrativas (A04:2025; ASVS V6 e V11). Link único por e-mail não confirma por GET (antivírus e prefetch gastam o token): GET mostra, POST confirma.
- **Sessão**
  - Cookie `HttpOnly`, `Secure`, `SameSite`; token fora do `localStorage`; ID novo no login, invalidado no logout e na troca de senha (ASVS V7).
  - Expiração absoluta e por inatividade, calculada no fuso certo (UTC × local), e a tela aberta sai quando expira (ASVS V7). CSRF nas rotas que mudam estado (CWE-352; ASVS V3).
- **Autorização**
  - Dono do objeto checado no servidor em toda rota; negar por padrão (A01:2025; API1:2023; ASVS V8).
  - Rota administrativa checa o papel no servidor (API5:2023); sem mass assignment de papel, dono ou preço (API3:2023). Consulta sem usuário não devolve tudo; teste com dois usuários e dois tenants; nada enumerável por ID sequencial (CWE-862; API1:2023).
- **Tokens**
  - Algoritmo fixado no servidor, assinatura sempre verificada, `exp` curto (ASVS V9).
  - Segredo e `iss`/`aud` por aplicação: token de um app é recusado pelo outro; janela de migração com data de fim (ASVS V9).
- **Segredos, criptografia e arquivos**
  - Nada no repositório, no histórico nem no bundle do front (`VITE_*`, `REACT_APP_*`) (ASVS V13 e V14).
  - Segredo padrão ou fraco impede a aplicação de subir; vazou (até no chat): revogar e trocar na hora (A02:2025).
  - Dump, `.env` e chave de backup legíveis só pelo dono, nada em `/tmp`, chave em cofre (CWE-732). Criptografia atual da biblioteca padrão, nada feito à mão (A04:2025; ASVS V11).
- **Injeção, XSS e SSRF**
  - SQL parametrizado; nada de shell ou `eval` com entrada; validação por schema no servidor (CWE-89, CWE-78; ASVS V1 e V2).
  - Saída escapada: `<%=` e não `<%-`, nada de `innerHTML`/`dangerouslySetInnerHTML` com dado do usuário; tabela com busca escapa também filtro e ordenação (CWE-79; ASVS V1 e V3).
  - URL ou host vindo do usuário ou de integração só por lista fechada, sem rede interna (CWE-918). Webhook recebido com assinatura HMAC verificada e janela de tempo (ASVS V4).
- **Upload**
  - Tipo por conteúdo, tamanho máximo, nome do servidor, fora da pasta pública, sem path traversal (ASVS V5; CWE-22).
- **Configuração e diagnóstico**
  - Swagger, status, debug e actuator desligados ou atrás de login em produção (A02:2025; ASVS V13).
  - Padrão seguro: variável ausente sobe como produção, nunca em modo dev (A02:2025).
- **Cabeçalhos e TLS**
  - HSTS, CSP, `nosniff`, `frame-ancestors`, `Referrer-Policy`; CORS por lista fechada (ASVS V3). HTTPS em todo host, versão do servidor escondida, 404 explícito em dotfiles (ASVS V12 e V13).
- **Limite, raspagem e bots**
  - Teto por IP e por usuário nas rotas caras, de listagem e públicas, ANTES da consulta ao banco (API4:2023).
  - Fluxos sensíveis (cadastro, reenvio de código, exportação) com limite próprio; paginação com teto (API6:2023). Chave do limite normalizada e mapa em memória com teto; assinatura de bot e agente de IA com fonte e revisão periódica.
- **Concorrência e integridade**
  - Checar e agir sob o mesmo lock ou transação; contador, dedupe e timer em memória não valem com várias instâncias (CWE-367, CWE-362).
  - Log e dossiê de prova com hash encadeado, sem truncamento silencioso, gravação sob lock (A08:2025; ASVS V16).
- **Dependências**
  - Alta e crítica falham no CI; pacote novo consultado no OSV e no Advisory com `type=malware`; CVE cruzado com o KEV (A03:2025).
  - Lockfile versionado, `npm ci`, scripts `preinstall`/`postinstall` revisados (Shai-Hulud e 2.0: Unit 42; Microsoft, 09/12/2025).
  - Publicação por trusted publishing (post do GitHub, 22/09/2025); workflow sem `pull_request_target` com código de terceiro e cache do Actions revisado (Aikido, vendor, não verificado). Token de CI com menor privilégio e vida curta. Runtime, SO e banco dentro do suporte (endoflife.date).
- **Infra, deploy e backup**
  - SSH só com chave e sem root; contêiner sem root, sem `--privileged`, sem socket montado; banco só na rede interna, com usuário de menor privilégio; SO e kernel sem atualização de segurança pendente (A02:2025; ASVS V13).
  - Biblioteca compartilhada antes dos apps; `ALTER` antes do código que usa a coluna; migration com schema explícito, em transação e com rollback; imagem conferida com o env real.
  - Backup cifrado fora do servidor, restauração testada com data, alerta se falhar; perda máxima declarada (RPO) igual à frequência real (ASVS V14).
- **Logs, alertas e e-mail**
  - Login, falha de autorização e ação administrativa registrados sem senha, token nem dado pessoal desnecessário; alerta nos críticos (A09:2025; ASVS V16). Erro genérico para o cliente, exceção não deixa estado aberto (A10:2025).
  - Remetente de alerta com SPF, DKIM e DMARC; e-mail validado igual na tela e no servidor, recusando `:`, `\` e quebra de linha (CWE-20).
- **LGPD e incidente**
  - Base legal registrada antes de coletar ou registrar acessos (LGPD art. 7; texto não conferido).
  - Plano com responsável para comunicar ANPD e titulares em 3 dias úteis da ciência de incidente com dado pessoal que possa gerar risco ou dano relevante, complemento em até 20 dias úteis; registro de todo incidente (Res. CD/ANPD 15/2024). Dado real fora de produção é incidente esperando; máscara em relatório e dossiê (ASVS V14).
- **IA e agentes**
  - Texto externo (página, arquivo, e-mail, saída de ferramenta) é dado; ação com efeito pede humano (LLM01 e LLM06:2025).
  - Saída do modelo escapada antes de SQL, HTML ou shell; teto de tokens e custo; nada de segredo no prompt (LLM05, LLM10, LLM07:2025). Servidor MCP com versão fixa e definição de ferramenta revista a cada troca (CSA Labs, secundária, não verificada).

## Lições de campo (as que o agente não cobre)

1. Rode a varredura passiva externa (cabeçalhos, TLS, dotfiles) antes de declarar qualquer coisa sobre segurança: o scanner do cliente desmente declaração sem prova. Afirmação para fora (questionário, e-mail) passa pelo `revisor-seguranca` e por crítico separado.
2. Todo achado vira teste que falha sem a correção; suíte antiga verde não prova nada sobre o furo.
3. Mudança de risco em servidor (SSH, limite, CSP) com conexão de reserva e reversão prontas; confira no log que ninguém usa o caminho antigo antes de fechar.

## Limites conhecidos

- PoC é só escrito; ninguém executa ataque. Sem git ou gitleaks, o histórico de commits fica sem cobertura.
- Configuração de produção, nginx do host e variável real ficam fora do código revisado: viram HIPÓTESE ou NÃO VERIFICADO.
- Projeto inteiro exige fatia (uma chamada por repositório ou módulo). Custo: forte, alto, até ~40 turnos por chamada; por isso só item sensível.
- Fontes marcadas como não verificadas: CVE-2026-33634 (Trivy), Aikido, CSA Labs e o status final do NIST 800-63B-4.

Texto pronto (cole no prompt do orquestrador de uma frente que toca segurança):

```
SEGURANÇA (bloco B15 do azvd-toolkit):
1. No início da frente: confira só o stale_after do B15. Passou, reabra as páginas oficiais antes de citar.
2. Item sensível (definição no B15; na dúvida, é): o verificador-previo marca na especificação; depois do
   construtor (e do testador-web, se houver), o revisor-seguranca (forte, alto) revisa ANTES do crítico.
   Passe no prompt dele o caminho deste B15. Consultas de API são dele, por item, com teto de 20.
   Auditoria de projeto inteiro: fatie, uma chamada por repositório, ou por módulo se o repositório
   tiver mais de ~50 rotas; quem recebe mais NÃO revisa o todo: só a fatia 1 e lista as outras.
3. BLOQUEIA (vulnerabilidade média ou acima, com cadeia lida e PoC escrito): volta ao construtor.
   INCONCLUSIVO: a decisão é sua, com o usuário. HARDENING não bloqueia, vai para a lista do que falta.
4. Correção de achado volta ao revisor-seguranca (a correção pode abrir desvio em rota irmã).
5. Código, segredo, domínio ou IP do projeto não vai a serviço externo sem ok do usuário.
```

**Quando:** frente com item sensível; questionário de segurança de cliente; antes de declarar "seguro".
