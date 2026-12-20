'use strict';
/* Página "Radar": o que existe de novo, o que cabe em cada máquina, e o explorador de quantizações (Ollama + Hugging Face). */

// Links para as páginas do modelo: Ollama E Hugging Face (modelo-base ou, se não achamos, a busca por GGUF).
function linksDoCandidato(c) {
  const L = [];
  if (c.origem === 'ollama' && c.familia) L.push(linkExterno(`https://ollama.com/library/${c.familia}`, 'Ollama'));
  const repo = c.repo || (c.origem === 'hf' ? String(c.id).replace(/^hf:/, '') : null);
  if (repo) L.push(linkExterno(urlHF(repo), 'Hugging Face'));
  else L.push(linkExterno(`https://huggingface.co/models?search=${encodeURIComponent(c.nome + ' gguf')}&sort=downloads`, 'Buscar no Hugging Face'));
  return L.filter(Boolean);
}

async function garantirCalc() {
  if (S.calc && Date.now() - S.calcT < 60000) return S.calc;
  const d = await api('/api/calc/dados');
  if (d.vazio) throw new Error('O radar ainda não rodou: faça a primeira varredura.');
  d._buscarMais = c => api('/api/quants?candidato=' + encodeURIComponent(c.id));
  d._aoTestar = async (c, papelId, pull) => { fecharDialogo(); if (await irParaMaquina(S.filtroRadar.maquina)) abrirTeste(c.id, papelId, pull); };
  d._aoInstalar = async (c, papelId, pull) => { fecharDialogo(); if (await irParaMaquina(S.filtroRadar.maquina)) abrirInstalar(c.id, papelId, pull); };
  d._aoDuelo = (a, b, papelId) => { fecharDialogo(); iniciarDueloRapido(a, b, papelId); };
  d._instalados = () => (S.mesa?.instalados || []).map(x => x.id);
  S.calc = d; S.calcT = Date.now();
  return d;
}

/* Quantizações de UM modelo, calculadas para a máquina escolhida: tabela com tamanho, qualidade, se cabe, contexto máximo e
   velocidade estimada; cache de contexto (f16/q8_0/q4_0); comandos prontos. Consulta o Hugging Face para listar também os GGUF
   dos quantizadores conhecidos (unsloth, bartowski…), que o Ollama baixa com `hf.co/repo:quantização`. */
async function abrirQuants(candId, papelId, maquinaId) {
  let dados;
  try { dados = await garantirCalc(); } catch (e) { toast(e.message, 8000); return; }
  const c = dados.candidatos.find(x => x.id === candId);
  if (!c) { toast('Esse modelo não está no catálogo da última varredura.'); return; }
  const m = (dados.maquinas || []).find(x => x.id === (maquinaId || S.filtroRadar.maquina)) || dados.maquinas[0];
  const maq = { ...m, reserva_vram_gb: dados.reserva_vram_gb ?? 1.3 };
  Calc.configurar(dados.constantes);
  window.LI_DADOS_PAPEIS = dados.papeis;
  LI_CALC_UI.dialogoModelo({ c, maq, op: { kv: dados.kv_cache_ollama || 'q8_0', ctx: null }, papelId: papelId || (c.papeis[0] || 'chat_pt'),
    buscarMais: () => dados._buscarMais(c), aoTestar: pull => dados._aoTestar(c, papelId || c.papeis[0], pull), aoInstalar: pull => dados._aoInstalar(c, papelId || c.papeis[0], pull),
    aoDuelo: maq.local && dados._aoDuelo ? (a, b) => dados._aoDuelo(a, b, papelId || c.papeis[0]) : null,
    instalados: dados._instalados ? dados._instalados() : [], rotuloMaquina: m.nome });
}

