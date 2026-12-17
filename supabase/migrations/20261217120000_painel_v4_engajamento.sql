-- Painel v4: visitas engajadas, fuso horário e máquinas do mantenedor fora da Comunidade.
--
-- • Novo tipo de evento "engajou": o site manda um por aba quando a pessoa clica, toca, rola com a roda, aperta uma tecla
--   ou fica 15 s com a página visível. Robô que só carrega a página não manda. Todo evento passa a trazer dados.fz (fuso
--   do navegador); fuso UTC/Etc costuma ser servidor.
-- • privado.maquinas_ignoradas: impressão digital (md5 do jsonb "hardware") das máquinas do mantenedor. Os envios delas
--   saem das métricas do painel (continuam no banco e na comunidade pública: são medições reais).
-- • painel_resumo_interno e painel_acao_interno ganham os campos e ações novos. As portas públicas (painel_resumo e
--   painel_acao, com o limite de tentativas) não mudam.
-- Idempotente: pode rodar mais de uma vez.

-- ---------------------------------------------------------------- coleta: aceita "engajou"
create or replace function public.registrar_evento(
  p_tipo text, p_aba text default null, p_sessao text default null, p_novo boolean default null,
  p_origem text default null, p_utm jsonb default '{}'::jsonb, p_dispositivo text default null,
  p_idioma text default null, p_host text default null, p_dados jsonb default '{}'::jsonb)
returns void language plpgsql security invoker set search_path = '' as $$
begin
  if p_tipo is null or p_tipo not in ('pagina','aba','copiar','loja','download','apoio','lead','uso','radar','calculadora','engajou') then
    raise exception 'tipo inválido';
  end if;
  if octet_length(coalesce(p_dados,'{}'::jsonb)::text) > 2000 or octet_length(coalesce(p_utm,'{}'::jsonb)::text) > 600 then
    raise exception 'dados grandes demais';
  end if;
  insert into privado.eventos (tipo, aba, sessao, novo, origem, utm_source, utm_medium, utm_campaign, dispositivo, idioma, host, dados)
  values (p_tipo, left(p_aba, 40), left(p_sessao, 40), p_novo, left(p_origem, 120),
          left(p_utm->>'source', 80), left(p_utm->>'medium', 80), left(p_utm->>'campaign', 120),
          left(p_dispositivo, 20), left(p_idioma, 20), left(p_host, 120), coalesce(p_dados, '{}'::jsonb));
end $$;
revoke all on function public.registrar_evento(text,text,text,boolean,text,jsonb,text,text,text,jsonb) from public;
grant execute on function public.registrar_evento(text,text,text,boolean,text,jsonb,text,text,text,jsonb) to anon, authenticated;

create index if not exists eventos_sessao_idx on privado.eventos (sessao);

-- ---------------------------------------------------------------- máquinas do mantenedor
create table if not exists privado.maquinas_ignoradas (
  impressao text primary key,            -- md5(hardware::text) do envio
  descricao text,
  criado timestamptz not null default now()
);
revoke all on privado.maquinas_ignoradas from public, anon, authenticated;

-- ---------------------------------------------------------------- ações do painel
create or replace function privado.painel_acao_interno(p_senha text, p_acao text, p_valor text default null)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  v_ts timestamptz;
  v_desc text;
begin
  -- a senha já foi conferida pela porta pública (privado.painel_portao); esta função não é exposta.
  if p_senha is null or not exists (select 1 from privado.painel_acesso where senha = p_senha) then raise exception 'senha incorreta'; end if;
  if p_acao = 'ignorar_sessao' then
    if p_valor is not null and length(trim(p_valor)) between 4 and 40 then
      insert into privado.sessoes_ignoradas (sessao, motivo)
      values (left(trim(p_valor), 40), 'dono')
      on conflict (sessao) do nothing;
    end if;
    return jsonb_build_object('ok', true, 'sessoes_ignoradas', (select count(*) from privado.sessoes_ignoradas));

  elsif p_acao = 'ignorar_antes' then
    if p_valor is null or trim(p_valor) = '' then v_ts := now(); else v_ts := p_valor::timestamptz; end if;
    insert into privado.painel_config (chave, valor, atualizado)
    values ('ignorar_antes', v_ts::text, now())
    on conflict (chave) do update set valor = excluded.valor, atualizado = now();
    return jsonb_build_object('ok', true, 'ignorar_antes', v_ts);

  elsif p_acao = 'limpar_corte' then
    delete from privado.painel_config where chave = 'ignorar_antes';
    return jsonb_build_object('ok', true, 'ignorar_antes', null);

  elsif p_acao in ('ignorar_maquina', 'contar_maquina') then
    if p_valor is null or p_valor !~ '^[0-9a-f]{32}$' then raise exception 'máquina inválida'; end if;
    if p_acao = 'ignorar_maquina' then
      select coalesce(hardware->>'gpu', 'Sem placa') || ' · ' || coalesce(hardware->>'ram_gb', '?') || ' GB RAM' into v_desc
      from privado.benchmarks where md5(hardware::text) = p_valor limit 1;
      if v_desc is null then raise exception 'máquina não encontrada'; end if;
      insert into privado.maquinas_ignoradas (impressao, descricao) values (p_valor, v_desc) on conflict (impressao) do nothing;
    else
      delete from privado.maquinas_ignoradas where impressao = p_valor;
    end if;
    return jsonb_build_object('ok', true, 'maquinas_ignoradas', (select count(*) from privado.maquinas_ignoradas));

  else
    raise exception 'ação inválida';
  end if;
