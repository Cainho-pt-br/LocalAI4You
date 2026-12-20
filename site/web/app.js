'use strict';
/* Local Intelligence — painel. Sem dependências e sem rede externa: funciona offline.
   Estrutura: base.js (helpers) · calc.js (motor da calculadora) · calc-ui.js · app-*.js (uma página cada) · este arquivo (estado, tarefas, rotas). */

const ABAS = [['radar', 'Radar', 'Descobrir'], ['calculadora', 'Calculadora'],
              ['modelos', 'Meus modelos', 'Seus modelos'], ['medir', 'Medir'], ['decidir', 'Decidir'],
              ['guias', 'Guias e ajuda', 'Começar e sistema'], ['parque', 'Parque'], ['offline', 'Offline']];
// No site, o menu começa pelo que funciona online; o que precisa do app baixado fica num grupo próprio.
const ABAS_PUBLICO = [['radar', 'Radar', 'Descobrir'], ['calculadora', 'Calculadora'], ['guias', 'Guias e ajuda'],
                      ['modelos', 'Meus modelos', 'No app baixado'], ['medir', 'Medir e duelos'], ['decidir', 'Decidir'], ['offline', 'Offline']];
const ANTIGAS = { esquadra: 'modelos', lab: 'medir' };   // links salvos de versões anteriores
const S = { aba: 'decidir', guiasSub: 'usar', mesa: null, saude: null, jobs: [], jobsVistos: {}, radarInfo: null, calc: null, calcT: 0, filtroRadar: { maquina: '', papel: '', comunidade: false, antigos: false, cap: '', ordem: 'prioridade', pagina: 0 } };
const papelPorId = id => (S.mesa?.papeis || []).find(p => p.id === id);

// ---------------------------------------------------------------- máquina controlada (esta ou outra do parque, pelo tailnet)
async function carregarMaquinas() {
  try { S.maquinas = await api('/api/maquinas'); } catch (e) { S.maquinas = { remotas: [], parque: [] }; }
  desenharAlvo();
}
function desenharAlvo() {
  const el = $('#alvo'), rem = S.maquinas?.remotas || [];
  if (!rem.length) { el.replaceChildren(); return; }
  const sel = h('select', { 'aria-label': 'Máquina controlada', onchange: ev => escolherAlvo(ev.target.value) },
    h('option', { value: '', selected: !LI.alvo }, 'Esta máquina'),
    rem.map(m => h('option', { value: m.id, selected: m.id === LI.alvo }, `${m.online ? '● ' : '○ '}${m.nome}${m.online ? '' : ' (desligada)'}`)));
  el.replaceChildren(h('label', {}, h('span', { class: 'sub' }, 'Controlando'), sel));
}
async function escolherAlvo(id) {
  LI.alvo = id || '';
  try { sessionStorage.setItem('li-alvo', LI.alvo); } catch (e) { /* ok */ }
  S.mesa = null; S.saude = null; S.jobs = []; S.jobsVistos = {}; S.calcT = 0; S.radarInfo = null;
  S.filtroRadar.maquina = LI.alvo || '';
  desenharBannerAlvo(); desenharStatus(); desenhar();
  await Promise.all([carregarSaude(), carregarMesa(), carregarJobs()]);
  desenharBannerAlvo(); desenharAbas(); desenharStatus(); desenhar();
}
function desenharBannerAlvo() {
  const el = $('#banner-alvo');
  if (!LI.alvo) { el.replaceChildren(); el.className = ''; return; }
  const m = (S.maquinas?.remotas || []).find(x => x.id === LI.alvo) || { nome: LI.alvo };
  const sem = S.mesa && !S.mesa.radar?.existe;
  el.className = 'banner-alvo';
  el.replaceChildren(h('div', { class: 'linha' }, h('div', {}, h('b', {}, `Você está controlando: ${m.nome}`), h('div', { class: 'sub' }, 'Tudo aqui — medir, baixar, aposentar, radar — roda LÁ, com o hardware e os modelos dessa máquina.')),
    h('div', { class: 'linha' }, sem ? h('span', { class: 'chip warn' }, 'sem radar') : null,
      h('button', { class: 'btn mini', onclick: sincronizarRadar }, 'Enviar o radar desta máquina para lá'),
      h('button', { class: 'btn mini', onclick: () => escolherAlvo('') }, 'Voltar para esta máquina'))));
}
async function sincronizarRadar() {
  try {
    const d = await api('/api/maquinas/sincronizar-radar', { id: LI.alvo });
    toast(`Radar enviado: ${d.total} modelos. O encaixe é recalculado com o hardware de lá.`);
    await carregarMesa(); desenharBannerAlvo(); desenhar();
  } catch (e) { toast(e.message, 9000); }
}