// ---------------------------------------------------------------- RADAR
function radarAvancado() { try { return localStorage.getItem('li-radar-avancado') === '1'; } catch (e) { return false; } }
function trocarRadar(avancado) { try { localStorage.setItem('li-radar-avancado', avancado ? '1' : '0'); } catch (e) { /* ok */ } pRadar(); window.scrollTo({ top: 0 }); }
/* App baixado: a mesma tela simples do site, para o hardware DESTE computador, com o botão de instalar. */
async function pRadarSimples(raiz) {
  await pRadarPublico(raiz);
  const acoes = raiz.querySelector('.radar-acoes');
  if (acoes) acoes.insertBefore(h('button', { class: 'btn mini', onclick: () => trocarRadar(true) }, '⚙ Modo avançado'), acoes.lastChild);
}
async function pRadar() {
  const raiz = $('#p-radar'), f = S.filtroRadar;
  if (window.LI_PUBLIC_MODE) return pRadarPublico(raiz);
  if (!S.mesa) return;
  if (!radarAvancado()) return pRadarSimples(raiz);
  if (!S.calc) { try { await garantirCalc(); } catch (e) { /* radar ainda não rodou */ } }
  const local = S.mesa.boss?.id || 'local';
  const maquinas = (S.calc?.maquinas || []).map(x => ({ id: x.id, nome: x.nome || x.id }));
  const maqLista = maquinas.length ? maquinas : [{ id: local, nome: S.mesa.boss?.nome || 'Este computador' }];
  if (!maqLista.some(m => m.id === f.maquina)) f.maquina = maqLista.some(m => m.id === local) ? local : maqLista[0].id;
  const maqSel = h('select', {}, maqLista.map(m => h('option', { value: m.id, selected: m.id === f.maquina }, m.id === local ? `${m.nome} (este computador)` : m.nome)));
  const papSel = h('select', {}, h('option', { value: '' }, 'Todas as funções'), S.mesa.papeis.map(p => h('option', { value: p.id, selected: p.id === f.papel }, p.rotulo)));
  const cCom = h('input', { type: 'checkbox', checked: f.comunidade }), cAnt = h('input', { type: 'checkbox', checked: f.antigos });
  const capSel = h('select', {}, [['', 'Qualquer'], ['vision', '👁 Visão (imagens)'], ['tools', '🛠 Ferramentas'], ['thinking', '🧠 Raciocínio'], ['audio', '🔊 Áudio']].map(([v, t]) => h('option', { value: v, selected: v === f.cap }, t)));
  const ordSel = h('select', {}, [['prioridade', 'Prioridade de teste'], ['capacidades', 'Mais capacidades declaradas'], ['menor', 'Menor tamanho primeiro'], ['rapido', 'Mais rápido (estimado)'], ['recente', 'Mais recente']].map(([v, t]) => h('option', { value: v, selected: v === f.ordem }, t)));
  const recarregar = () => { f.maquina = maqSel.value; f.papel = papSel.value; f.comunidade = cCom.checked; f.antigos = cAnt.checked; f.cap = capSel.value; f.ordem = ordSel.value; f.pagina = 0; pRadar(); };
  [maqSel, papSel, cCom, cAnt, capSel, ordSel].forEach(e => e.addEventListener('change', recarregar));
  const rd = S.mesa.radar;
  const topo = [
    h('div', { class: 'radar-modo' }, h('button', { class: 'btn mini', onclick: () => trocarRadar(false) }, '← Voltar para o modo simples: o melhor para o seu computador')),
    h('div', { class: 'pagina-topo' }, h('div', { class: 'linha topo' }, h('div', {}, h('h1', {}, 'Radar de modelos'), h('p', { class: 'sub' }, 'Varre a biblioteca do Ollama e os laboratórios no Hugging Face e calcula o que CABE em cada máquina.')),
      h('div', { class: 'linha' }, rd.existe ? h('span', { class: 'sub' }, rd.embutido ? `Catálogo de ${fmtData(rd.criado)} · ${rd.total} candidatos` : `Última varredura ${fmtIdade(rd.idade_dias)} · ${rd.total} candidatos`) : null,
        h('button', { class: 'btn primario', title: 'Baixa o catálogo do dia (o projeto varre Ollama e Hugging Face todo dia). Leva segundos.', onclick: () => varrer(true) }, '↻ Atualizar radar'),
        temVarreduraRapida() ? h('button', { class: 'btn mini fantasma', title: 'Refaz a varredura inteira nesta máquina, página por página. Leva de 10 a 30 min; só vale se você precisa de algo lançado nas últimas horas.', onclick: () => varrer(true, true) }, 'Varredura completa (lenta)') : null))),
    rd.existe ? null : h('div', { class: 'vazio' }, 'O radar ainda não tem lista. Clique em “Atualizar radar” (leva segundos).'),
    rd.embutido ? h('div', { class: 'info-caixa', style: 'margin-bottom:14px' }, h('b', {}, 'Catálogo que veio com o app '), `(de ${fmtData(rd.criado)}). Já dá para escolher o que baixar. “Atualizar radar” traz a lista de hoje em segundos.`) : null,
    (S.mesa.ritmo || []).length ? h('details', { class: 'dica-clean', style: 'margin-bottom:18px' },
      h('summary', {}, '📈 Ritmo de lançamentos das famílias que você usa'),
      h('div', { style: 'margin-top:6px' },
        S.mesa.ritmo.map(r => h('div', { class: 'sub', style: 'margin-top:5px' }, h('b', {}, r.familia), ': ' + r.versoes.map(v => `${v.nome} (${v.lancamento})`).join(' → '),
          r.intervalo_medio_dias ? ` · nova a cada ~${fmtN(r.intervalo_medio_dias / 30, 1)} meses` : ' · 1 versão no radar',
          ` · última há ${r.dias_desde_a_ultima} dias`,
          r.proxima_em_dias != null ? (r.proxima_em_dias > 0 ? ` → próxima em ~${r.proxima_em_dias} dias` : ' → janela aberta p/ lançamento') : '')),
        h('div', { class: 'sub', style: 'margin-top:6px;font-size:.76rem' }, 'Tendência estimada via datas reais de lançamento do Hugging Face.'))) : null,
    h('div', { class: 'filtros' }, maqLista.length > 1 ? h('label', { class: 'campo' }, 'Para a máquina', maqSel) : null, h('label', { class: 'campo' }, 'Função', papSel), h('label', { class: 'campo', title: 'O que o modelo DECLARA aceitar (o Ollama informa por tamanho: o gemma3 270M não enxerga imagens, o 4B sim)' }, 'Declara', capSel), h('label', { class: 'campo' }, 'Ordenar por', ordSel),
      h('label', { class: 'chk' }, cCom, 'incluir ajustes de comunidade'), h('label', { class: 'chk' }, cAnt, 'incluir modelos com mais de 9 meses'))];
  raiz.replaceChildren(...topo, h('div', { id: 'radar-lista' }, h('div', { class: 'sub' }, 'Carregando…')));
  garantirCalc().then(() => { /* só aquece o catálogo para abrir as quantizações sem espera */ }).catch(() => { });
  if (!rd.existe) return;
  try {
    const [r, info] = await Promise.all([api(`/api/radar?maquina=${f.maquina}&papel=${f.papel}&comunidade=${f.comunidade ? 1 : 0}&antigos=${f.antigos ? 1 : 0}&limite=400`), api('/api/radar/info')]);
    S.radarInfo = info;
    const lista = $('#radar-lista');
    if (!lista) return;
    const novos = info.primeira_varredura || rd.embutido ? [] : (info.apareceram || []);
    const chaveNovos = (info.desde || '') + '|' + novos.map(x => x.id || x.nome).sort().join(',');
    let jaViuNovos = false;
    try { jaViuNovos = localStorage.getItem('li-radar-novos-vistos') === chaveNovos; } catch (x) {}

    let bannerNovos = null;
    if (info.primeira_varredura && !rd.embutido) {
      bannerNovos = h('div', { class: 'info-caixa' }, 'Esta varredura é a linha de base. Da próxima vez, aqui aparece tudo que surgiu desde hoje.');
    } else if (novos.length && !jaViuNovos) {
      bannerNovos = h('div', { class: 'aviso-caixa', style: 'display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap' },
        h('div', {},
          h('b', {}, `✨ ${novos.length} modelo(s) novo(s) desde ${(info.desde || '').slice(0, 10)}: `),
          novos.slice(0, 10).map(x => nomeAmigavelModelo(x.nome)).join(', '),
          h('span', { class: 'sub', style: 'margin-left:6px' }, '(destacados com ★ NOVO no feed abaixo)')),
        h('button', {
          class: 'btn mini',
          title: 'Marcar como visto e ocultar esta notificação até a próxima novidade',
          onclick: () => {
            try { localStorage.setItem('li-radar-novos-vistos', chaveNovos); } catch (x) {}
            bannerNovos.remove();
          }
        }, '✓ Já vi (ocultar aviso)'));
    }

    const ordenar = {
      prioridade: (a, b) => b.prioridade.pontos - a.prioridade.pontos,
      capacidades: (a, b) => (b.caps || []).length - (a.caps || []).length || b.prioridade.pontos - a.prioridade.pontos,
      menor: (a, b) => (a.encaixe.variante?.bytes || 0) - (b.encaixe.variante?.bytes || 0),
      rapido: (a, b) => ((b.encaixe.tps_est?.[0] || 0) + (b.encaixe.tps_est?.[1] || 0)) - ((a.encaixe.tps_est?.[0] || 0) + (a.encaixe.tps_est?.[1] || 0)),
      recente: (a, b) => (a.dias ?? 1e9) - (b.dias ?? 1e9)
    }[f.ordem] || ((a, b) => 0);
    const filtrados = r.candidatos.filter(c => !f.cap || (c.caps || []).includes(f.cap)).sort(ordenar);
    const ehEsp = c => !!infoEspecial(c) && !(c.papel === 'visao' && /ocr/.test(Calc.especialidade ? Calc.especialidade(c) : ''));
    const todos = filtrados.filter(c => !ehEsp(c)), especiais = filtrados.filter(ehEsp);
    const POR_PAGINA = 12, paginas = Math.max(1, Math.ceil(todos.length / POR_PAGINA));
    f.pagina = Math.min(Math.max(f.pagina || 0, 0), paginas - 1);
    const fatia = todos.slice(f.pagina * POR_PAGINA, (f.pagina + 1) * POR_PAGINA);
    const irPagina = n => { f.pagina = n; pRadar(); window.scrollTo({ top: 0, behavior: 'smooth' }); };
    const nav = () => paginas > 1 ? h('div', { class: 'linha', style: 'justify-content:center;gap:8px;margin:14px 0' },
      h('button', { class: 'btn mini', disabled: f.pagina === 0, onclick: () => irPagina(f.pagina - 1) }, '← Anterior'),
      h('span', { class: 'sub' }, `Página ${f.pagina + 1} de ${paginas} · ${todos.length} modelos`),
      h('button', { class: 'btn mini', disabled: f.pagina >= paginas - 1, onclick: () => irPagina(f.pagina + 1) }, 'Próxima →')) : null;
    lista.replaceChildren(
      bannerNovos,
      titulo(`Melhores opções para ${(maqLista.find(m => m.id === f.maquina) || {}).nome || f.maquina}`, 'Cada cartão mostra a comparação direta com o seu modelo atual naquele uso para você saber na hora se vale a pena testar. Clique no nome para ver o mesmo modelo em outros tamanhos.'),
      fatia.length ? [h('div', { class: 'radar-grid-3' }, fatia.map((c, i) => cartaoCandidato(c, f.ordem === 'prioridade' ? f.pagina * POR_PAGINA + i : null))), nav()] : h('div', { class: 'vazio' }, 'Nenhum candidato cabe nessa máquina com esses filtros.'),
      especiais.length ? h('details', { class: 'cartao radar-especiais' },
        h('summary', {}, `🎯 Modelos de uso específico (${especiais.length}) — não são para conversar`),
        h('p', { class: 'sub' }, 'Medicina, leitura de documentos, agentes de tela, tradução, filtros… Ficam fora da fila principal porque foram treinados para uma tarefa só. O “?” de cada cartão explica para que serve.'),
        h('div', { class: 'radar-grid-3' }, especiais.slice(0, 30).map(c => cartaoCandidato(c, null)))) : null);
  } catch (e) { $('#radar-lista')?.replaceChildren(h('div', { class: 'aviso-caixa' }, e.message)); }
}
// ---------------------------------------------------------------- RADAR do site (e do painel sem Ollama): tudo que cabe, em ordem
const USO_CURTO = { chat_pt: 'Conversa', codigo: 'Código', agente: 'Agentes', regras: 'Extrair dados e JSON', raciocinio: 'Raciocínio', rapido: 'Rápido e leve', visao: 'Imagens e documentos', contexto: 'Documentos longos' };
const SELO_RADAR = { parrudo: ['🏆 O mais capaz que cabe', 'O modelo mais capaz que cabe com folga para esse uso'], equilibrado: ['⚖ Melhor equilíbrio', 'Bom porte sem ocupar toda a memória: sobra espaço para contexto'], leve: ['⚡ Leve e rápido', 'Pequeno e veloz: bom para tarefas simples e máquinas modestas'] };
const POR_LOTE = 20;
const FAIXA_TOP = ['★ Melhor aposta', '2º lugar', '3º lugar', 'Top 4', 'Top 5'];
/* Modelos de uso específico (medicina, OCR, agente de tela, tradução…): parecem assistentes, mas não são para conversar.
   Ficam fora da lista principal, numa seção à parte, com contorno colorido e um "?" que explica o que são. */
