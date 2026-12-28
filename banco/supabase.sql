-- OnSafe no Supabase: projeto PRÓPRIO do OnSafe, separado do Portal do DP.
-- Pedido do Ismael (23/12/2026): "queria que fosse separado", "são coisas distintas".
-- Nada aqui depende do portal: as contas (login) também são só do OnSafe.
--
-- As tabelas ficam no esquema "onsafe" (um "esquema" é uma pasta dentro do banco).
-- Pode rodar de novo sem estragar nada (usa "if not exists" e "create or replace").
--
-- Quem pode ler e gravar: só quem está na tabela onsafe.equipe (contas criadas pelo administrador;
-- ninguém se cadastra sozinho). Quem garante é o banco, pelo RLS (Row Level Security = o banco
-- recusa qualquer leitura ou escrita sem uma regra que libere). Sem login não se vê nada.

create schema if not exists onsafe;

-- ── equipe: quem usa o OnSafe ──
-- Cada linha liga uma conta do login (auth.users) a um nome e a um papel:
--   admin  = vê e grava tudo, e cuida da equipe;  membro = vê e grava os dados, mas não mexe na equipe.
create table if not exists onsafe.equipe (
    usuario    uuid primary key references auth.users(id) on delete cascade,
    nome       text not null,
    papel      text not null default 'membro' check (papel in ('admin', 'membro')),
    ativo      boolean not null default true,      -- desligar sem apagar a conta
    criado_em  timestamptz not null default now()
);

-- ── quem pode mexer no OnSafe ──
-- "security definer" = roda com o dono da função, para conseguir ler a tabela equipe mesmo com o RLS
-- ligado nela. Só responde sim ou não.
create or replace function onsafe.pode() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from onsafe.equipe e where e.usuario = auth.uid() and e.ativo)
$$;
create or replace function onsafe.e_admin() returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from onsafe.equipe e where e.usuario = auth.uid() and e.ativo and e.papel = 'admin')
$$;
revoke all on function onsafe.pode(), onsafe.e_admin() from public;
grant execute on function onsafe.pode(), onsafe.e_admin() to authenticated;

-- equipe: cada um vê a própria linha; o admin vê e muda todas
alter table onsafe.equipe enable row level security;
drop policy if exists "ver a equipe" on onsafe.equipe;
create policy "ver a equipe" on onsafe.equipe for select to authenticated
  using (usuario = auth.uid() or onsafe.e_admin());
drop policy if exists "admin cuida da equipe" on onsafe.equipe;
create policy "admin cuida da equipe" on onsafe.equipe for all to authenticated
  using (onsafe.e_admin()) with check (onsafe.e_admin());

-- ── tabelas (as mesmas do banco local, onsafe/banco.py) ──
create table if not exists onsafe.obras (
    id          bigint generated always as identity primary key,
    nome        text not null unique,          -- como na OnSafety: "DF - OBRA 171C"
    codigo      text,                          -- a parte da obra na OnSafety: "171C", "171CC"...
    grupo       text,                          -- a obra do protótipo (as 9 colunas): "171"
    onsafety_id text,                          -- valor interno da OnSafety (o coletor usa)
    ativa       boolean not null default true
);

create table if not exists onsafe.tecnicos (
    id    bigint generated always as identity primary key,
    nome  text not null unique,                -- "Executado por" do relatório
    email text
);

-- quem responde por cada obra (ranking); sem cadastro, o programa deduz por quem mais visitou
create table if not exists onsafe.obra_tecnico (
    obra_id    bigint not null references onsafe.obras(id),
    tecnico_id bigint not null references onsafe.tecnicos(id),
    desde      date not null,
    ate        date,
    primary key (obra_id, desde)
);

-- uma linha por visita do Histórico da OnSafety (id = código da visita lá)
create table if not exists onsafe.visitas (
    id          uuid primary key,
    obra_id     bigint not null references onsafe.obras(id),
    tecnico_id  bigint references onsafe.tecnicos(id),
    inicio      timestamp not null,            -- horário de Brasília, como vem da OnSafety
    fim         timestamp,
    arquivo     text,
    coletada_em timestamptz not null default now()
);
create index if not exists idx_visitas_obra_inicio on onsafe.visitas(obra_id, inicio);

-- listas respondidas em cada visita, com a contagem das respostas
create table if not exists onsafe.visita_setores (
    visita_id     uuid not null references onsafe.visitas(id) on delete cascade,
    setor         text not null,
    conforme      int not null default 0,
    nao_conforme  int not null default 0,
    insuficiente  int not null default 0,
    nao_aplicavel int not null default 0,
    primary key (visita_id, setor)
);