// ---------------------------------------------------------------- fila de tarefas pesadas
/* O servidor roda uma tarefa pesada por vez (download, benchmark, sonda…) e recusa a segunda. Em vez de erro, o painel guarda o
   pedido numa fila (neste navegador) e o inicia sozinho quando a atual terminar. A barra de baixo mostra o que está na fila. */
const ROTAS_PESADAS = { '/api/baixar': c => `Baixar ${c.pull}`, '/api/bench': c => `Medir ${(c.modelos || []).map(nomeCurtoFila).join(', ') || 'modelos'}`,
  '/api/sonda': c => `Teste de memória de ${(c.modelos || []).map(nomeCurtoFila).join(', ')}`, '/api/atualizar': () => 'Procurar versões corrigidas',
  '/api/desafio': c => `Testar ${c.candidato}`, '/api/duelo': c => `Duelo ${nomeCurtoFila(c.a)} × ${nomeCurtoFila(c.b)}`,
  '/api/offline/exportar': () => 'Exportar kit offline', '/api/inventario/importar': () => 'Trazer modelo para o Ollama', '/api/offline/verificar': c => `Verificar ${c.modelo}` };
function nomeCurtoFila(id) { return typeof nomeAmigavelModelo === 'function' ? nomeAmigavelModelo(id) : String(id || ''); }
const chaveFila = () => 'li-fila:' + (LI.alvo || 'local');
function lerFila() { try { return JSON.parse(localStorage.getItem(chaveFila()) || '[]'); } catch (e) { return []; } }
function gravarFila(f) { try { localStorage.setItem(chaveFila(), JSON.stringify(f)); } catch (e) { /* sem armazenamento: a fila vale só nesta aba */ } S.filaMem = f; }
const filaAtual = () => { const f = lerFila(); return f.length || !S.filaMem ? f : S.filaMem; };
const _apiDireto = api;
// eslint-disable-next-line no-global-assign
api = async function (caminho, corpo) {
  try { return await _apiDireto(caminho, corpo); }
  catch (e) {
    if (!(caminho in ROTAS_PESADAS) || corpo === undefined || !/tarefa pesada em andamento/i.test(e.message)) throw e;
    const f = filaAtual(), igual = x => x.rota === caminho && JSON.stringify(x.corpo) === JSON.stringify(corpo);
    let pos = f.findIndex(igual) + 1;
    if (!pos) { f.push({ rota: caminho, corpo, titulo: ROTAS_PESADAS[caminho](corpo), em: Date.now() }); gravarFila(f); pos = f.length; }
    toast(`⏳ Na fila (${pos}º): ${f[pos - 1].titulo}. Começa sozinho quando a tarefa atual terminar. Deixe o painel aberto.`, 9000);
    carregarJobs();
    return { na_fila: pos };
  }
};
async function andarFila(pesadaRodando) {
  if (pesadaRodando || S.filaIniciando) return;
  const f = filaAtual();
  if (!f.length) return;
  S.filaIniciando = true;
  const item = f.shift(); gravarFila(f);
  try { await _apiDireto(item.rota, item.corpo); toast(`▶ Começou: ${item.titulo}.`, 5000); }
  catch (e) {
    if (/tarefa pesada em andamento/i.test(e.message)) { f.unshift(item); gravarFila(f); }   // outra tarefa entrou antes: tenta de novo depois
    else toast(`❌ Não deu para começar “${item.titulo}”: ${e.message}`, 10000);
  } finally { S.filaIniciando = false; }
}
function tirarDaFila(i) { const f = filaAtual(); f.splice(i, 1); gravarFila(f); carregarJobs(); }