const ESPECIAIS = [
  [/medgemma|\bmed[- ]|biomed|health|medical|clinical|protein|biolog|chemistry/, '🩺 Medicina e ciência', 'Treinado para textos de medicina ou ciência. Ele responde, mas foi ajustado para esse assunto: para conversar sobre qualquer coisa, um modelo comum vai melhor. Não substitui um profissional de saúde.'],
  [/agent[- ]?world|world[- ]model|computer[- ]use|gui|desktop|web[- ]agent|browser|ui-mate|embodied|robot|fara|driving/, '🤖 Agente de tela ou de simulação', 'Feito para controlar programas, sites ou robôs, ou para simular ambientes de treino de agentes. Não é um assistente de conversa: no Ollama ele costuma responder de um jeito estranho ou fora do esperado.'],
  [/ocr|visual-text|lensvlm/, '📄 Ler documentos (OCR)', 'Transforma fotos e PDFs escaneados em texto. Ótimo para isso, fraco para conversar. Aparece na lista principal só em “Imagens e documentos”.'],
  [/translat/, '🌐 Tradutor', 'Feito para traduzir. Numa conversa comum ele tende a só traduzir o que você escreve, em vez de responder.'],
  [/guard|reward|judge|decision/, '🛡 Filtro ou avaliador', 'Classifica textos (seguro ou não, nota, sim ou não). Não conversa: serve para outros programas.'],
  [/embed|retriev|rerank/, '🔎 Busca (embeddings)', 'Transforma textos em números para sistemas de busca. Não escreve respostas.'],
  [/sql/, '🗄 Consultas SQL', 'Escreve consultas de banco de dados a partir de uma pergunta. Para programar em geral ou conversar, prefira os da lista principal.'],
  [/speech|tts|asr/, '🔊 Voz e áudio', 'Feito para fala ou áudio, não para conversa por texto.']
];
function infoEspecial(c) {
  const k = typeof Calc !== 'undefined' && Calc.especialidade ? Calc.especialidade(c) : (c && c.especializado);
  if (!k) return null;
  const achado = ESPECIAIS.find(([re]) => re.test(k));
  return achado ? { rotulo: achado[1], texto: achado[2] } : { rotulo: '🎯 Uso específico', texto: `Treinado para uma tarefa estreita (${k}). Para conversar ou para uso geral, prefira os modelos da lista principal.` };
}
function seloEspecial(c) {
  const inf = infoEspecial(c);
  if (!inf) return null;
  return h('details', { class: 'esp-info' },
    h('summary', { title: 'O que isso quer dizer?' }, h('span', {}, inf.rotulo), h('span', { class: 'esp-q', 'aria-label': 'Explicar' }, '?')),
    h('p', {}, inf.texto, ' ', h('b', {}, 'Só baixe se é exatamente isso que você procura.')));
}
/* Na lista "Tudo" entram modelos de programação e de imagens: avisa antes que alguém baixe um deles achando que é de conversa. */
function chipNaoConversa(c) {
  const p = c.papeis || [];
  if (!p.length || p.includes('chat_pt')) return null;
  const [t, d] = p.includes('codigo') ? ['⌨ Só para programar', 'Feito para escrever código. Para conversar, escolha um com “Conversa” nos usos.']
    : p.includes('visao') ? ['👁 Foco em imagens', 'Feito para descrever imagens e documentos; em conversa só de texto costuma ser fraco.']
    : ['Não é para conversa', 'Feito para outro tipo de tarefa. Para conversar, escolha um com “Conversa” nos usos.'];
  return chip(t, 'warn', d);
}
function lembrarUso() { try { return localStorage.getItem('li-radar-uso') || ''; } catch (e) { return ''; } }
function guardarUso(u) { try { localStorage.setItem('li-radar-uso', u); } catch (e) { /* navegação privada */ } }

/* "Novo": lançado há até NOVO_DIAS dias. Conta a partir da data de lançamento (o catálogo do site pode ter alguns dias). */
const NOVO_DIAS = 30;
function diasDeLancado(c, dados) {
  const t = c.lancamento ? Date.parse(c.lancamento) : NaN;
  if (!isNaN(t)) return Math.max(0, Math.floor((Date.now() - t) / 864e5));
  if (c.dias == null) return null;
  const idade = dados && dados.radar ? Math.max(0, (Date.now() - Date.parse(dados.radar)) / 864e5) || 0 : 0;
  return Math.floor(c.dias + idade);
}
function ehNovo(c, dados) { const d = diasDeLancado(c, dados); return d != null && d <= NOVO_DIAS; }
function textoLancado(d) { return d === 0 ? 'Lançado hoje' : d === 1 ? 'Lançado ontem' : `Lançado há ${d} dias`; }
function chipNovo(c, dados) {
  const d = diasDeLancado(c, dados);
  if (d == null || d > NOVO_DIAS) return null;
  return chip('🆕 Novo', 'novo', textoLancado(d) + (c.data_aproximada ? ' (data aproximada)' : ''));
}

/* "O que mudou para o seu computador": guardamos o 1º lugar de cada computador+uso. Se o catálogo foi atualizado desde a
   última visita e o 1º lugar mudou, avisamos uma vez por sessão (mudar de placa ou de uso não conta como novidade). */
function lerUltimos() { try { return JSON.parse(localStorage.getItem('li-radar-ultimos') || '{}') || {}; } catch (e) { return {}; } }
function gravarUltimos(m) {
  try {
    const ks = Object.keys(m).sort((a, b) => (m[b].quando || 0) - (m[a].quando || 0)).slice(0, 30);
    localStorage.setItem('li-radar-ultimos', JSON.stringify(Object.fromEntries(ks.map(k => [k, m[k]]))));
  } catch (e) { /* navegação privada */ }
}
function mudancaDoTopo(chave, topo, dados) {
  S.radarMudou = S.radarMudou || {};
  if (chave in S.radarMudou) return S.radarMudou[chave];
  const m = lerUltimos(), antes = m[chave];
  let mudou = null;
  if (antes && antes.id !== topo.c.id && antes.nome !== nomeAmigavelModelo(topo.c.nome) && antes.radar && dados.radar && antes.radar !== dados.radar)
    mudou = { antes: antes.nome, depois: nomeAmigavelModelo(topo.c.nome), novo: ehNovo(topo.c, dados), dias: Math.max(0, Math.round((Date.now() - (antes.quando || Date.now())) / 864e5)) };
  m[chave] = { id: topo.c.id, nome: nomeAmigavelModelo(topo.c.nome), radar: dados.radar || null, quando: Date.now() };
  gravarUltimos(m);
  S.radarMudou[chave] = mudou;
  return mudou;
}
function avisoMudanca(mudou, aoFechar) {
  if (!mudou) return null;
  const quando = mudou.dias === 0 ? 'Desde sua última visita' : mudou.dias === 1 ? 'Desde ontem' : `Desde sua última visita, há ${mudou.dias} dias`;
  return h('div', { class: 'radar-mudou', role: 'status' },
    h('span', { class: 'radar-mudou-ic', 'aria-hidden': 'true' }, '🆕'),
    h('div', { class: 'grow' },
      h('b', {}, 'Novidade para o seu computador'),
      h('p', {}, h('span', {}, quando + ', a melhor opção mudou:'), ' ', h('s', {}, mudou.antes), ' → ', h('b', {}, mudou.depois), '. ',
        h('span', {}, mudou.novo ? 'É um modelo lançado há pouco que roda melhor aqui.' : 'O catálogo foi atualizado com versões e lançamentos novos.'))),
    h('button', { type: 'button', class: 'btn mini', 'aria-label': 'Fechar aviso', onclick: aoFechar }, 'Entendi'));
}

