/* Modo público × Ponte híbrida do app local.
 * - Navegador comum em localai4you.com.br/app.html: modo público (catálogo estático, chamadas locais bloqueadas).
 * - Aberto pelo app desktop com #local=<porta>&token=<TOKEN>: conecta ao servidor local em 127.0.0.1:<porta>
 *   enviando X-LI-Token (e guarda em sessionStorage para sobreviver a F5 dentro da janela do app). */
(function () {
  const CHAVE_PONTE = 'li_local_ponte';

  function lerPonte() {
    let porta = 0, token = '';
    const rawHash = (location.hash || '').replace(/^#/, '');
    if (rawHash.includes('local=') && rawHash.includes('token=')) {
      const p = new URLSearchParams(rawHash);
      const n = Number(p.get('local'));
      const t = (p.get('token') || '').trim();
      if (Number.isInteger(n) && n >= 1024 && n <= 65535 && t.length >= 16) {
        porta = n;
        token = t;
        try { sessionStorage.setItem(CHAVE_PONTE, JSON.stringify({ porta, token })); } catch (e) { /* sem sessionStorage */ }
        try { history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* ok */ }
        return { porta, token };
      }
    }
    try {
      const salvo = JSON.parse(sessionStorage.getItem(CHAVE_PONTE) || 'null');
      if (salvo && Number.isInteger(salvo.porta) && salvo.porta >= 1024 && salvo.porta <= 65535 && typeof salvo.token === 'string' && salvo.token.length >= 16) {
        return salvo;
      }
    } catch (e) { /* sem sessionStorage */ }
    return null;
  }

  const ponte = lerPonte();
  if (ponte && typeof LI === 'object') {
    window.LI_PUBLIC_MODE = false;
    window.LI_UI_REMOTA = true;
    LI.base = 'http://127.0.0.1:' + ponte.porta;
    LI.token = ponte.token;
    document.title = 'Local AI 4 You — app local';
    const marca = document.querySelector('.marca');
    if (marca) {
      marca.removeAttribute('href');
      marca.removeAttribute('title');
      const sub = marca.querySelector('small');
      if (sub) sub.textContent = 'app local · seus modelos, seu PC';
    }
    return;
  }

  window.LI_PUBLIC_MODE = true;
  if (!location.hash) location.hash = '#radar';
  window.api = async function (path) {
    if (path.startsWith('/api/calc/dados')) return window.LI_DADOS;
    if (path.startsWith('/api/maquinas')) return { remotas: [], parque: [] };
    if (path.startsWith('/api/saude')) return { protocolo: 'estimado', ollama: { no_ar: false, url: 'somente app local' }, gpu: null };
    if (path.startsWith('/api/jobs')) return { jobs: [], externa: null };
    if (path.startsWith('/api/mesa')) return null;
    throw new Error('Este recurso precisa do painel local e do Ollama. Baixe o projeto para usar benchmarks e dados do seu computador.');
  };
})();