// ---------------------------------------------------------------- dados
async function carregarSaude() {
  try { S.saude = await api('/api/saude'); } catch (e) { S.saude = null; }
  desenharStatus();
}
async function carregarMesa() {
  if (window.LI_PUBLIC_MODE) { S.mesa = null; return; }
  try { S.mesa = await api('/api/mesa'); } catch (e) { toast('Falha ao carregar a mesa de decisão: ' + e.message); }
}
async function carregarJobs() {
  let ext = null;
  try { const d = await api('/api/jobs'); S.jobs = d.jobs; ext = d.externa; } catch (e) { return; }
  // todas as tarefas rodando, a pesada (benchmark, download…) em cima: a varredura não pode esconder o progresso do benchmark
  const PESADAS = ['bench', 'sonda', 'desafio', 'duelo', 'atualizar', 'baixar', 'download', 'exportar', 'verificar', 'importar'];
  S.jobsOcultos = S.jobsOcultos || new Set();
  S.jobsCancelados = S.jobsCancelados || new Set();
  const rodando = S.jobs.filter(j => j.estado === 'rodando' && !S.jobsOcultos.has(j.id))
    .sort((a, b) => (PESADAS.includes(b.tipo) ? 1 : 0) - (PESADAS.includes(a.tipo) ? 1 : 0));
  const barra = $('#tarefa-barra');
  const faixa = (titulo, msg, pct, eta, extra, cls) => h('div', { class: 'tarefa' + (cls ? ' ' + cls : '') },
    h('div', { class: 'tarefa-txt' }, h('span', {}, `${titulo} — ${msg || ''}`),
      h('span', {}, [pct != null ? Math.round(pct) + '%' : '', eta ? ` · faltam ~${Math.ceil(eta / 60)} min` : ''].join(''), ' ', extra || null)),
    h('div', { class: 'barra' }, h('i', { style: `width:${pct || 3}%` })));
  const faixas = rodando.map(rod => {
    const cancelando = S.jobsCancelados.has(rod.id) || /^cancelando/.test(rod.msg || '');
    if (cancelando) {
      // o servidor para na próxima etapa (uma varredura pode levar alguns minutos para soltar): explica e deixa esconder
      return h('div', { class: 'tarefa cancelando' }, h('div', { class: 'tarefa-txt' },
        h('span', {}, `⏹ ${rod.titulo}: cancelando. Ela para ao fim da etapa atual (pode levar alguns minutos) e não atrapalha as outras tarefas.`),
        h('button', { class: 'btn mini', title: 'Esconder este aviso. A tarefa termina sozinha em segundo plano.', onclick: () => { S.jobsOcultos.add(rod.id); carregarJobs(); } }, 'Esconder')));
    }
    return faixa(rod.titulo, rod.msg, rod.pct, rod.eta_s,
      h('button', { class: 'btn mini', onclick: () => { S.jobsCancelados.add(rod.id); carregarJobs(); api('/api/cancelar', { job: rod.id }).then(() => toast('Cancelando: a tarefa para ao fim da etapa atual.')); } }, 'Cancelar'));
  });
  if (ext && !rodando.some(j => PESADAS.includes(j.tipo))) {  // tarefa pesada rodando no terminal (python cli.py bench…): o painel mostra e não deixa disputar a GPU
    const pct = ext.total ? Math.round(100 * (ext.feitos || 0) / ext.total) : null;
    faixas.unshift(faixa(ext.titulo, ext.msg, pct, ext.eta_s));
  }
  const pesadaRodando = rodando.some(j => PESADAS.includes(j.tipo)) || S.jobs.some(j => j.estado === 'rodando' && PESADAS.includes(j.tipo)) || !!ext;
  const fila = filaAtual();
  fila.forEach((it, i) => faixas.push(h('div', { class: 'tarefa fila' }, h('div', { class: 'tarefa-txt' },
    h('span', {}, `⏳ Na fila (${i + 1}º): ${it.titulo}. Começa quando a anterior terminar.`),
    h('button', { class: 'btn mini', onclick: () => tirarDaFila(i) }, 'Tirar da fila')))));
  barra.className = faixas.length ? 'on' : '';
  barra.replaceChildren(...faixas);
  await andarFila(pesadaRodando);
  for (const j of S.jobs) {
    const antes = S.jobsVistos[j.id];
    S.jobsVistos[j.id] = j.estado;
    if (antes === 'rodando' && j.estado !== 'rodando') await aoTerminarJob(j);
  }
}
async function aoTerminarJob(j) {
  if (j.estado === 'concluido') {
    if (j.tipo === 'download') {
      toast('✅ Modelo instalado! Pronto para conversar ou testar no seu PC.', 12000, [
        { texto: '💬 Como conversar', onclick: () => { S.guiasSub = 'usar'; irPara('guias'); } },
        { texto: 'Testar agora', onclick: () => irPara('medir') }
      ]);
    } else if (j.tipo === 'importar' && j.resultado?.modelo) {
      const idInv = j.resultado.id_inventario;
      toast(`✅ Agora é ${j.resultado.modelo} no Ollama. A cópia original continua onde estava: apague para liberar o espaço repetido.`, 20000, [
        { texto: 'Apagar a cópia original', onclick: async () => { const inv = await carregarInventario(true); const it = (inv?.itens || []).find(x => x.id === idInv); if (it) apagarInventario(it); else toast('A cópia original não está mais lá.'); } },
        { texto: 'Medir agora', onclick: () => iniciarBench([j.resultado.modelo]) }
      ]);
    } else if (j.tipo === 'atualizar' && (j.resultado?.atualizados || []).length) {
      const ms = j.resultado.atualizados;
      toast(`↻ ${ms.length} modelo(s) ganharam arquivo novo: ${ms.map(nomeCurtoFila).join(', ')}. A nota antiga era do arquivo anterior e foi para “aposentados”. Meça de novo para ter a nota da versão nova.`, 20000, [
        { texto: 'Medir de novo', onclick: () => api('/api/bench', { modelos: ms }).then(r => { if (!r.na_fila) toast('Medição iniciada: acompanhe na barra de baixo.'); carregarJobs(); }).catch(e => toast(e.message, 8000)) }
      ]);
    } else {
      const detalhe = j.msg && /Nada novo|Nenhum item|itens medidos/i.test(j.msg) ? j.msg : 'concluído';
      const semNovos = /Nada novo|Nenhum item/i.test(detalhe);
      const ic = semNovos ? 'ℹ' : '✅';
      const acoes = j.tipo === 'bench' && !semNovos ? [
        { texto: 'Ver em Decidir →', onclick: () => irPara('decidir') },
        { texto: 'Comparar em Meus modelos', onclick: () => irPara('modelos') }
      ] : null;
      toast(`${ic} ${j.titulo}: ${detalhe}`, semNovos || acoes ? 11000 : 6000, acoes);
    }
  }
  if (j.estado === 'concluido' && ['bench', 'desafio', 'duelo'].includes(j.tipo) && typeof momentoDeValor === 'function' && !/Nada novo|Nenhum item/i.test(j.msg || '')) momentoDeValor('medicao');
  else if (j.estado === 'erro') toast(`❌ ${j.titulo}: ${j.erro}`, 9000);
  else if (j.estado !== 'concluido') toast(`${j.titulo}: ${j.estado}`);
  await carregarMesa(); await carregarSaude();
  S.calcT = 0;  // catálogo da calculadora muda com varredura e medição
  S.inv = null; // download, importação e remoção mudam o que está no disco
  if (j.tipo === 'varredura') S.radarInfo = null;
  if ((j.tipo === 'desafio' || j.tipo === 'duelo') && j.estado === 'concluido' && j.resultado?.veredito) {
    const v = (S.mesa?.vereditos || []).find(x => x.id === j.resultado.veredito);
    if (v) abrirVeredito(v);
  }
  desenhar();
}