/* Uma frase do porquê: encaixe, velocidade e para que serve. Tudo ESTIMADO a partir do tamanho do arquivo e do hardware. */
function porqueDoModelo(x, perfil) {
  const enc = x.enc, nivel = enc.encaixe?.nivel;
  const partes = [x.offload ? `Só roda usando a RAM do PC (${enc.pct_gpu}% na placa): funciona, mas bem mais devagar`
    : nivel === 'confortavel' ? `Cabe com folga (${fmtGB(enc.variante.bytes)} de ${fmtN(enc.encaixe.orcamento_gb, 1)} GB)`
    : `Cabe no limite (${fmtGB(enc.variante.bytes)} de ${fmtN(enc.encaixe.orcamento_gb, 1)} GB): use contexto menor`];
  partes.push('bom para ' + x.papeis.map(p => USO_CURTO[p] || p).join(', ').toLowerCase());
  return partes.join(' · ') + '.';
}
/* Dois medidores que explicam a posição sem texto: inteligência estimada (relativa ao mais capaz que cabe) e velocidade
   (cheia quando já é confortável de ler; passar disso não vale ponto). */
function medidoresRadar(x) {
  const t = x.enc.tps_est ? (x.enc.tps_est[0] + x.enc.tps_est[1]) / 2 : 0, alvo = x.papel === 'rapido' ? 30 : 10;
  const cl = x.enc.tps_est ? Calc.classeTps(x.enc.tps_est)[0] : '?';
  const intel = Math.max(0.04, Math.min(1, x.intel || 0)), vel = Math.max(0.04, Math.min(1, t / alvo));
  const nivelIntel = intel >= 0.85 ? 'alta' : intel >= 0.6 ? 'boa' : intel >= 0.4 ? 'média' : 'básica';
  const barra = (rot, frac, txt, cls, dica) => h('div', { class: 'medidor ' + cls, title: dica },
    h('span', { class: 'medidor-rot' }, rot), h('span', { class: 'medidor-trilho' }, h('i', { style: `width:${Math.round(frac * 100)}%` })), h('span', { class: 'medidor-val' }, txt));
  return h('div', { class: 'medidores' },
    barra('Inteligência', intel, nivelIntel + ` · ~${fmtN(x.cap.efetivo_b, x.cap.efetivo_b < 10 ? 1 : 0)}B`, 'm-intel', 'Estimada pelo porte efetivo, pela qualidade da compressão e pela geração do modelo, comparada ao mais capaz que cabe no seu computador.'),
    barra('Velocidade', vel, `~${fmtTps(x.enc.tps_est)} tok/s · ${cl}`, 'm-vel' + (vel >= 1 ? ' cheio' : ''), `Cheia a partir de ~${alvo} tokens/s: mais rápido que isso não muda a posição.`));
}

function cartaoRadarPublico(x, pos, perfil, dados, especial = false) {
  const { c, enc } = x, v = enc.variante, top = !especial && pos < 5;
  const selo = !especial && x.selo && SELO_RADAR[x.selo];
  const abrirTudo = () => LI_CALC_UI.dialogoModelo({ c, maq: perfil, op: { kv: 'q8_0', ctx: null }, papelId: x.papel, instalados: [], rotuloMaquina: perfil.nome });
  return h('article', { class: 'radar-item' + (top ? ' radar-top radar-top-' + (pos + 1) : '') + (especial ? ' radar-especial' : ''), 'data-pos': pos + 1 },
    top ? h('span', { class: 'radar-faixa' }, FAIXA_TOP[pos]) : null,
    h('div', { class: 'radar-item-topo' },
      especial ? null : h('span', { class: 'radar-pos', title: top ? 'Entre as 5 melhores apostas para o seu computador' : 'Posição na lista' }, top ? String(pos + 1) : '#' + (pos + 1)),
      h('div', { class: 'grow quebra' },
        h('h2', {}, nomeAmigavelModelo(c.nome)),
        h('div', { class: 'chips' }, chipNovo(c, dados), selo ? chip(selo[0], 'ok', selo[1]) : null, x.lento ? chip('⚠ lento demais aqui', 'warn', 'Deve gerar menos de 2 palavras por segundo neste hardware') : x.devagar ? chip('🐢 devagar', 'neutro', 'Funciona, mas a resposta sai devagar neste hardware') : null,
          especial ? null : chipNaoConversa(c),
          ...LI_CALC_UI.chipsCaps(c), c.confianca === 'comunidade' ? chip('comunidade', 'neutro', 'Ajuste de terceiros') : null)),
      h('div', { class: 'radar-fit' }, h('b', {}, v.quant), h('span', {}, fmtGB(v.bytes)))),
    especial ? seloEspecial(c) : null,
    medidoresRadar(x),
    h('p', { class: 'radar-porque' }, especial ? porqueDoModelo(x, perfil).split(' · ')[0] + '.' : porqueDoModelo(x, perfil)),
    !window.LI_PUBLIC_MODE && dados._aoInstalar ? h('div', { class: 'linha', style: 'justify-content:flex-start;gap:8px;flex-wrap:wrap' }, h('button', { class: 'btn mini primario', onclick: () => dados._aoInstalar(c, x.papel, v.pull) }, '⬇ Instalar')) : null,
    h('details', { class: 'radar-mais' }, h('summary', {}, 'Mais sobre este modelo'),
      cmd('ollama run ' + v.pull),
      LI_CALC_UI.blocoDescricao(c),
      h('div', { class: 'linha', style: 'justify-content:flex-start;gap:8px;flex-wrap:wrap;margin-top:8px' },
        h('button', { class: 'btn mini', onclick: abrirTudo }, `Todas as ${(c.variantes || []).length} versões e quanto contexto cabe`),
        ...LI_CALC_UI.linksDoModelo(c).slice(0, 3).map(([t, u]) => linkExterno(u, t)).filter(Boolean))));
}

/* "Seu modelo de IA": a resposta para quem está começando, antes de qualquer lista. O mais indicado que cabe, dito em
   palavras simples (velocidade em palavras por segundo, memória que ocupa, para que serve) e o passo a passo para usar. */
