'use strict';
/* Coleta voluntária e anônima (Supabase do projeto Local AI 4 You).
   • Métricas de uso: SÓ no site. Sem cookies e sem IP: um id aleatório por aba (some ao fechar), a aba vista, de onde a
     pessoa veio (só o domínio), UTM e o tipo de aparelho. Respeita "Do Not Track" e o GPC do navegador.
   • Benchmarks da comunidade: só no app, só quando a pessoa clica em "enviar", depois de ver exatamente o que sai.
   Tudo passa pelo intermediário do site (/api/coleta, função do Vercel): nenhuma chave fica no código público, e ele
   só aceita as funções de gravação. No site o caminho é relativo; o app local usa o endereço público do site. */
// No app local (fora do site), tenta o domínio novo e, só se a rede falhar (DNS, offline), o antigo .vercel.app.
const COLETA = {
  urls: /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(location.hostname) || location.protocol === 'file:'
    ? ['https://localai4you.com.br/api/coleta', 'https://localai4you.vercel.app/api/coleta'] : ['/api/coleta'],
};

function _rpc(fn, corpo) {
  if (!COLETA.urls.length) return Promise.reject(new Error('coleta desligada'));
  const enviar = (i) => fetch(COLETA.urls[i], { method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ fn, dados: corpo }) })
    .catch(err => { if (i + 1 < COLETA.urls.length) return enviar(i + 1); throw err; });
  return enviar(0)
    .then(async r => { if (!r.ok) { const d = await r.json().catch(() => ({})); throw new Error(d.message || ('HTTP ' + r.status)); } return r.status === 204 ? null : r.json(); });
}