// ---------------------------------------------------------------- navegação e status
function irPara(aba) { S.aba = aba; location.hash = aba; desenhar(); window.scrollTo({ top: 0 }); }
function desenharAbas() {
  const pend = S.mesa ? (S.mesa.acoes || []).filter(a => a.prioridade <= 2).length : 0;
  const mostrarParque = (S.mesa?.maquinas_parque ?? 1) > 1 || S.aba === 'parque';
  const itens = [];
  let grupoPendente = null;
  for (const [id, nome, grupo] of (window.LI_PUBLIC_MODE ? ABAS_PUBLICO : ABAS)) {
    if (grupo) grupoPendente = grupo;
    if (id === 'parque' && !mostrarParque) continue;
    if (grupoPendente) { itens.push(h('div', { class: 'grupo' }, grupoPendente)); grupoPendente = null; }
    itens.push(h('button', { role: 'tab', 'aria-selected': S.aba === id ? 'true' : 'false', onclick: () => irPara(id) }, nome, id === 'decidir' && pend ? h('span', { class: 'badge', title: `${pend} ação(ões) pedem sua atenção` }, pend) : null));
  }
  $('#abas').replaceChildren(...itens);
}
// ---------------------------------------------------------------- tema claro/escuro
function temaAtual() {
  try {
    const salvo = localStorage.getItem('li-tema');
    if (salvo === 'light' || salvo === 'dark') return salvo;
  } catch (x) {}
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}
function rotuloTema(bt, t) {
  bt.replaceChildren(h('span', { 'aria-hidden': 'true' }, t === 'dark' ? '🌙' : '☀'), h('span', { class: 'tema-txt' }, t === 'dark' ? 'Modo Escuro' : 'Modo Claro'));
}
function aplicarTema(t) {
  document.documentElement.setAttribute('data-theme', t);
  try { localStorage.setItem('li-tema', t); } catch (x) {}
  const bt = $('#btn-tema');
  if (bt) rotuloTema(bt, t);
}
function alternarTema() {
  const prox = temaAtual() === 'dark' ? 'light' : 'dark';
  aplicarTema(prox);
}
function inicializarTema() {
  const bt = $('#btn-tema');
  if (bt) {
    bt.onclick = alternarTema;
    rotuloTema(bt, temaAtual());
  }
}
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', inicializarTema);
} else {
  inicializarTema();
}
aplicarTema(temaAtual());