const USO_VERBO = { chat_pt: 'conversar e escrever', codigo: 'programar', agente: 'automatizar tarefas', regras: 'organizar e extrair dados', raciocinio: 'matemática e raciocínio', rapido: 'tarefas rápidas', visao: 'ler imagens e documentos', contexto: 'textos longos' };
function ritmoLeitura(tps) {
  const p = Math.max(1, Math.round(tps * 0.7));      // ~0,7 palavra por token em português e inglês
  const como = p >= 8 ? 'mais rápido do que você lê' : p >= 4 ? 'no ritmo da sua leitura' : p >= 2 ? 'um pouco mais devagar que a leitura' : 'devagar: bom para tarefas sem pressa';
  return [p, como];
}
function cartaoSeuModelo(x, perfil, dados, nomeUso) {
  const { c, enc } = x, v = enc.variante;
  const tps = enc.tps_est ? (enc.tps_est[0] + enc.tps_est[1]) / 2 : 0;
  const [palavras, como] = ritmoLeitura(tps);
  const usos = (x.papeis || []).map(p => USO_VERBO[p]).filter(Boolean);
  const onde = perfil.gpu && !perfil.unificada ? 'da sua placa de vídeo' : 'da memória do seu computador';
  const local = !window.LI_PUBLIC_MODE && typeof dados._aoInstalar === 'function';
  const instalado = local && dados._instalados && dados._instalados().some(id => id === v.pull || id === v.pull + ':latest');
  const comando = 'ollama run ' + v.pull;
  const passos = local
    ? [h('li', {}, instalado ? h('span', {}, h('b', {}, 'Já está instalado. '), 'Abra o aplicativo do Ollama (ou Open WebUI) e escolha este modelo para conversar.')
        : h('span', {}, h('b', {}, 'Clique em “Instalar este modelo”. '), `O download tem ${fmtGB(v.bytes)} (versão compactada ${v.quant}) e roda em segundo plano.`)),
       h('li', {}, h('b', {}, 'Para conversar sem terminal: '), 'abra o aplicativo do Ollama no seu computador e escolha este modelo. Se preferir o Terminal, cole o comando acima.'),
       h('li', {}, h('b', {}, 'Quer conferir se é o melhor para você? '), 'Instale um segundo modelo da lista e faça um duelo na aba Medir.')]
    : [h('li', {}, h('b', {}, 'Instale o Ollama '), '(grátis): é o programa que roda o modelo. ', h('a', { href: 'https://ollama.com/download', target: '_blank', rel: 'noopener' }, 'ollama.com/download ↗')),
       h('li', {}, h('b', {}, 'Abra o aplicativo do Ollama '), 'ou cole o comando acima no Terminal. Na primeira vez ele baixa o modelo automaticamente.'),
       h('li', {}, h('b', {}, 'Comece a conversar. '), 'Depois do download, funciona 100% offline no seu computador.')];
  return h('section', { class: 'seu-modelo' },
    h('div', { class: 'seu-modelo-topo' },
      h('div', { class: 'linha', style: 'justify-content:flex-start;gap:8px' },
        h('span', { class: 'medalha m1', title: '1º lugar — melhor opção para o seu computador' }, '1'),
        nomeUso ? h('span', { class: 'seu-modelo-kicker' }, h('span', {}, '1º lugar · Seu modelo para'), ' ', h('span', {}, nomeUso)) : h('span', { class: 'seu-modelo-kicker' }, '1º lugar · Seu modelo de IA')),
      h('h2', {}, nomeAmigavelModelo(c.nome), ehNovo(c, dados) ? [' ', chipNovo(c, dados)] : null),
      h('p', { class: 'seu-modelo-porque' }, x.lento ? 'É o que melhor roda no seu computador, mas vai responder devagar.' : 'O mais inteligente que roda bem no seu computador.')),
    h('ul', { class: 'seu-modelo-fatos' },
      h('li', {}, h('b', {}, `~${palavras} palavras por segundo`), h('span', {}, como)),
      h('li', {}, h('b', {}, `${fmtGB(v.bytes)}`), h('span', {}, `ocupa isso ${onde}`)),
      usos.length ? h('li', {}, h('b', {}, 'Bom para'), h('span', {}, usos.slice(0, 4).join(', '))) : null),
    h('div', { class: 'seu-modelo-acao' },
      local && !instalado ? h('button', { class: 'btn primario', onclick: () => dados._aoInstalar(c, x.papel, v.pull) }, '⬇ Instalar este modelo') : null,
      cmd(comando),
      typeof irPara === 'function' ? h('button', { type: 'button', class: 'btn mini', onclick: () => { S.guiasSub = 'usar'; irPara('guias'); } }, '💬 Como conversar (sem terminal)') : null),
    h('ol', { class: 'seu-modelo-passos' }, passos),
    h('details', { class: 'seu-modelo-glossario' }, h('summary', {}, 'O que esses termos querem dizer?'),
      h('dl', {},
        h('dt', {}, 'Modelo de IA'), h('dd', {}, 'O “cérebro” que responde. Roda no seu computador, sem enviar nada para a internet.'),
        h('dt', {}, 'Ollama'), h('dd', {}, 'O programa gratuito que baixa e roda os modelos. O comando “ollama run” baixa e já abre a conversa.'),
        h('dt', {}, `${v.quant} (versão compactada)`), h('dd', {}, 'Os modelos vêm compactados em versões de tamanhos diferentes. Escolhemos a que cabe na sua memória sem perder muita qualidade.'),
        h('dt', {}, 'Palavras por segundo'), h('dd', {}, 'A velocidade da resposta. Acima de 4 dá para acompanhar lendo; abaixo de 2 fica cansativo.'),
        h('dt', {}, 'Estimado'), h('dd', {}, 'Calculado pelo tamanho do modelo e pelo seu hardware. O app baixado mede de verdade, no seu computador.'))));
}

/* Manda o resultado para alguém: o link reabre o Radar já com este computador. No celular usa o compartilhar do sistema. */
async function compartilharRadar(link, perfil) {
  if (typeof registrarEvento === 'function') registrarEvento('uso', { acao: 'compartilhar', perfil: perfil.nome });
  const T = window.LI_T || (x => x);
  if (navigator.share && window.matchMedia('(max-width: 880px)').matches) {
    try { await navigator.share({ title: 'Local AI 4 You', text: T('Veja quais IAs rodam bem neste computador:'), url: link }); return; }
    catch (e) { if (e && e.name === 'AbortError') return; }   // sem permissão ou sem suporte: cai para a cópia
  }
  try { await navigator.clipboard.writeText(link); toast('Link copiado. Quem abrir vê esta mesma lista, para este mesmo computador.'); }
  catch (e) { toast(link, 12000); }
}