-- catálogo do Calendário SSMA 2027
create table if not exists onsafe.demandas (
    id         text primary key,               -- ex.: "sem-risco-critico-escavacao"
    nome       text not null,
    frequencia text not null check (frequencia in ('semanal', 'mensal', 'anual')),
    prazo      text,                           -- "0".."4" dia da semana; "02".."25", "F", "I", "5DU"
    origem     text not null check (origem in ('onsafety', 'manual')),
    confirmar  boolean not null default false, -- ligação com a OnSafety ainda a confirmar
    ordem      int not null default 0,
    ativa      boolean not null default true
);

create table if not exists onsafe.demanda_setores (
    demanda_id text not null references onsafe.demandas(id) on delete cascade,
    setor      text not null,
    primary key (demanda_id, setor)
);

create table if not exists onsafe.feriados (
    data        date primary key,
    nome        text not null,
    abrangencia text not null default 'nacional'
);

-- marcação feita por uma pessoa (demandas fora da OnSafety, ou "não se aplica")
create table if not exists onsafe.marcacoes_manuais (
    id            bigint generated always as identity primary key,
    obra_id       bigint not null references onsafe.obras(id),
    demanda_id    text not null references onsafe.demandas(id),
    prazo         date not null,
    feita_em      date,
    nao_se_aplica boolean not null default false,
    marcado_por   text,
    observacao    text,
    criado_em     timestamptz not null default now(),
    unique (obra_id, demanda_id, prazo)
);

create table if not exists onsafe.vencimentos (
    obra_id    bigint not null references onsafe.obras(id),
    demanda_id text not null references onsafe.demandas(id),
    vence_em   date not null,
    observacao text,
    primary key (obra_id, demanda_id)
);

-- resultado calculado pelo programa (pode ser apagado e recalculado)
create table if not exists onsafe.resultados (
    obra_id        bigint not null references onsafe.obras(id),
    demanda_id     text not null references onsafe.demandas(id),
    prazo          date not null,
    janela_inicio  date not null,
    janela_fim     date not null,
    situacao       text not null check (situacao in
                       ('no_prazo', 'atraso', 'pendente', 'a_fazer', 'sem_marcacao', 'nao_se_aplica')),
    nota           int,
    feita_em       date,
    visita_id      uuid references onsafe.visitas(id),
    executor_id    bigint references onsafe.tecnicos(id),
    responsavel_id bigint references onsafe.tecnicos(id),
    fonte          text,
    calculado_em   timestamptz not null default now(),
    primary key (obra_id, demanda_id, prazo)
);

create table if not exists onsafe.coletas (
    id            bigint generated always as identity primary key,
    inicio        timestamptz not null default now(),
    fim           timestamptz,
    visitas_novas int,
    erro          text,
    enviado_por   uuid default auth.uid()      -- a conta do OnSafe que mandou (para saber de onde veio)
);

-- ── visões para as telas (security_invoker = respeitam o RLS de quem está lendo) ──
create or replace view onsafe.v_calendario with (security_invoker = true) as
select o.codigo, o.grupo, o.nome as obra, d.frequencia, d.ordem, d.id as demanda_id, d.nome as demanda,
       r.prazo, r.situacao, r.nota, r.feita_em, r.visita_id, r.fonte,
       te.nome as executor, tr.nome as responsavel
from onsafe.resultados r
join onsafe.obras o on o.id = r.obra_id
join onsafe.demandas d on d.id = r.demanda_id
left join onsafe.tecnicos te on te.id = r.executor_id
left join onsafe.tecnicos tr on tr.id = r.responsavel_id;

create or replace view onsafe.v_ranking_mensal with (security_invoker = true) as
select to_char(r.prazo, 'YYYY-MM') as mes, t.nome as tecnico,
       count(r.nota) as demandas_avaliadas,
       round(avg(r.nota), 1) as nota,
       case when avg(r.nota) >= 85 then 'verde' when avg(r.nota) >= 70 then 'amarelo'
            when avg(r.nota) >= 50 then 'laranja' else 'vermelho' end as faixa
from onsafe.resultados r join onsafe.tecnicos t on t.id = r.responsavel_id
where r.nota is not null
group by 1, t.id, t.nome;

-- ── RLS: liga em todas as tabelas e libera só para onsafe.pode() ──
do $$
declare t text;
begin
  foreach t in array array['obras', 'tecnicos', 'obra_tecnico', 'visitas', 'visita_setores', 'demandas',
                           'demanda_setores', 'feriados', 'marcacoes_manuais', 'vencimentos', 'resultados',
                           'coletas']
  loop
    execute format('alter table onsafe.%I enable row level security', t);
    -- uma regra só por tabela: ler, gravar, mudar e apagar, tudo para a equipe do OnSafe
    execute format('drop policy if exists "equipe onsafe" on onsafe.%I', t);
    execute format('create policy "equipe onsafe" on onsafe.%I for all to authenticated '
                   'using (onsafe.pode()) with check (onsafe.pode())', t);
  end loop;