// ---------------------------------------------------------------- métricas (site)
const _CHAVE_IGNORAR = 'li-ignorar-visitas';
(function _sincronizarFlagIgnorar() {
  try {
    const q = new URLSearchParams(location.search);
    const v = q.get('ignorar') ?? q.get('eu');
    if (v === '1' || v === '0') {
      if (v === '1') localStorage.setItem(_CHAVE_IGNORAR, '1');
      else localStorage.removeItem(_CHAVE_IGNORAR);
      q.delete('ignorar'); q.delete('eu');
      const qs = q.toString();
      history.replaceState(null, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
    }
  } catch (e) {}
})();
const _ignorarProprio = () => { try { return localStorage.getItem(_CHAVE_IGNORAR) === '1'; } catch (e) { return false; } };
// navigator.webdriver: navegador controlado por automação (Playwright, Puppeteer, Selenium). Testes, varreduras e
// prints nossos não podem virar "visitas" no painel (em 25/11 uma varredura das páginas por placa gerou 409 eventos).
const _naoRastrear = () => navigator.webdriver === true || navigator.doNotTrack === '1' || window.doNotTrack === '1' || navigator.globalPrivacyControl === true || _ignorarProprio();
function _sessao() {
  try {
    let s = sessionStorage.getItem('li-sessao');
    if (!s) { s = Math.random().toString(36).slice(2, 12) + Date.now().toString(36).slice(-4); sessionStorage.setItem('li-sessao', s); }
    return s;
  } catch (e) { return null; }
}
function _utm() {
  try {
    const q = new URLSearchParams(location.search), u = {};
    for (const k of ['source', 'medium', 'campaign']) if (q.get('utm_' + k)) u[k] = q.get('utm_' + k).slice(0, 80);
    if (Object.keys(u).length) sessionStorage.setItem('li-utm', JSON.stringify(u));
    return JSON.parse(sessionStorage.getItem('li-utm') || '{}');
  } catch (e) { return {}; }
}
let _novo = null;
function _primeiraVisita() {
  if (_novo !== null) return _novo;
  try { _novo = !localStorage.getItem('li-visitou'); localStorage.setItem('li-visitou', '1'); } catch (e) { _novo = null; }
  return _novo;
}
function _origem() {
  try { const r = document.referrer ? new URL(document.referrer).hostname : ''; return r && r !== location.hostname ? r : null; } catch (e) { return null; }
}
/* Registra um evento de uso do site. No app local (e com Do Not Track ou navegador do mantenedor) não faz nada. Nunca atrapalha a página. */
function registrarEvento(tipo, dados = {}) {
  if (!window.LI_PUBLIC_MODE || _naoRastrear() || /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(location.hostname)) return;   // testes locais e acessos próprios não contam
  const corpo = { p_tipo: tipo, p_aba: (typeof S !== 'undefined' && S.aba) || null, p_sessao: _sessao(), p_novo: _primeiraVisita(), p_origem: _origem(), p_utm: _utm(),
    p_dispositivo: window.matchMedia && window.matchMedia('(max-width: 880px)').matches ? 'celular' : 'computador',
    p_idioma: (navigator.language || '').slice(0, 10), p_host: location.hostname, p_dados: Object.assign({ fz: _fuso() }, dados) };
  _rpc('registrar_evento', corpo).catch(() => { /* sem rede ou bloqueador: tudo bem */ });
}
/* Fuso horário do navegador (ex.: America/Sao_Paulo). Anônimo, e entrega robô em servidor: datacenter costuma vir em UTC. */
function _fuso() { try { return (Intl.DateTimeFormat().resolvedOptions().timeZone || '').slice(0, 40) || null; } catch (e) { return null; } }
/* Visita "engajada": a pessoa clicou, tocou, rolou com a roda, apertou uma tecla ou ficou 15 s com a página visível.
   Robô que só carrega a página não faz nada disso. Um evento por aba (sessionStorage, como o número da sessão). */
(function () {
  let feito = false;
  try { feito = sessionStorage.getItem('li-engajou') === '1'; } catch (e) { /* segue */ }
  if (feito || typeof addEventListener !== 'function') return;
  const EVS = ['pointerdown', 'keydown', 'touchstart', 'wheel'];
  let visivel = 0, relogio = null;
  const marcar = como => {
    if (feito) return;
    feito = true;
    try { sessionStorage.setItem('li-engajou', '1'); } catch (e) { /* segue */ }
    EVS.forEach(n => removeEventListener(n, aoInteragir, true));
    clearInterval(relogio);
    registrarEvento('engajou', { como, seg: visivel });
  };
  const aoInteragir = e => { if (e.isTrusted !== false) marcar('interacao'); };
  EVS.forEach(n => addEventListener(n, aoInteragir, { capture: true, passive: true }));
  relogio = setInterval(() => { if (document.visibilityState === 'visible' && ++visivel >= 15) marcar('tempo'); }, 1000);
})();
/* Um evento por chave por sessão (ex.: qual hardware a pessoa configurou). */
const _jaEnviados = new Set();
function registrarUmaVez(chave, tipo, dados) { if (_jaEnviados.has(chave)) return; _jaEnviados.add(chave); registrarEvento(tipo, dados); }

function abrirPrivacidade() {
  abrirDialogo(h('div', { class: 'dlg-in', style: 'max-width:640px' },
    h('h2', {}, 'Privacidade'),
    h('ul', { class: 'apoio-lista privacidade' },
      h('li', {}, h('b', {}, 'Sem cookies e sem IP. '), 'No site, contamos visitas de forma anônima: a aba vista, de qual site você veio (só o domínio), se é celular ou computador, o fuso horário do navegador, se você interagiu com a página e um número aleatório que some ao fechar a aba. Com “Do Not Track” ligado no navegador, nada é contado.'),
      h('li', {}, h('b', {}, 'Seu hardware fica no navegador. '), 'A configuração da calculadora é salva só no seu navegador.'),
      h('li', {}, h('b', {}, 'App local é privado. '), 'O app não manda nada sozinho. Resultados de benchmark só saem quando você clica em “Enviar para a comunidade”, depois de ver o que vai.')),
    h('div', { class: 'dlg-acoes' }, h('button', { class: 'btn', onclick: fecharDialogo }, 'Fechar'))));
}

// ---------------------------------------------------------------- benchmarks da comunidade (app)
/* Monta o envio a partir do que o painel já sabe: hardware desta máquina (sem nome) e resultados medidos de cada modelo. */
function montarBenchmarks() {
  const m = typeof S !== 'undefined' ? S.mesa : null;
  if (!m || !m.boss) return [];
  const b = m.boss;
  const hardware = { gpu: b.gpu ? b.gpu.nome : null, vram_gb: b.gpu ? b.gpu.vram_gb : null, unificada: !!b.unificada, ram_gb: b.ram_gb, cpu: b.cpu || null, nucleos: b.nucleos || null, simd: b.simd || [], so: String(b.so || '').split(' ')[0] || null, arquitetura: b.arquitetura || null };
  return (m.instalados || []).filter(x => x.medido && x.medido.papeis).map(x => {
    const r = x.medido, papeis = {}, suites = {};
    for (const [pid, v] of Object.entries(r.papeis || {})) if (v && v.nota != null) papeis[pid] = { nota: v.nota, ic: v.ic || null };
    for (const [s, v] of Object.entries(r.suites || {})) suites[s] = { n: v.n, acc: v.acc };
    return { modelo: x.id, digest: (x.digest || '').slice(0, 64), quant: x.quant || null, bytes: x.bytes || null,
      protocolo: (S.saude && S.saude.protocolo) || null, versao_app: (S.saude && S.saude.versao_painel) || null, nivel: r.modo || null,
      hardware, resultado: { papeis, suites, tps: r.tps_mediana || null, itens: r.n_itens || null } };
  }).filter(x => Object.keys(x.resultado.papeis).length);
}
async function enviarBenchmarks(lista) {
  let ok = 0;
  for (const p of lista) { await _rpc('enviar_benchmark', { p }); ok++; }
  return ok;
}
/* Cartão "Compartilhar com a comunidade" (aba Medir do app). */
function cartaoComunidade() {
  if (window.LI_PUBLIC_MODE) return null;
  const lista = montarBenchmarks();
  const corpo = h('div', { class: 'empilha', style: 'gap:10px' });
  const enviado = (() => { try { return JSON.parse(localStorage.getItem('li-bench-enviados') || '{}'); } catch (e) { return {}; } })();
  const chaveDe = p => p.modelo + '|' + p.digest + '|' + (p.resultado.itens || 0);
  const pendentes = lista.filter(p => !enviado[chaveDe(p)]);
  if (!lista.length) {
    corpo.append(h('p', { class: 'sub' }, 'Quando você medir um modelo, pode compartilhar o resultado aqui, de forma anônima. Com resultados de muita gente, o site passa a mostrar notas medidas em hardware de verdade, não só estimativas.'));
  } else {
    const prev = h('pre', { class: 'comunidade-previa' }, JSON.stringify(pendentes.length ? pendentes : lista, null, 2));
    const botao = h('button', { class: 'btn primario', disabled: !pendentes.length }, pendentes.length ? `Enviar ${pendentes.length} resultado(s) para a comunidade` : '✓ Tudo já enviado');
    const status = h('span', { class: 'sub' });
    botao.onclick = async () => {
      botao.disabled = true; status.textContent = 'Enviando…';
      try {
        const n = await enviarBenchmarks(pendentes);
        for (const p of pendentes) enviado[chaveDe(p)] = Date.now();
        try { localStorage.setItem('li-bench-enviados', JSON.stringify(enviado)); } catch (e) { /* ok */ }
        status.textContent = ''; botao.textContent = `✓ ${n} resultado(s) enviado(s). Obrigado!`;
        if (typeof momentoDeValor === 'function') momentoDeValor('medicao');
      } catch (e) { botao.disabled = false; status.textContent = 'Não consegui enviar agora (sem internet?). Tente de novo depois.'; }
    };
    corpo.append(
      h('p', { class: 'sub' }, `${lista.length} modelo(s) medido(s) neste computador. Vai junto: placa, memória, processador e sistema (sem o nome da máquina) e as notas, sem nenhuma pergunta ou resposta dos testes.`),
      h('details', {}, h('summary', {}, 'Ver exatamente o que será enviado'), prev),
      h('div', { class: 'linha', style: 'justify-content:flex-start;gap:10px;flex-wrap:wrap' }, botao, status));
  }
  corpo.append(blocoNaComunidade());
  return h('div', { class: 'cartao comunidade' },
    h('div', { class: 'linha', style: 'justify-content:flex-start;gap:12px' }, h('span', { class: 'previa-ic', style: '--cor-d:#10b981' }, '🤝'), h('div', {}, h('h3', {}, 'Compartilhar resultados com a comunidade'), h('div', { class: 'sub' }, 'Opcional, anônimo e só quando você clicar.'))),
    corpo);
}

/* O que volta para quem participa: tamanho da comunidade e, para a placa desta máquina, a média de cada modelo medido
   nela por outras pessoas. Só médias; sem internet, o bloco simplesmente não aparece. */
function blocoNaComunidade() {
  const el = h('div', { class: 'comunidade-retorno' });
  const b = typeof S !== 'undefined' && S.mesa ? S.mesa.boss : null;
  const gpu = b ? (b.gpu ? b.gpu.nome : 'cpu') : null;
  _rpc('comunidade_resumo', { p_gpu: gpu }).then(d => {
    if (!d || !d.envios) { el.replaceChildren(h('p', { class: 'sub' }, 'Seja um dos primeiros: ainda há poucos resultados na comunidade.')); return; }
    const nome = b && b.gpu ? b.gpu.nome : 'computadores sem placa de vídeo';
    el.replaceChildren(
      h('p', { class: 'sub' }, h('b', {}, `${d.envios} resultado(s) de ${d.maquinas} máquina(s)`), ' já foram compartilhados.'),
      d.na_placa && d.na_placa.length
        ? h('div', {}, h('div', { class: 'sub', style: 'margin-bottom:4px' }, 'Medido por outras pessoas com ', h('b', {}, nome), ':'),
            h('table', { class: 'tabela-compacta' },
              h('thead', {}, h('tr', {}, h('th', {}, 'Modelo'), h('th', { class: 'num' }, 'Nota'), h('th', { class: 'num' }, 'tok/s'), h('th', { class: 'num' }, 'Envios'))),
              h('tbody', {}, d.na_placa.map(x => h('tr', {}, h('td', {}, x.modelo), h('td', { class: 'num' }, x.nota ?? '—'), h('td', { class: 'num' }, x.tps ?? '—'), h('td', { class: 'num' }, String(x.envios)))))))
        : h('p', { class: 'sub' }, 'Ninguém com ', h('b', {}, nome), ' enviou ainda. O seu seria o primeiro.'));
  }).catch(() => {});
  return el;
}