async function fecharApp() {
  if (!confirm('Fechar o Local AI 4 You? Para abrir de novo, use o atalho “Local AI 4 You”.')) return;
  try { await api('/api/encerrar', {}); } catch (e) { /* já fechou */ }
  document.body.replaceChildren(h('div', { class: 'app-fechado' }, h('h1', {}, 'Local AI 4 You fechado'), h('p', { class: 'sub' }, 'Pode fechar esta aba. Para abrir de novo, use o atalho “Local AI 4 You”.')));
}
function desenharStatus() {
  const s = S.saude;
  const el = $('#status');
  if (window.LI_PUBLIC_MODE) { el.replaceChildren(h('span',{class:'pill'},h('i',{class:'dot ok'}),'Catálogo público · estimativas')); return; }
  if (!s) { el.replaceChildren(h('span', { class: 'pill' }, h('i', { class: 'dot bad' }), 'painel sem resposta')); return; }
  const gpu = s.gpu, kv = S.mesa?.kv_medido;
  el.replaceChildren(
    h('span', { class: 'pill', title: s.ollama.url }, h('i', { class: 'dot ' + (s.ollama.no_ar ? 'ok' : 'bad') }), s.ollama.no_ar ? `Ollama ${s.ollama.versao}` : 'Ollama desligado'),
    gpu ? h('span', { class: 'pill', title: gpu.nome }, h('i', { class: 'dot ok' }), `GPU: ${gpu.vram_livre_gb} de ${gpu.vram_gb} GB livres`) : null,
    kv ? h('span', { class: 'pill', title: `Medido: a memória cresceu ${kv.medido_gb} GB entre os contextos testados; ${kv.tipo} previa ${kv.previsto_gb[kv.tipo]} GB (via ${kv.modelo})` }, h('i', { class: 'dot ok' }), `cache ${kv.tipo} medido`) : null,
    h('span', { class: 'pill', title: 'Protocolo de benchmark' }, h('i', { class: 'dot' }), 'protocolo ' + s.protocolo),
    s.avisos_internos?.length ? h('span', { class: 'pill', title: s.avisos_internos.join('\n') }, h('i', { class: 'dot warn' }), `${s.avisos_internos.length} aviso(s)`) : null,
    LI.alvo ? null : h('button', { type: 'button', class: 'fechar-app', title: 'Encerra o Local AI 4 You neste computador (o Ollama continua)', onclick: fecharApp }, '⏻ Fechar o app'));
}