function resumoMaquina(perfil) {
  return perfil.gpu ? (perfil.unificada ? `${perfil.gpu.nome}, ${fmtN(perfil.ram_gb, 0)} GB de memória` : `${perfil.gpu.nome} com ${fmtN(perfil.gpu.vram_gb, 0)} GB, ${fmtN(perfil.ram_gb, 0)} GB de RAM`)
    : `sem placa de vídeo, ${fmtN(perfil.ram_gb, 0)} GB de RAM`;
}
async function pRadarPublico(raiz) {
  const f = S.filtroRadar;
  let dados;
  try { dados = await garantirCalc(); } catch (e) { raiz.replaceChildren(h('div', { class: 'aviso-caixa' }, e.message)); return; }
  Calc.configurar(dados.constantes);
  window.LI_DADOS_PAPEIS = dados.papeis || [];
  const E = LI_CALC_UI.estadoInicial(dados);
  const perfil = { ...LI_CALC_UI.perfilDe(E, dados), reserva_vram_gb: LI_CALC_UI.perfilDe(E, dados).reserva_vram_gb ?? dados.reserva_vram_gb ?? 1.3 };
  const op = { kv: E.kv || 'q8_0', ctx: E.ctx || null, comunidade: !!E.comunidade, antigos: !!E.antigos, offload: !!E.offload };
  const papeis = (dados.papeis || []).filter(p => !p.sem_nota);
  if (f.uso === undefined) f.uso = lembrarUso();
  if (f.uso && !papeis.some(p => p.id === f.uso)) f.uso = '';
  const ids = f.uso ? [f.uso] : papeis.map(p => p.id);
  const rk = Calc.ranking(dados, perfil, ids, op);
  // em "Tudo", o 1º lugar é sempre um modelo de conversa: quem está começando baixa o primeiro e espera poder conversar
  if (!f.uso) { const i = rk.findIndex(x => (x.c.papeis || []).includes('chat_pt')); if (i > 0) rk.unshift(rk.splice(i, 1)[0]); }
  const rkEsp = Calc.ranking(dados, perfil, ids, { ...op, so_especiais: true });
  const fora = Calc.naoCabem(dados, perfil, ids, op);
  f.mostrar = Math.max(POR_LOTE, f.mostrar || POR_LOTE);
  const redesenhar = () => pRadarPublico(raiz);
  const usos = h('div', { class: 'usos', role: 'group', 'aria-label': 'Para que você vai usar' },
    [['', '✨', 'Tudo'], ...papeis.map(p => [p.id, p.icone, USO_CURTO[p.id] || p.rotulo])].map(([id, ic, t]) =>
      h('button', { type: 'button', 'aria-pressed': String(f.uso === id), title: id ? (papeis.find(p => p.id === id)?.descricao || '') : 'Os melhores para qualquer uso', onclick: () => { f.uso = id; f.mostrar = POR_LOTE; guardarUso(id); redesenhar(); } }, ic + ' ' + t)));
  const nomeUso = f.uso ? (USO_CURTO[f.uso] || f.uso).toLowerCase() : null;
  const visiveis = rk.slice(0, f.mostrar);
  const link = LI_CALC_UI.linkDoHardware(E);
  const chaveTopo = perfil.nome + '|' + (perfil.gpu ? perfil.gpu.vram_gb : '') + '|' + perfil.ram_gb + '|' + (f.uso || '');
  const mudou = rk[0] && !f.mudouFechado ? mudancaDoTopo(chaveTopo, rk[0], dados) : null;
  const nNovos = rk.filter(x => ehNovo(x.c, dados)).length;
  if (typeof registrarUmaVez === 'function') registrarUmaVez('radar|' + perfil.nome + '|' + (f.uso || ''), 'radar', { perfil: perfil.nome, uso: f.uso || 'tudo', palpite: E.palpite || null, cabem: rk.length, top: rk[0] ? rk[0].c.id : null });
  const ehLocal = !window.LI_PUBLIC_MODE && E.preset && !f.outroHw;
  const tituloRadar = ehLocal
    ? 'O que rodar no seu computador'
    : (perfil.gpu ? 'O que rodar com ' + (perfil.gpu.nome || perfil.nome) : `O que rodar sem placa de vídeo (${fmtN(perfil.ram_gb, 0)} GB de RAM)`);
  raiz.replaceChildren(
    h('div', { class: 'pagina-topo radar-topo' },
      h('span', { class: 'guia-kicker' }, 'RADAR · RECOMENDAÇÕES PARA O SEU HARDWARE'),
      h('h1', {}, tituloRadar),
      // a escolha do computador vem antes de qualquer explicação: no celular, o primeiro resultado tem de aparecer sem rolar
      // no app baixado o computador já é conhecido: em vez de botões de placa, uma linha; outro computador é opcional
      ehLocal
        ? h('div', { class: 'hw-este' }, h('span', {}, '💻 ', h('b', {}, 'Este computador: '), resumoMaquina(perfil)),
            h('button', { type: 'button', class: 'hw-compartilhar', onclick: () => { f.outroHw = true; redesenhar(); } }, 'Ver para outro computador'))
        : LI_CALC_UI.seletorRapido(E, dados, () => { f.mostrar = POR_LOTE; redesenhar(); }, () => irPara('calculadora'),
            link ? h('button', { type: 'button', class: 'hw-compartilhar', title: 'Quem abrir o link vê esta mesma lista, para este mesmo computador', onclick: () => compartilharRadar(link, perfil) }, '🔗 Compartilhar') : null),
      h('p', { class: 'sub radar-resumo' }, rk.length
        ? `${rk.length} modelos rodam bem aqui${nomeUso ? ' para ' + nomeUso : ''}. Abaixo, a melhor escolha para começar.`
        : 'Nenhum modelo do catálogo cabe com esses critérios.', nNovos ? [' ', h('span', { class: 'radar-novos' }, `· ${nNovos} novo(s) este mês`)] : null),
      h('div', { class: 'linha radar-acoes', style: 'justify-content:flex-start;gap:10px;flex-wrap:wrap' },
        h('button', { class: 'btn mini', onclick: () => irPara('calculadora') }, 'Ajustar hardware'),
        h('span', { class: 'sub' }, `Catálogo de ${fmtData(dados.radar)}`))),
    avisoMudanca(mudou, () => { f.mudouFechado = true; redesenhar(); }),
    rk[0] ? cartaoSeuModelo(rk[0], perfil, dados, f.uso ? (USO_CURTO[f.uso] || f.uso) : null) : null,
    (!perfil.gpu || rk[0]?.lento) && typeof LI_CALC_UI.blocoUpgradeRadar === 'function'
      ? LI_CALC_UI.blocoUpgradeRadar(perfil, op, dados, E, {
          limite: 3,
          origem: 'radar-lento',
          titulo: !perfil.gpu ? 'Quer respostas 5× a 10× mais rápidas?' : 'Quer rodar modelos maiores com folga?',
          sub: !perfil.gpu ? 'Sem placa de vídeo dedicada a IA roda na CPU. Veja o salto direto com uma placa dedicada:' : 'Veja o que muda trocando para uma placa com mais memória (VRAM):',
          aoVerMais: () => { irPara('calculadora'); setTimeout(() => document.querySelector('#p-calculadora .calc-btn-calcular')?.click(), 250); }
        })
      : null,
    h('div', { class: 'usos-titulo' }, h('b', {}, 'Vai usar para algo específico?'), h('span', { class: 'sub' }, ' Escolha um uso e o modelo acima muda para o melhor nele.')),
    usos,
    rk.length > 1 ? h('h2', { class: 'radar-outras' }, `Outras opções que rodam no seu computador (${rk.length - 1})`) : null,
    h('details', { class: 'dica-clean radar-regra' }, h('summary', {}, 'Como esta ordem é feita?'),
      h('ol', { class: 'regra-passos' },
        h('li', {}, h('b', {}, 'Só entra o que cabe'), ' na memória, com compressão de boa qualidade (a partir de ~3 bits por peso).'),
        h('li', {}, h('b', {}, 'A inteligência estimada vem primeiro: '), 'tamanho efetivo (num MoE, conta algo entre o total e os parâmetros ativos), qualidade da compressão e geração do modelo.'),
        h('li', {}, h('b', {}, 'A velocidade só conta até ficar confortável de ler'), ' (~10 tokens/s). Acima disso não ganha ponto, então um modelo 10× mais rápido e menos capaz não passa na frente. Abaixo disso, desconta.'),
        h('li', {}, 'Cabe no limite, precisa da RAM do PC ou é pouco adotado: desce um pouco.')),
      h('p', { class: 'sub' }, 'Tudo aqui é ', h('b', {}, 'estimado'), '. Se ficar em dúvida entre dois, o duelo do app local roda os dois nas mesmas perguntas no seu PC e mostra qual se sai melhor.')),
    rk.length > 1 ? h('div', { class: 'radar-lista' }, visiveis.slice(1).map((x, i) => cartaoRadarPublico(x, i + 1, perfil, dados))) : rk.length ? null : h('div', { class: 'public-empty' }, h('h2', {}, 'Nada coube'), h('p', {}, 'Tente outro uso, menos contexto ou ligue "usar a RAM do PC" nos ajustes avançados da Calculadora.')),
    rk.length > f.mostrar ? h('div', { class: 'linha', style: 'justify-content:center;margin:18px 0' },
      h('button', { class: 'btn', onclick: () => { f.mostrar += POR_LOTE; redesenhar(); } }, `Mostrar mais ${Math.min(POR_LOTE, rk.length - f.mostrar)} (de ${rk.length - f.mostrar} restantes)`)) : null,
    rkEsp.length ? h('details', { class: 'cartao radar-especiais' },
      h('summary', {}, `🎯 Modelos de uso específico que cabem (${rkEsp.length}) — não são para conversar`),
      h('p', { class: 'sub' }, 'Medicina, leitura de documentos, agentes que controlam a tela, tradução, filtros… Eles cabem no seu computador, mas foram treinados para uma tarefa só. Por isso ficam fora da lista principal. Toque no “?” de cada um para saber para que serve.'),
      h('div', { class: 'radar-lista' }, rkEsp.slice(0, 30).map((x, i) => cartaoRadarPublico(x, i, perfil, dados, true)))) : null,
    fora.length ? h('details', { class: 'cartao radar-fora' }, h('summary', {}, `Não cabem no seu computador (${fora.length}) — e por quê`),
      h('p', { class: 'sub' }, `Mesmo na menor versão com boa qualidade, estes precisam de mais memória que os ${fmtN(fora[0].orcamento_gb, 1)} GB disponíveis para o modelo. Os primeiros são os que estão mais perto de caber.`),
      h('ul', { class: 'radar-fora-lista' }, fora.slice(0, 40).map(y => h('li', {}, h('b', {}, nomeAmigavelModelo(y.c.nome)), ` — precisa de ~${fmtN(y.precisa_gb, 1)} GB (${y.variante.quant})`))),
      typeof LI_CALC_UI.blocoUpgradeRadar === 'function'
        ? LI_CALC_UI.blocoUpgradeRadar(perfil, op, dados, E, {
            limite: 2,
            origem: 'radar-nao-cabe',
            titulo: 'Para rodar modelos como estes com folga',
            sub: 'Placas com mais memória (VRAM) que destravam modelos maiores no seu PC:'
          })
        : null,
      perfil.gpu && !perfil.unificada && !op.offload ? h('p', { class: 'sub', style: 'margin-top:10px' }, 'Dica: na Calculadora, em ajustes técnicos, “usar a RAM do PC” faz alguns caberem — rodando bem mais devagar.') : null) : null,
    window.LI_PUBLIC_MODE ? h('div', { class: 'guia-callout radar-cta' }, h('b', {}, 'Quer saber qual é melhor de verdade no SEU computador?'),
      h('p', {}, 'O app local mede os modelos instalados com benchmarks públicos, faz duelos entre dois modelos e diz qual manter. Roda tudo no seu PC; nada é enviado.'),
      h('a', { class: 'btn primario', href: LINK_DOWNLOAD, onclick: () => { if (typeof registrarEvento === 'function') registrarEvento('download', { origem: 'radar' }); } }, 'Baixar o app local')) : null);
}