end $$;
revoke all on function privado.painel_acao_interno(text, text, text) from public, anon, authenticated;

-- ---------------------------------------------------------------- resumo do painel (v4)
create or replace function privado.painel_resumo_interno(p_senha text, p_dias int default 30)
returns jsonb language plpgsql security definer set search_path = '' as $$
declare
  r jsonb;
  v_dias int := greatest(7, least(coalesce(p_dias, 30), 90));
  v_corte timestamptz;
  v_eng_desde timestamptz;
begin
  -- a senha já foi conferida pela porta pública (privado.painel_portao); esta função não é exposta.
  if p_senha is null or not exists (select 1 from privado.painel_acesso where senha = p_senha) then raise exception 'senha incorreta'; end if;
  select nullif(valor, '')::timestamptz into v_corte from privado.painel_config where chave = 'ignorar_antes';
  -- 1 h antes do primeiro "engajou": a sessão que o disparou começou um pouco antes dele.
  select min(criado) - interval '1 hour' into v_eng_desde from privado.eventos where tipo = 'engajou';

  with
    brutos as (
      select * from privado.eventos
      where criado > now() - make_interval(days => greatest(v_dias, 14) + 1)
    ),
    ev as (
      select * from brutos
      where host not like '%-projects.vercel.app'
        and host not like 'localhost%'
        and host not like '127.%'
        and coalesce(origem, '') not in ('vercel.com', 'localhost')
        and (sessao is null or sessao not in (select sessao from privado.sessoes_ignoradas))
        and (v_corte is null or criado >= v_corte)
    ),
    e_per as (
      select * from ev where criado > now() - make_interval(days => v_dias)
    ),
    ses as (
      select sessao,
             min(criado) inicio,
             bool_or(novo) novo,
             max(dispositivo) disp,
             max(idioma) idioma,
             max(dados->>'fz') fuso,
             bool_or(tipo = 'engajou') engajou,
             bool_or(tipo = 'radar') viu_radar,
             bool_or(tipo = 'calculadora') usou_calc,
             bool_or(tipo = 'copiar') copiou,
             bool_or(tipo = 'loja') loja,
             bool_or(tipo = 'apoio') apoio,
             bool_or(tipo = 'download') baixou,
             count(*) filter (where tipo in ('pagina', 'aba')) abas
      from e_per
      where sessao is not null
      group by 1
    ),
    -- só as sessões depois que o site passou a mandar "engajou" servem para medir engajamento
    ses_med as (select * from ses where v_eng_desde is not null and inicio >= v_eng_desde),
    sem as (
      select sum(case when criado > now() - interval '7 days' then 1 else 0 end) atual,
             sum(case when criado <= now() - interval '7 days' and criado > now() - interval '14 days' then 1 else 0 end) anterior,
             tipo
      from (select distinct on (sessao, tipo) sessao, tipo, criado from ev where sessao is not null order by sessao, tipo, criado desc) d
      group by tipo
    ),
    b_tudo as (select *, md5(hardware::text) impressao from privado.benchmarks),
    b as (select * from b_tudo where impressao not in (select impressao from privado.maquinas_ignoradas))
  select jsonb_build_object(
    'versao', 4,
    'dias', v_dias,
    'gerado', now(),
    'meta', jsonb_build_object(
      'ignorar_antes', v_corte,
      'sessoes_ignoradas', (select count(*) from privado.sessoes_ignoradas),
      'eventos_excluidos', (select count(*) from brutos) - (select count(*) from ev),
      'engajamento_desde', v_eng_desde,
      'maquinas_ignoradas', (select count(*) from privado.maquinas_ignoradas),
      'benchmarks_ignorados', (select count(*) from b_tudo) - (select count(*) from b)
    ),
    'totais', jsonb_build_object(
      'visitas_30d', (select count(*) from ses),
      'novas_pct', (select round(100.0 * count(*) filter (where novo) / nullif(count(*), 0)) from ses),
      'recorrentes_pct', (select round(100.0 * count(*) filter (where not coalesce(novo, true)) / nullif(count(*), 0)) from ses),
      'celular_pct', (select round(100.0 * count(*) filter (where disp = 'celular') / nullif(count(*), 0)) from ses),
      'abas_por_visita', (select round(avg(abas), 1) from ses),
      'visitas_medidas', (select count(*) from ses_med),
      'visitas_engajadas', (select count(*) filter (where engajou) from ses_med),
      'engajadas_pct', (select round(100.0 * count(*) filter (where engajou) / nullif(count(*), 0)) from ses_med),
      'fuso_servidor', (select count(*) filter (where fuso ~* '^(utc|etc/|gmt$|universal$)') from ses_med),
      'comandos_copiados', (select count(*) from e_per where tipo = 'copiar'),
      'cliques_loja', (select count(*) from e_per where tipo = 'loja'),
      'cliques_apoio', (select count(*) from e_per where tipo = 'apoio'),
      'downloads', (select count(*) from e_per where tipo = 'download'),
      'sessoes_radar', (select count(*) filter (where viu_radar) from ses),
      'sessoes_copiar', (select count(*) filter (where copiou) from ses),
      'sessoes_loja', (select count(*) filter (where loja) from ses),
      'sessoes_apoio', (select count(*) filter (where apoio) from ses),
      'sessoes_download', (select count(*) filter (where baixou) from ses),
      'benchmarks', (select count(*) from b),
      'maquinas', (select count(distinct impressao) from b),
      'benchmarks_7d', (select count(*) from b where criado > now() - interval '7 days')
    ),
    'semana', (select coalesce(jsonb_object_agg(tipo, jsonb_build_object('atual', atual, 'anterior', anterior)), '{}') from sem),
    'funil', (select jsonb_build_array(
      jsonb_build_object('etapa', 'Visitaram o site', 'n', count(*)),
      jsonb_build_object('etapa', 'Viram o Radar', 'n', count(*) filter (where viu_radar)),
      jsonb_build_object('etapa', 'Copiaram um comando', 'n', count(*) filter (where copiou)),
      jsonb_build_object('etapa', 'Clicaram em loja (afiliado)', 'n', count(*) filter (where loja)),
      jsonb_build_object('etapa', 'Baixaram o app', 'n', count(*) filter (where baixou))
    ) from ses),
    -- o mesmo funil só com visitas engajadas (a partir de engajamento_desde): é o que mede gente de verdade
    'funil_engajado', (select jsonb_build_array(
      jsonb_build_object('etapa', 'Interagiram com o site', 'n', count(*)),
      jsonb_build_object('etapa', 'Viram o Radar', 'n', count(*) filter (where viu_radar)),
      jsonb_build_object('etapa', 'Copiaram um comando', 'n', count(*) filter (where copiou)),
      jsonb_build_object('etapa', 'Clicaram em loja (afiliado)', 'n', count(*) filter (where loja)),
      jsonb_build_object('etapa', 'Baixaram o app', 'n', count(*) filter (where baixou))
    ) from ses_med where engajou),
    'diario', (select coalesce(jsonb_agg(x order by x.dia desc), '[]') from (
      select date_trunc('day', criado at time zone 'America/Sao_Paulo')::date dia,
             count(distinct sessao) visitas,
             count(distinct sessao) filter (where tipo = 'engajou') engajadas,
             count(distinct sessao) filter (where tipo = 'radar') radar,
             count(*) filter (where tipo = 'copiar') comandos,
             count(*) filter (where tipo = 'loja') lojas,
             count(*) filter (where tipo = 'download') downloads
      from e_per group by 1
    ) x),
    'origens', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(utm_source, origem, '(direto)') origem,
             count(distinct sessao) visitas,
             count(distinct sessao) filter (where tipo = 'engajou') engajadas,
             round(100.0 * count(distinct sessao) filter (where tipo = 'radar') / nullif(count(distinct sessao), 0)) pct_radar,
             count(distinct sessao) filter (where tipo = 'copiar') copiaram,
             count(distinct sessao) filter (where tipo = 'download') baixaram
      from e_per group by 1 order by 2 desc limit 15
    ) x),
    'fusos', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(fuso, '?') fuso, count(*) visitas, count(*) filter (where engajou) engajadas
      from ses_med group by 1 order by 2 desc limit 12
    ) x),
    'dispositivos', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(disp, '?') dispositivo,
             count(*) visitas,
             round(100.0 * count(*) filter (where viu_radar) / nullif(count(*), 0)) pct_radar,
             round(100.0 * count(*) filter (where copiou) / nullif(count(*), 0)) pct_copiar,
             round(100.0 * count(*) filter (where baixou) / nullif(count(*), 0)) pct_download
      from ses group by 1 order by 2 desc
    ) x),
    -- por página (placa + idioma da página): cópias e lojas contam só nas sessões que abriram aquela página
    'paginas_placa', (select coalesce(jsonb_agg(x), '[]') from (
      with pg as (
        select distinct sessao, dados->>'hardware' hw, coalesce(dados->>'idioma', '?') idioma
        from e_per where tipo = 'pagina' and nullif(dados->>'hardware', '') is not null and sessao is not null),
      cp as (
        select sessao, dados->>'hardware' hw, count(*) filter (where tipo = 'copiar') copias, count(*) filter (where tipo = 'loja') lojas
        from e_per where tipo in ('copiar', 'loja') group by 1, 2)
      select pg.hw hardware, pg.idioma, count(*) visitas, count(*) filter (where s.engajou) engajadas,
             coalesce(sum(cp.copias), 0) copias, coalesce(sum(cp.lojas), 0) lojas
      from pg left join ses s on s.sessao = pg.sessao left join cp on cp.sessao = pg.sessao and cp.hw = pg.hw
      group by 1, 2 order by 3 desc limit 15
    ) x),
    'lojas', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(dados->>'loja', '?') loja,
             coalesce(dados->>'busca', dados->>'hardware', '—') busca,
             coalesce(dados->>'origem', aba, '—') origem,
             count(*) cliques,
             count(distinct sessao) visitas
      from e_per where tipo = 'loja'
      group by 1, 2, 3 order by 4 desc limit 20
    ) x),
    'ctas', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(dados->>'origem', dados->>'acao', '?') origem,
             count(*) cliques,
             count(distinct sessao) visitas
      from e_per where tipo = 'uso'
      group by 1 order by 2 desc limit 15
    ) x),
    'usos', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(nullif(dados->>'uso', ''), 'geral') uso, count(distinct sessao) visitas
      from e_per where tipo = 'radar' group by 1 order by 2 desc limit 12
    ) x),
    'hardware_site', (select coalesce(jsonb_agg(x), '[]') from (
      select dados->>'perfil' hardware,
             count(distinct sessao) visitas,
             count(distinct sessao) filter (where coalesce(dados->>'palpite', 'exemplo') <> 'exemplo') detectado
      from e_per where tipo in ('radar', 'calculadora') and dados ? 'perfil'
      group by 1 order by 2 desc limit 15
    ) x),
    'modelos_copiados', (select coalesce(jsonb_agg(x), '[]') from (
      select regexp_replace(dados->>'comando', '^ollama (pull|run) ', '') modelo, count(*) copias
      from e_per where tipo = 'copiar' group by 1 order by 2 desc limit 15
    ) x),
    'abas', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(dados->>'aba', aba) aba, count(distinct sessao) visitas
      from e_per where tipo in ('pagina', 'aba') group by 1 order by 2 desc limit 10
    ) x),
    'idiomas', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(nullif(left(idioma, 2), ''), '?') idioma, count(*) visitas
      from ses group by 1 order by 2 desc limit 8
    ) x),
    'downloads_origem', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(dados->>'origem', '?') origem, count(*) n
      from e_per where tipo = 'download' group by 1 order by 2 desc
    ) x),
    'maquinas_comunidade', (select coalesce(jsonb_agg(x), '[]') from (
      select t.impressao id,
             coalesce(t.hardware->>'gpu', 'Sem placa') || ' · ' || coalesce(t.hardware->>'ram_gb', '?') || ' GB RAM' descricao,
             count(*) envios, max(t.criado) ultimo,
             exists (select 1 from privado.maquinas_ignoradas i where i.impressao = t.impressao) ignorada
      from b_tudo t group by t.impressao, 2 order by 4 desc limit 30
    ) x),
    'placas_comunidade', (select coalesce(jsonb_agg(x), '[]') from (
      select coalesce(hardware->>'gpu', 'Sem placa (' || coalesce(hardware->>'ram_gb', '?') || ' GB RAM)') placa,
             count(*) envios, count(distinct modelo) modelos
      from b group by 1 order by 2 desc limit 20
    ) x),
    'modelos_comunidade', (select coalesce(jsonb_agg(x), '[]') from (
      select modelo, coalesce(hardware->>'gpu', 'Sem placa') placa, count(*) envios,
             round(avg((resultado->>'tps')::numeric), 1) tps_medio,
             round(avg((select avg((v->>'nota')::numeric) from jsonb_each(resultado->'papeis') e(k, v))), 1) nota_media
      from b group by 1, 2 order by 3 desc, 1 limit 40
    ) x)
  ) into r;
  return r;
end $$;
revoke all on function privado.painel_resumo_interno(text, integer) from public, anon, authenticated;
