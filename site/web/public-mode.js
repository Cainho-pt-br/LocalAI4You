/* Modo público do site (catálogo estático; recursos que precisam do PC/Ollama ficam bloqueados).
 * Se a página foi aberta pelo app 1.20 (#local=<porta>&token=...), redireciona para a interface embutida do app. */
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

  // A interface do site falando direto com o app (fetch para 127.0.0.1) foi desligada: o Chrome, o Edge e o WebView2
  // atuais exigem permissão do usuário para um site público acessar o computador local ("Local Network Access"),
  // então a ponte mostraria um pedido de permissão estranho ou seria bloqueada. Quem chega pelo app (versão 1.20,
  // que ainda abre esta página com #local=<porta>) vai direto para a interface embutida, que é a mesma e roda offline.
  // Navegação de página inteira para 127.0.0.1 não precisa dessa permissão.
  const ponte = lerPonte();
  if (ponte) {
    window.LI_PUBLIC_MODE = false;              // sem métricas de visita: é o app abrindo, não um visitante
    window.LI_PONTE_OK = true;                  // o vigia do app.html não precisa agir
    window.api = () => new Promise(() => {});   // nada chama a rede enquanto a página troca
    try { sessionStorage.removeItem(CHAVE_PONTE); } catch (e) { /* ok */ }
    location.replace('http://127.0.0.1:' + ponte.porta + '/');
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