// ---------------------------------------------------------------- CALCULADORA (aba do painel; o motor e a interface vivem em calc.js / calc-ui.js)
async function pCalculadora() {
  const raiz = $('#p-calculadora');
  raiz.replaceChildren(h('div', { class: 'sub' }, 'Carregando o catálogo de modelos…'));
  try {
    const d = await garantirCalc();
    if (S.aba !== 'calculadora') return;
    LI_CALC_UI.montar(raiz, d);
  } catch (e) { raiz.replaceChildren(h('div', { class: 'pagina-topo' }, h('h1', {}, 'Calculadora de hardware')), h('div', { class: 'aviso-caixa' }, e.message), h('div', { style: 'margin-top:12px' }, h('button', { class: 'btn primario', onclick: () => irPara('radar') }, 'Ir para o radar'))); }
}

// ---------------------------------------------------------------- AJUDA
function pAjuda() {
  const cards = [
    ['1', 'Cabe no meu PC?', 'A calculadora estima o que cabe na GPU ou na RAM e quanto contexto sobra. No painel local, a sonda mede o uso real.'],
    ['2', 'É melhor que o meu modelo?', 'Só compare modelos testados com os mesmos itens e protocolo. O intervalo de confiança mostra a incerteza.'],
    ['3', 'Posso apagar o antigo?', 'Espere um substituto ganhar com evidência. Empate técnico é um resultado válido; não precisa trocar.']
  ];
  const evidencias = [
    ['MEDIDO', 'Rodou no computador indicado, com intervalo de confiança. Só vale comparar resultados do mesmo protocolo.'],
    ['ESTIMADO', 'Conta feita com tamanho do modelo e hardware. Velocidade em CPU é aproximada; confirme no seu PC.'],
    ['PRIORIDADE', 'Ajuda a escolher o que testar primeiro. Não é nota de qualidade.']
  ];
  $('#p-ajuda').replaceChildren(
    h('div',{class:'pagina-topo'},h('span',{class:'guia-kicker'},'LEIA SEM PRESSA'),h('h1',{},'Como ler os resultados'),h('p',{class:'sub'},'Um guia curto para entender o que o painel sabe, o que ele estima e qual próximo passo faz sentido.')),
    h('div',{class:'guia-grid'},cards.map(([n,t,d])=>h('article',{class:'guia-card'},h('span',{class:'guia-num'},n),h('h2',{},t),h('p',{},d)))),
    h('h2',{class:'guia-sec'},'Três selos, três significados'),
    h('div',{class:'guia-grid'},evidencias.map(([t,d])=>h('article',{class:'guia-card'},h('span',{class:'chip'},t),h('p',{},d)))),
    h('div',{class:'guia-callout'},h('b',{},'Uma regra prática'),h('p',{},'Se a diferença entre dois modelos não supera a incerteza, trate como empate. Prefira o que já funciona para você e evite baixar ou apagar por impulso.')),
    h('h2',{class:'guia-sec'},'Seu caminho em quatro passos'),
    h('ol',{class:'guia-passos'},h('li',{},'Escolha seu hardware na Calculadora.'),h('li',{},'Confira a quantização e o contexto recomendados.'),h('li',{},'No painel baixado, meça modelos instalados com o mesmo protocolo.'),h('li',{},'Compare evidências; só então decida manter, testar ou aposentar.')),
    h('a',{class:'btn primario',href:'#guias'},'Quero um passo a passo para usar IA local'),
    h('details',{class:'dica-clean guia-detalhes'},h('summary',{},'Detalhes técnicos: notas, margem (±), quantização e glossário'),
    h('h3', {}, 'As três perguntas'),
    h('ol', {}, h('li', {}, h('b', {}, 'Cabe? '), 'O painel calcula, com o tamanho exato do arquivo e a arquitetura do modelo, se ele cabe na máquina e com quanto contexto. Nos seus modelos instalados isso é MEDIDO (aba Medir → Sonda de contexto).'),
      h('li', {}, h('b', {}, 'É melhor do que o que eu já tenho? '), 'Só um teste responde. “Testar contra o modelo atual” ou “Duelo (A × B)” baixa, mede nos mesmos itens e compara. Se a diferença não passa do ruído, o veredito é “empate técnico” — e a decisão racional é manter o que já está instalado.'),
      h('li', {}, h('b', {}, 'O que eu apago? '), 'O painel mostra quem não se justifica: pior que o modelo atual, dominados por um menor e mais rápido, ou que só “lidera” por empate com um modelo bem menor (custo-benefício). “Aposentar” apaga, passa as funções a um herdeiro e guarda as notas em Meus modelos → Aposentados.')),
    h('h3', {}, 'Os três selos'),
    h('dl', {}, h('dt', {}, 'MEDIDO'), h('dd', {}, 'Rodou aqui, na sua GPU, no protocolo v2, com os mesmos itens para todos. Tem intervalo de confiança (±).'),
      h('dt', {}, 'ESTIMADO'), h('dd', {}, 'Conta de memória e velocidade usando o tamanho real dos arquivos e a configuração do modelo. Em máquinas sem GPU a velocidade vale ±2×.'),
      h('dt', {}, 'PRIORIDADE'), h('dd', {}, 'Nota de 0–100 de “vale testar?”: porte, recência, confiança do autor, adoção. NÃO mede qualidade — só ordena a fila de testes.')),
    h('h3', {}, 'Como ler a nota e o ±'),
    h('p', {}, 'A nota de cada função (0–100) é a média ponderada de acertos em testes públicos (MMLU-PT, MMLU-Pro, CAPITU, IFEval, BFCL, HumanEval, GSM8K e Visão). Com poucas dezenas de itens, a margem é grande: 78 ± 8 e 85 ± 7 NÃO são diferentes. Por isso as comparações usam bootstrap pareado e só declaram vencedor se o intervalo da diferença exclui zero e passa de 3 pontos.'),
    h('h3', {}, 'Quantização: do modelo e do cache de contexto'),
    h('p', {}, 'Quantizar o modelo (Q4_K_M, IQ3_S…) encolhe os pesos. Quantizar o cache de contexto (KV: f16, q8_0, q4_0) encolhe a memória da conversa, que cresce com o contexto. As duas coisas liberam memória, mas custam qualidade de formas diferentes — a aba Calculadora mostra os números do seu hardware e os comandos para ligar cada uma. Em “Radar → Outras quantizações” você vê todas as formas de baixar um modelo (Ollama e GGUF do Hugging Face) e se cada uma cabe.'),
    h('h3', {}, 'Calculadora de hardware'),
    h('p', {}, 'Escolha placa de vídeo (ou Mac, ou só processador), memória e uso: a calculadora mostra, para cada atividade, o modelo mais capaz que cabe, o de melhor equilíbrio e o leve/rápido, além de opções com muito contexto. É a mesma conta do painel, e dá para exportá-la como um arquivo HTML único para qualquer pessoa usar offline.'),
    h('h3', {}, 'Quando sair um modelo novo daqui a 2 meses'),
    h('ol', {}, h('li', {}, 'A vigia semanal (ou o botão “Atualizar radar”) detecta lançamentos dos laboratórios que você acompanha e mostra “NOVO” com a data.'),
      h('li', {}, 'O painel diz em quais máquinas ele cabe e em qual quantização — e você pode escolher outra no explorador de quantizações.'),
      h('li', {}, 'Clique em “Testar contra o modelo atual”: o mesmo protocolo mede o novato — e a comparação com o modelo atual é imediata, sem refazer nada.'),
      h('li', {}, 'Promova só nas funções em que ele ganhou e aposente quem sobrou sem função. O histórico de trocas fica registrado.')),
    h('h3', {}, 'Glossário rápido'),
    h('dl', {}, h('dt', {}, 'Quantização (Q4_K_M, IQ3_S…)'), h('dd', {}, 'Compressão dos pesos. Q4 é o padrão: perda pequena com ~1/4 do tamanho. Abaixo de 3 bits por peso a qualidade cai de forma perceptível — prefira um modelo menor em Q4.'),
      h('dt', {}, 'MoE (A3B, A4B…)'), h('dd', {}, 'Modelo com “especialistas”: tem 35B de parâmetros mas usa só ~3B por token. Ocupa memória como um 35B, mas roda rápido como um 3B.'),
      h('dt', {}, 'KV cache / contexto'), h('dd', {}, 'A memória da conversa. Cresce com o tamanho do contexto. O painel liga cache quantizado (q8_0) para caber mais contexto na VRAM.'),
      h('dt', {}, 'tok/s'), h('dd', {}, 'Tokens por segundo na geração. Em CPU é limitado pela banda da memória RAM; em GPU, pela VRAM.'),
      h('dt', {}, '100% na GPU'), h('dd', {}, 'Se qualquer parte do modelo vaza para a RAM do PC, a velocidade despenca. O benchmark só ranqueia quem fica 100% na GPU.')),
    h('h3', {}, 'Limites que você precisa conhecer'),
    h('ul', {}, h('li', {}, 'Os testes são públicos e curtos; não substituem experimentar o modelo no seu trabalho real.'),
      h('li', {}, 'HumanEval mede funções Python curtas — não é o mesmo que editar um repositório inteiro.'),
      h('li', {}, 'Visão mede leitura de notas fiscais, gráficos e painéis sintéticos; documentos reais escaneados com ruído podem exigir modelos maiores.'),
      h('li', {}, 'As notas do protocolo antigo (v1) não são comparáveis: o contexto era 2048 e as respostas eram cortadas em 512 tokens.'),
      h('li', {}, 'Na calculadora, “mais capaz” é regra de bolso (porte efetivo), não nota: só os modelos marcados MEDIDO foram testados.')))
  );
}

