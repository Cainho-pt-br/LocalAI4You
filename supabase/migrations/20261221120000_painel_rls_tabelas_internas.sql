-- Segunda camada nas tabelas internas do painel. Os papéis públicos (anon, authenticated) já não têm permissão
-- nelas; com RLS ligado e sem política, nem uma permissão dada por engano deixa ler ou escrever.
-- As funções do painel são do dono (postgres, security definer) e o RLS não é forçado: continuam funcionando.
alter table privado.painel_acesso enable row level security;
alter table privado.painel_tentativas enable row level security;
alter table privado.maquinas_ignoradas enable row level security;