function classeCorPrio(pr) {
  if (pr >= 75) return 'prio-alta';
  if (pr >= 45) return 'prio-media';
  return 'prio-baixa';
}

function obterModelosDispensados() {
  try { return new Set(JSON.parse(localStorage.getItem('li-modelos-dispensados') || '[]')); } catch (e) { return new Set(); }
}

function alternarDispensarModelo(id) {
  const s = obterModelosDispensados();
  if (s.has(id)) s.delete(id); else s.add(id);
  try { localStorage.setItem('li-modelos-dispensados', JSON.stringify([...s])); } catch (e) {}
}

function diagnosticoValeTestar(c) {
  const m = S.mesa;
  const pr = c.prioridade?.pontos || 0;
  const v = c.encaixe?.variante || {};
  const tpsCand = c.encaixe?.tps_est ? (c.encaixe.tps_est[0] + c.encaixe.tps_est[1]) / 2 : null;
  const bytesCand = v.bytes || 0;
  const pap = papelPorId(c.papel);
  const titId = m?.titulares?.[c.papel];
  const tit = titId ? (m?.instalados || []).find(x => x.id === titId) : null;
  const notaTit = tit?.medido?.papeis?.[c.papel]?.nota;
  const tpsTit = tit?.medido?.tps_mediana;
  const bytesTit = tit?.bytes || 0;
  const nomeTit = tit ? nomeAmigavelModelo(tit.id) : null;

  if (c.instalado_como) {
    return {
      selo: '✔ Já instalado',
      cor: 'ok',
      resumo: `Instalado como ${nomeAmigavelModelo(c.instalado_como)}. Veja outras quantizações se quiser mais velocidade ou menos VRAM.`,
      titularTxt: nomeTit ? `Atual em ${pap?.rotulo || c.papel}: ${nomeTit}${notaTit != null ? ' (nota ' + fmtN(notaTit, 0) + ')' : ''}` : null
    };
  }

  let selo = '⚖ Opcional';
  let cor = 'neutro';
  let resumo = '';

  const maisRapido = tpsCand && tpsTit && tpsCand >= tpsTit * 1.25;
  const maisLeve = bytesCand && bytesTit && bytesCand <= bytesTit * 0.72;
  const porteSimilarOuMaior = (c.params_b || 0) >= 12 || (bytesCand && bytesTit && bytesCand >= bytesTit * 0.78);

  if (pr >= 75 || (pr >= 62 && (maisRapido || porteSimilarOuMaior))) {
    selo = '🔥 Vale a pena testar';
    cor = 'ok';
    if (maisRapido && tpsTit) {
      resumo = `Promete ~${fmtN(tpsCand / tpsTit, 1)}× mais velocidade que o modelo atual com porte competitivo (${c.params_b}B).`;
    } else if (maisLeve) {
      resumo = `Mais enxuto (${fmtGB(bytesCand)} vs ${fmtGB(bytesTit)}) e alta prioridade técnica para desafiar ${nomeTit || 'o modelo atual'}.`;
    } else {
      resumo = `Forte candidato recente (${c.params_b}B) com potencial real de disputar liderança em ${pap?.rotulo || c.papel}.`;
    }
  } else if (maisRapido || maisLeve) {
    selo = '⚡ Alternativa mais leve/rápida';
    cor = 'estimado';
    resumo = `Menor porte que ${nomeTit || 'o modelo atual'}, mas útil se quiser economizar VRAM (${fmtGB(bytesCand)}) ou ganhar velocidade (~${fmtTps(c.encaixe.tps_est)} tok/s).`;
  } else if (pr < 48) {
    selo = '💤 Provavelmente não compensa';
    cor = 'neutro';
    resumo = nomeTit
      ? `Porte/velocidade abaixo do seu modelo atual (${nomeTit}${tpsTit ? ', ' + fmtN(tpsTit, 0) + ' tok/s' : ''}).`
      : `Prioridade baixa (${pr}/100) frente às melhores opções da fila.`;
  } else {
    selo = '🔎 Teste secundário';
    cor = 'neutro';
    resumo = nomeTit
      ? `Competitivo no papel, mas ${nomeTit} já entrega barra alta (${notaTit != null ? 'nota ' + fmtN(notaTit, 0) : 'o modelo atual'}).`
      : `Candidato intermediário para ${pap?.rotulo || c.papel}.`;
  }

  const titularTxt = nomeTit
    ? `Modelo atual (${pap?.rotulo || c.papel}): ${nomeTit} · ${notaTit != null ? 'nota ' + fmtN(notaTit, 0) + ' · ' : ''}${tpsTit ? fmtN(tpsTit, 0) + ' tok/s · ' : ''}${fmtGB(bytesTit)}`
    : null;

  return { selo, cor, resumo, titularTxt };
}

/* Instalar / Testar em todo cartão. O destino é a máquina CONTROLADA; se o cartão é de outra máquina do parque,
   o botão leva o controle para ela primeiro (só vale para máquina registrada: aba Parque → como registrar). */
function maquinaDoCartao() { return S.filtroRadar.maquina; }
function idDoAlvo() { return LI.alvo || S.mesa?.boss?.id || 'local'; }
async function irParaMaquina(id) {
  if (id === idDoAlvo()) return true;
  const remota = (S.maquinas?.remotas || []).find(m => m.id === id);
  if (id === (S.mesa?.boss?.id || 'local') && !LI.alvo) return true;
  if (!remota) { toast(`A máquina “${id}” ainda não está registrada para controle remoto (aba Sistema → Parque).`, 9000); return false; }
  if (!remota.online) { toast(`A máquina “${id}” está desligada ou sem painel: ligue-a e tente de novo.`, 9000); return false; }
  await escolherAlvo(id); return true;
}
function botoesDeAcao(c) {
  const maq = maquinaDoCartao(), fora = maq !== idDoAlvo();
  const rot = fora ? ` em ${maq}` : '';
  if (c.instalado_como) return [h('span', { class: 'chip ok', title: c.instalado_como }, '✔ instalado')];
  return [
    h('button', { class: 'btn mini primario', title: 'Baixa o modelo e roda o benchmark contra o modelo atual', onclick: async () => { if (await irParaMaquina(maq)) abrirTeste(c.id, c.papel); } }, 'Testar' + rot),
    h('button', { class: 'btn mini', title: 'Só baixa o modelo (sem medir)', onclick: async () => { if (await irParaMaquina(maq)) abrirInstalar(c.id, c.papel); } }, 'Instalar' + rot)];
}

const CAP_ROTULO = { vision: ['👁 imagens', 'declara aceitar imagens'], tools: ['🛠 ferramentas', 'declara chamada de ferramentas'], thinking: ['🧠 raciocínio', 'declara modo de raciocínio'], audio: ['🔊 áudio', 'declara aceitar áudio'], decision: ['⚖ decisão, não conversa', 'Modelo de decisão/classificação: responde perguntas tipadas (sim/não, escolha, nota) numa passada, sem gerar texto. Não roda no Ollama e não entra nas notas de conversa; precisa do llama-server do llama.cpp (/v1/systemone).'] };
const capsDeclaradas = c => (c.caps || []).filter(k => CAP_ROTULO[k]).map(k => chip(CAP_ROTULO[k][0], 'estimado', CAP_ROTULO[k][1]));