const PAGINAS = { decidir: pDecidir, modelos: pModelos, radar: pRadar, calculadora: pCalculadora, parque: pParque, offline: pOffline, medir: pMedir, ajuda: pAjuda, guias: pGuias };
function desenhar() {
  desenharAbas();
  for (const id of Object.keys(PAGINAS)) $('#p-' + id)?.classList.toggle('on', id === S.aba);
  PAGINAS[S.aba]();
  if (typeof desenharPrimeirosPassos === 'function') desenharPrimeirosPassos();
  if (typeof registrarEvento === 'function' && S._abaContada !== S.aba) { registrarEvento(S._abaContada ? 'aba' : 'pagina', { aba: S.aba }); S._abaContada = S.aba; }
}
function abaDoHash() {
  const raw = location.hash.slice(1);
  if (raw === 'ajuda') { S.guiasSub = 'ler'; return 'guias'; }
  const x = ANTIGAS[raw] || raw;
  return ABAS.some(a => a[0] === x) ? x : null;
}
async function iniciar() {
  S.aba = abaDoHash() || 'decidir';
  await carregarMaquinas();
  try { const a = sessionStorage.getItem('li-alvo') || ''; if (a && (S.maquinas.remotas || []).some(m => m.id === a)) { LI.alvo = a; S.filtroRadar.maquina = a; desenharAlvo(); desenharBannerAlvo(); } } catch (e) { /* ok */ }
  desenharAbas();
  await Promise.all([carregarSaude(), carregarMesa(), carregarJobs()]);
  // Primeira vez (nenhum modelo instalado): começa pelo Radar, que mostra o que baixar; o Decidir só faz sentido com modelos.
  if (!abaDoHash() && !window.LI_PUBLIC_MODE && S.mesa && !(S.mesa.instalados || []).length) S.aba = 'radar';
  desenharStatus();
  desenhar();
  if (typeof verificarAtualizacao === 'function') setTimeout(verificarAtualizacao, 1500);
  if (typeof avisarInstancias === 'function') avisarInstancias();
  setInterval(async () => { await carregarJobs(); if (S.aba === 'medir') desenharJobsMedir(); }, 2000);
  setInterval(async () => { const antes = S.saude?.ollama?.no_ar; await carregarSaude(); if (S.saude?.ollama?.no_ar !== antes && typeof desenharPrimeirosPassos === 'function') desenharPrimeirosPassos(); }, 15000);
  setInterval(carregarMaquinas, 30000);
}
window.addEventListener('hashchange', () => { const x = abaDoHash(); if (x && x !== S.aba) { S.aba = x; desenhar(); } });
iniciar();