end $$;

-- ── permissões: só quem entrou com uma conta do OnSafe (authenticated); a chave pública não tem nada ──
revoke all on all tables in schema onsafe from anon, public;
grant usage on schema onsafe to authenticated, service_role;
grant select, insert, update, delete on all tables in schema onsafe to authenticated;
grant all on all tables in schema onsafe to service_role;
grant usage, select on all sequences in schema onsafe to authenticated, service_role;

-- ── envio do programa: um pacote com tudo o que mudou, gravado de uma vez ──
-- O banco do computador (SQLite) tem números próprios para obras e técnicos; aqui os números são
-- outros. Por isso o pacote fala pelos NOMES ("DF - OBRA 171C", "Samuel ...") e esta função acha
-- (ou cria) o número certo daqui. Se der erro no meio, nada fica gravado pela metade.
-- "security invoker" (o padrão) = roda como a pessoa que entrou, então o RLS acima vale aqui também.
create or replace function onsafe.enviar(pacote jsonb) returns jsonb
language plpgsql set search_path = '' as $$
declare
  item jsonb;
  s jsonb;
  n_visitas int := 0;
  n_resultados int := 0;
begin
  if not onsafe.pode() then
    raise exception 'Esta conta não está na equipe do OnSafe.'
      using errcode = '42501';
  end if;

  -- catálogo e feriados (o programa é a fonte: atualiza o que já existe)
  for item in select * from jsonb_array_elements(coalesce(pacote -> 'demandas', '[]')) loop
    insert into onsafe.demandas (id, nome, frequencia, prazo, origem, confirmar, ordem, ativa)
    values (item->>'id', item->>'nome', item->>'frequencia', item->>'prazo', item->>'origem',
            coalesce((item->>'confirmar')::boolean, false), coalesce((item->>'ordem')::int, 0),
            coalesce((item->>'ativa')::boolean, true))
    on conflict (id) do update set nome = excluded.nome, frequencia = excluded.frequencia,
      prazo = excluded.prazo, origem = excluded.origem, confirmar = excluded.confirmar,
      ordem = excluded.ordem, ativa = excluded.ativa;
    -- as listas da OnSafety ligadas à demanda: troca pela lista que veio
    if item ? 'setores' then
      delete from onsafe.demanda_setores where demanda_id = item->>'id';
      insert into onsafe.demanda_setores (demanda_id, setor)
      select item->>'id', x from jsonb_array_elements_text(item->'setores') x
      on conflict do nothing;
    end if;
  end loop;

  for item in select * from jsonb_array_elements(coalesce(pacote -> 'feriados', '[]')) loop
    insert into onsafe.feriados (data, nome, abrangencia)
    values ((item->>'data')::date, item->>'nome', coalesce(item->>'abrangencia', 'nacional'))
    on conflict (data) do update set nome = excluded.nome, abrangencia = excluded.abrangencia;
  end loop;

  -- obras e técnicos (pelo nome)
  for item in select * from jsonb_array_elements(coalesce(pacote -> 'obras', '[]')) loop
    insert into onsafe.obras (nome, codigo, grupo, onsafety_id, ativa)
    values (item->>'nome', item->>'codigo', item->>'grupo', item->>'onsafety_id',
            coalesce((item->>'ativa')::boolean, true))
    on conflict (nome) do update set codigo = excluded.codigo, grupo = excluded.grupo,
      onsafety_id = coalesce(excluded.onsafety_id, onsafe.obras.onsafety_id), ativa = excluded.ativa;
  end loop;

  for item in select * from jsonb_array_elements(coalesce(pacote -> 'tecnicos', '[]')) loop
    insert into onsafe.tecnicos (nome, email) values (item->>'nome', item->>'email')
    on conflict (nome) do update set email = coalesce(excluded.email, onsafe.tecnicos.email);
  end loop;

  -- visitas (pelo código da visita na OnSafety) e as listas de cada uma
  for item in select * from jsonb_array_elements(coalesce(pacote -> 'visitas', '[]')) loop
    insert into onsafe.visitas (id, obra_id, tecnico_id, inicio, fim, arquivo)
    values ((item->>'id')::uuid,
            (select id from onsafe.obras where nome = item->>'obra'),
            (select id from onsafe.tecnicos where nome = item->>'tecnico'),
            (item->>'inicio')::timestamp, (item->>'fim')::timestamp, item->>'arquivo')
    on conflict (id) do update set obra_id = excluded.obra_id, tecnico_id = excluded.tecnico_id,
      inicio = excluded.inicio, fim = excluded.fim, arquivo = excluded.arquivo, coletada_em = now();
    delete from onsafe.visita_setores where visita_id = (item->>'id')::uuid;
    for s in select * from jsonb_array_elements(coalesce(item -> 'setores', '[]')) loop
      insert into onsafe.visita_setores (visita_id, setor, conforme, nao_conforme, insuficiente, nao_aplicavel)
      values ((item->>'id')::uuid, s->>'setor', coalesce((s->>'conforme')::int, 0),
              coalesce((s->>'nao_conforme')::int, 0), coalesce((s->>'insuficiente')::int, 0),
              coalesce((s->>'nao_aplicavel')::int, 0));
    end loop;
    n_visitas := n_visitas + 1;
  end loop;

  -- marcações feitas à mão (5S, NetResíduos, "não se aplica"...)
  for item in select * from jsonb_array_elements(coalesce(pacote -> 'marcacoes', '[]')) loop
    insert into onsafe.marcacoes_manuais (obra_id, demanda_id, prazo, feita_em, nao_se_aplica, marcado_por, observacao)
    values ((select id from onsafe.obras where nome = item->>'obra'), item->>'demanda_id', (item->>'prazo')::date,
            (item->>'feita_em')::date, coalesce((item->>'nao_se_aplica')::boolean, false),
            item->>'marcado_por', item->>'observacao')
    on conflict (obra_id, demanda_id, prazo) do update set feita_em = excluded.feita_em,
      nao_se_aplica = excluded.nao_se_aplica, marcado_por = excluded.marcado_por, observacao = excluded.observacao;
  end loop;

  -- resultados de um período: apaga os do período e grava os novos (o programa recalcula tudo junto)
  if pacote ? 'periodo' then
    delete from onsafe.resultados
    where prazo between (pacote->'periodo'->>'inicio')::date and (pacote->'periodo'->>'fim')::date;
  end if;
  for item in select * from jsonb_array_elements(coalesce(pacote -> 'resultados', '[]')) loop
    insert into onsafe.resultados (obra_id, demanda_id, prazo, janela_inicio, janela_fim, situacao, nota, feita_em,
                                   visita_id, executor_id, responsavel_id, fonte, calculado_em)
    values ((select id from onsafe.obras where nome = item->>'obra'), item->>'demanda_id', (item->>'prazo')::date,
            (item->>'janela_inicio')::date, (item->>'janela_fim')::date, item->>'situacao',
            (item->>'nota')::int, (item->>'feita_em')::date, (item->>'visita_id')::uuid,
            (select id from onsafe.tecnicos where nome = item->>'executor'),
            (select id from onsafe.tecnicos where nome = item->>'responsavel'),
            item->>'fonte', now())
    on conflict (obra_id, demanda_id, prazo) do update set janela_inicio = excluded.janela_inicio,
      janela_fim = excluded.janela_fim, situacao = excluded.situacao, nota = excluded.nota,
      feita_em = excluded.feita_em, visita_id = excluded.visita_id, executor_id = excluded.executor_id,
      responsavel_id = excluded.responsavel_id, fonte = excluded.fonte, calculado_em = now();
    n_resultados := n_resultados + 1;
  end loop;

  -- deixa anotado que houve um envio (dá para ver quando foi a última coleta)
  insert into onsafe.coletas (inicio, fim, visitas_novas)
  values (coalesce((pacote->'coleta'->>'inicio')::timestamptz, now()), now(), n_visitas);

  return jsonb_build_object('visitas', n_visitas, 'resultados', n_resultados);
end $$;
revoke all on function onsafe.enviar(jsonb) from public, anon;
grant execute on function onsafe.enviar(jsonb) to authenticated;

-- a conta tem acesso? (o programa pergunta logo depois de entrar, para avisar com uma frase clara)
create or replace function onsafe.tenho_acesso() returns boolean
language sql stable set search_path = '' as $$ select onsafe.pode() $$;
revoke all on function onsafe.tenho_acesso() from public, anon;
grant execute on function onsafe.tenho_acesso() to authenticated;

-- quem sou eu? (nome e papel para mostrar na tela; vazio = a conta não está na equipe)
create or replace function onsafe.eu() returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object('nome', e.nome, 'papel', e.papel)
  from onsafe.equipe e where e.usuario = auth.uid() and e.ativo
$$;
revoke all on function onsafe.eu() from public, anon;
grant execute on function onsafe.eu() to authenticated;