/* Todos os tamanhos da mesma família (catálogo completo, sem o corte de 9 meses), já calculados para a máquina escolhida. */
async function abrirFamilia(c) {
  let dados;
  try { dados = await garantirCalc(); } catch (e) { toast(e.message, 8000); return; }
  const m = (dados.maquinas || []).find(x => x.id === S.filtroRadar.maquina) || dados.maquinas[0];
  const maq = { ...m, reserva_vram_gb: dados.reserva_vram_gb ?? 1.3 };
  Calc.configurar(dados.constantes);
  const cfg = { reserva_vram_gb: maq.reserva_vram_gb, kv_cache: dados.kv_cache_ollama || 'q8_0' };
  const papelId = c.papel || (c.papeis && c.papeis[0]) || 'chat_pt';
  const papel = (dados.papeis || []).find(p => p.id === papelId) || (dados.papeis || [])[0];
  const familia = c.familia || c.nome.split(' ')[0];
  const irmaos = dados.candidatos.filter(x => x.origem === c.origem && (x.familia || x.nome.split(' ')[0]) === familia).sort((a, b) => a.params_b - b.params_b);
  const instalados = new Set(dados._instalados ? dados._instalados() : []);
  const linhas = irmaos.map(x => {
    const enc = Calc.encaixeCandidato(x, maq, papel, cfg);
    const v = enc?.variante;
    const tps = enc?.tps_est;
    const ja = (x.variantes || []).some(vv => instalados.has(vv.pull));
    return h('tr', { class: x.id === c.id ? 'destaque' : '' },
      h('td', {}, h('b', {}, x.tamanho ? x.tamanho.toUpperCase() : `${x.params_b}B`), x.id === c.id ? h('div', { class: 'sub' }, 'o que você abriu') : null),
      h('td', {}, h('div', { class: 'chips' }, ...capsDeclaradas(x), (x.caps || []).length ? null : h('span', { class: 'sub' }, 'só texto'))),
      h('td', { class: 'sub' }, `${fmtIdade(x.dias)}`, x.dias > 270 ? ' ' : '', x.dias > 270 ? chip('antigo', 'neutro') : null),
      h('td', { class: 'num' }, v ? `${fmtGB(v.bytes)} (${v.quant})` : '—'),
      h('td', {}, enc?.cabe ? chip('cabe · ctx ' + fmtCtx(enc.encaixe.ctx_max), 'ok') : chip('não cabe', 'bad', enc?.motivo || '')),
      h('td', { class: 'num' }, tps ? `~${fmtTps(tps)} tok/s` : '—'),
      h('td', {}, h('div', { class: 'linha', style: 'gap:4px;flex-wrap:nowrap;justify-content:flex-end' },
        ja ? chip('✔ instalado', 'ok') : [
          h('button', { class: 'btn mini primario', onclick: () => dados._aoTestar(x, papelId) }, 'Testar'),
          h('button', { class: 'btn mini', onclick: () => dados._aoInstalar(x, papelId) }, 'Instalar')],
        h('button', { class: 'btn mini', onclick: () => { fecharDialogo(); abrirQuants(x.id, papelId); } }, 'Quants'))));
  });
  abrirDialogo(h('div', { class: 'dlg-in', style: 'max-width:980px' },
    h('h2', {}, 'Família ' + familia), h('p', { class: 'sub' }, `Todos os tamanhos que o radar conhece, calculados para ${m.nome || m.id} (o corte de 9 meses não vale aqui).`),
    irmaos.length > 1 ? h('div', { class: 'tabela-wrap' }, h('table', { class: 'tabela-compacta' },
      h('thead', {}, h('tr', {}, ['Tamanho', 'Declara', 'Lançado', 'Menor que cabe', 'Cabe?', 'Velocidade', ''].map(t => h('th', {}, t)))), h('tbody', {}, linhas)))
      : h('div', { class: 'vazio' }, 'O radar só conhece este tamanho dessa família.'),
    h('div', { class: 'dlg-acoes' }, h('button', { class: 'btn', onclick: fecharDialogo }, 'Fechar'))));
}

function cartaoCandidato(c, pos = null) {
  const v = c.encaixe.variante, e = c.encaixe.encaixe, pr = c.prioridade.pontos;
  const pap = papelPorId(c.papel);
  const tagInstalada = c.instalado_como ? c.instalado_como.split(':').pop() : null;
  const nomeL = nomeAmigavelModelo(c.nome);
  const dispensados = obterModelosDispensados();
  const ehDispensado = dispensados.has(c.id) || dispensados.has(c.nome);
  const diag = diagnosticoValeTestar(c);

  const top = pos != null && pos < 5 && !ehDispensado;
  const esp = infoEspecial(c) && !(c.papel === 'visao' && /ocr/.test(typeof Calc !== 'undefined' && Calc.especialidade ? Calc.especialidade(c) || '' : '')) ? seloEspecial(c) : null;
  return h('div', { class: 'cartao empilha radar-card' + (esp ? ' radar-especial' : '') + (c.novo ? ' radar-card-novo' : '') + (ehDispensado ? ' dispensado' : '') + (top ? ' radar-top radar-top-' + (pos + 1) : ''), style: 'gap:10px' },
    top ? h('span', { class: 'radar-pos radar-pos-local', title: 'Entre as 5 primeiras da fila de testes' }, String(pos + 1)) : null,
    h('div', { class: 'linha topo' },
      h('div', { class: 'quebra grow' },
        h('h3', { style: 'font-size:1.05rem;margin:0;display:flex;align-items:center;gap:6px;flex-wrap:wrap' },
          h('a', { href: '#', class: 'nome-familia', title: 'Ver este modelo em outros tamanhos (inclusive os mais antigos)', style: 'color:inherit;text-decoration:underline dotted', onclick: ev => { ev.preventDefault(); abrirFamilia(c); } }, nomeL),
          c.novo ? chip('★ NOVO NA VARREDURA', 'novo-destaque') : null,
          ehDispensado ? chip('dispensado', 'neutro') : null,
          c.instalado_como ? chip('instalado: ' + tagInstalada, 'neutro', c.instalado_como) : null),
        h('div', { class: 'sub', style: 'font-size:.78rem;margin-top:3px' }, `${c.origem === 'ollama' ? 'Ollama' : 'Hugging Face'} · lançado ${fmtIdade(c.dias)}`)),
      h('span', { class: 'prio-badge ' + classeCorPrio(pr), title: c.prioridade.razoes.join('\n') }, `${pr}/100`)),
    h('div', { class: 'chips' },
      chip(diag.selo, diag.cor),
      chip(`${c.params_b}B${c.ativos_b ? ' (' + c.ativos_b + 'B)' : ''}`, 'neutro'),
      pap ? chip(pap.icone + ' ' + pap.rotulo, 'neutro') : null,
      ...capsDeclaradas(c),
      c.confianca === 'comunidade' ? chip('comunidade', 'neutro') : null),
    esp,
    h('div', { class: 'radar-vs-titular' },
      h('div', { class: 'radar-vs-veredito' }, diag.resumo),
      diag.titularTxt ? h('div', { class: 'radar-vs-base' }, '👑 ', diag.titularTxt) : null),
    h('div', { class: 'linha', style: 'justify-content:flex-start;gap:8px;flex-wrap:wrap;margin:2px 0' },
      h('span', { class: 'metrica-grifada' }, 'Tamanho: ', h('b', {}, fmtGB(v.bytes)), ` (${v.quant})`),
      h('span', { class: 'metrica-grifada' }, 'Contexto: ', h('b', {}, fmtCtx(e.ctx_max))),
      c.encaixe.tps_est ? h('span', { class: 'metrica-grifada' }, 'Velocidade: ', h('b', {}, `~${fmtTps(c.encaixe.tps_est)} tok/s`)) : null,
      h('span', { class: 'sub' }, 'Folga: ', h('b', {}, `${fmtN(e.folga_gb, 1)} GB`))),
    c.prioridade?.razoes?.length ? h('div', { class: 'sub', style: 'font-size:.77rem;margin:0' }, '💡 ' + c.prioridade.razoes.slice(0, 2).join(' · ')) : null,
    cmd('ollama pull ' + v.pull),
    h('div', { class: 'linha', style: 'justify-content:space-between;gap:6px;padding-top:4px' },
      h('div', { class: 'linha', style: 'gap:6px' },
        h('button', { class: 'btn mini' + (c.instalado_como ? ' primario' : ''), onclick: () => abrirQuants(c.id, c.papel) }, c.instalado_como ? 'Outras quantizações' : 'Quantizações'),
        h('button', { class: 'btn mini', title: 'O mesmo modelo em outros tamanhos (1B, 4B, 12B…), mesmo os mais antigos', onclick: () => abrirFamilia(c) }, 'Outros tamanhos'),
        ...botoesDeAcao(c),
        ...linksDoCandidato(c).slice(0, 1)),
      h('button', {
        class: 'btn mini fantasma',
        style: 'font-size:.76rem;color:var(--muted)',
        title: ehDispensado ? 'Reativar recomendação deste modelo' : 'Dispensar este modelo (deixar acinzentado)',
        onclick: () => { alternarDispensarModelo(c.id); pRadar(); }
      }, ehDispensado ? '↩ Reativar' : '✕ Dispensar')));
}
