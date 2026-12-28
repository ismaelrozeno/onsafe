-- OnSafe no Supabase, parte 4: o diário do robô (as mudanças que os administradores pedem pelo chat).
-- Pedido do Ismael (28/12/2026): "os admins poder usar ele pra alterar as coisas dentro do proprio programa".
--
-- Roda DEPOIS das partes 1, 2 e 3. Pode rodar de novo sem estragar nada.
-- Não mexe em nenhum dado que já existe: cria uma tabela, uma função e acrescenta um campo no "meus_dados".
--
-- Quem usa:
--   a função da nuvem "robo" (banco/funcoes/robo/index.ts) abre a linha com o login do administrador
--   e depois atualiza a etapa com a chave de serviço, que só existe dentro da nuvem.

-- ── 1. a tabela: uma linha por mudança enviada ──
create table if not exists onsafe.mudancas (
  id            uuid primary key default gen_random_uuid(),
  tipo          text not null default 'mudanca' check (tipo in ('mudanca', 'desfazer')),
  desfaz        uuid references onsafe.mudancas(id) on delete set null,   -- qual mudança esta desfaz
  pedida_por    uuid references auth.users(id) on delete set null,        -- apagou a conta: fica sem nome (LGPD)
  pedido        text not null default '',    -- o que a pessoa escreveu
  resumo        text not null default '',    -- o que o robô disse que fez
  arquivos      text[] not null default '{}',
  base          text not null,               -- o código de antes (número do commit no GitHub)
  versao_antes  text not null,
  versao        text not null,               -- a versão que esta mudança vira
  etapa         text not null default 'conferindo'
                check (etapa in ('conferindo', 'montando', 'publicada', 'recusada')),
  texto         text not null default '',    -- frase simples do motivo, quando recusada
  detalhe       text not null default '',    -- o erro completo, para o robô conseguir consertar
  execucao      bigint,                      -- número da montagem no GitHub
  criada_em     timestamptz not null default now(),
  atualizada_em timestamptz not null default now()
);

-- Uma mudança por vez: duas ao mesmo tempo partiriam do mesmo código e a segunda apagaria a primeira.
create unique index if not exists mudancas_uma_por_vez on onsafe.mudancas ((true))
  where etapa in ('conferindo', 'montando');

-- Só administrador lê. Ninguém grava direto pelo programa: só a função abaixo e a nuvem.
alter table onsafe.mudancas enable row level security;
revoke all on onsafe.mudancas from public, anon, authenticated;
grant select on onsafe.mudancas to authenticated;
grant select, insert, update, delete on onsafe.mudancas to service_role;
drop policy if exists mudancas_admin_le on onsafe.mudancas;
create policy mudancas_admin_le on onsafe.mudancas for select to authenticated using (onsafe.e_admin());

-- ── 2. abrir uma mudança (confere se é administrador e se não tem outra no meio) ──
create or replace function onsafe.robo_abrir(tipo text, base text, versao_antes text, versao text,
                                             pedido text, resumo text, arquivos text[], desfaz uuid default null)
returns uuid
language plpgsql security definer set search_path = '' as $$
declare
  novo uuid;
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe muda o programa pelo robô.' using errcode = '42501';
  end if;
  -- uma montagem dura minutos: se passou de 2 horas sem resposta, ela morreu e não pode travar a fila
  update onsafe.mudancas m set etapa = 'recusada', texto = 'A publicação passou do tempo e foi cancelada.',
                               atualizada_em = now()
  where m.etapa in ('conferindo', 'montando') and m.criada_em < now() - interval '2 hours';
  insert into onsafe.mudancas (tipo, base, versao_antes, versao, pedido, resumo, arquivos, desfaz, pedida_por)
  values (robo_abrir.tipo, robo_abrir.base, robo_abrir.versao_antes, robo_abrir.versao,
          left(coalesce(robo_abrir.pedido, ''), 4000), left(coalesce(robo_abrir.resumo, ''), 4000),
          coalesce(robo_abrir.arquivos, '{}'), robo_abrir.desfaz, auth.uid())
  returning id into novo;
  return novo;
exception when unique_violation then
  raise exception 'Outra mudança está sendo publicada agora. Espere ela terminar e envie de novo.'
    using errcode = 'P0001';
end $$;
revoke all on function onsafe.robo_abrir(text, text, text, text, text, text, text[], uuid) from public, anon;
grant execute on function onsafe.robo_abrir(text, text, text, text, text, text, text[], uuid) to authenticated;

-- ── 3. LGPD: o "Baixar os meus dados" também mostra o que a pessoa pediu ao robô ──
-- (igual ao da parte 2, com o campo pedidos_ao_robo a mais)
create or replace function onsafe.meus_dados() returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'gerado_em', now(),
    'conta', jsonb_build_object('email', u.email, 'criada_em', u.created_at,
                                'ultimo_acesso', u.last_sign_in_at),
    'equipe', (select jsonb_build_object('nome', e.nome, 'funcao', e.funcao, 'papel', e.papel,
                                         'ativo', e.ativo, 'criado_em', e.criado_em,
                                         'aprovado_em', e.aprovado_em)
               from onsafe.equipe e where e.usuario = u.id),
    'aceites', coalesce((select jsonb_agg(jsonb_build_object('documento', a.documento, 'versao', a.versao,
                                                             'aceito_em', a.aceito_em) order by a.aceito_em)
                         from onsafe.aceites a where a.usuario = u.id), '[]'::jsonb),
    -- marcações feitas à mão com o nome da pessoa
    'marcacoes', coalesce((select jsonb_agg(r.dados order by r.alterado_em)
                           from onsafe.registros r
                           join onsafe.equipe e on e.usuario = u.id
                           where r.tabela = 'marcacoes' and r.dados->>'marcado_por' = e.nome), '[]'::jsonb),
    'pedidos_ao_robo', coalesce((select jsonb_agg(jsonb_build_object('pedido', m.pedido, 'versao', m.versao,
                                                                     'situacao', m.etapa, 'quando', m.criada_em)
                                                  order by m.criada_em)
                                 from onsafe.mudancas m where m.pedida_por = u.id), '[]'::jsonb))
  from auth.users u where u.id = auth.uid()
$$;
revoke all on function onsafe.meus_dados() from public, anon;
grant execute on function onsafe.meus_dados() to authenticated;
