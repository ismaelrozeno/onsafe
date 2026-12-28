-- OnSafe no Supabase, parte 5: as instruções do robô (IA do SESMT), iguais para todos os administradores.
-- Pedido do Ismael (28/12/2026): "esse robo tem que receber algumas instruções minha" e ficar "interligado" com o time.
--
-- Por que na nuvem: o texto que vem junto do programa só muda quando sai uma versão nova. O que está aqui vale no
-- pedido seguinte, em qualquer computador, sem publicar nada.
--
-- Roda DEPOIS da parte 4. Pode rodar de novo sem estragar nada: não mexe em nenhum dado que já existe.

-- ── 1. a tabela: cada vez que alguém salva entra uma linha nova; vale a última ──
-- Guardar as antigas mostra quem mudou o quê, e dá para voltar se alguém apagar o texto sem querer.
create table if not exists onsafe.robo_instrucoes (
  id        bigint generated always as identity primary key,
  texto     text not null default '' check (length(texto) <= 8000),
  autor     uuid references auth.users(id) on delete set null,   -- apagou a conta: fica sem nome (LGPD)
  criado_em timestamptz not null default now()
);

-- Só administrador lê. Ninguém grava direto: só pela função "robo_salvar_instrucoes".
alter table onsafe.robo_instrucoes enable row level security;
revoke all on onsafe.robo_instrucoes from public, anon, authenticated;
grant select on onsafe.robo_instrucoes to authenticated;
drop policy if exists robo_instrucoes_admin_le on onsafe.robo_instrucoes;
create policy robo_instrucoes_admin_le on onsafe.robo_instrucoes for select to authenticated using (onsafe.e_admin());

-- ── 2. ler a que vale agora (versao 0 = ninguém escreveu ainda) ──
create or replace function onsafe.robo_ler_instrucoes() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe vê as instruções da IA.' using errcode = '42501';
  end if;
  return coalesce(
    (select jsonb_build_object('versao', i.id, 'texto', i.texto, 'autor', coalesce(e.nome, ''), 'quando', i.criado_em)
     from onsafe.robo_instrucoes i left join onsafe.equipe e on e.usuario = i.autor
     order by i.id desc limit 1),
    jsonb_build_object('versao', 0, 'texto', '', 'autor', '', 'quando', null));
end $$;
revoke all on function onsafe.robo_ler_instrucoes() from public, anon;
grant execute on function onsafe.robo_ler_instrucoes() to authenticated;

-- ── 3. salvar ──
-- "versao" é a que a pessoa tinha na tela. Se outro administrador salvou nesse meio-tempo, recusa em vez de
-- apagar o texto dele sem ninguém perceber.
create or replace function onsafe.robo_salvar_instrucoes(texto text, versao bigint) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  limpo text := btrim(coalesce(robo_salvar_instrucoes.texto, ''), E' \t\r\n');
  atual bigint;
  novo  bigint;
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe muda as instruções da IA.' using errcode = '42501';
  end if;
  if length(limpo) > 8000 then
    raise exception 'As instruções passaram de 8.000 letras. Deixe só o que a IA precisa seguir sempre.'
      using errcode = '22023';
  end if;
  -- este texto vai para a OpenAI ou a Anthropic: barra os formatos de chave mais comuns, colados sem querer
  -- (\m = só no começo da palavra, para "risk-..." não parecer uma chave "sk-...")
  if limpo ~ '\m(github_pat_|gh[pousr]_|sb_secret_|sbp_|sk-)[A-Za-z0-9_-]{16}|\meyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{8}' then
    raise exception 'O texto parece ter uma chave de acesso. Tire a chave: as instruções não podem ter segredo.'
      using errcode = '22023';
  end if;
  lock table onsafe.robo_instrucoes in share row exclusive mode;   -- dois salvando juntos: um espera o outro
  select coalesce(max(i.id), 0) into atual from onsafe.robo_instrucoes i;
  if atual <> coalesce(robo_salvar_instrucoes.versao, 0) then
    raise exception 'Outro administrador mudou as instruções agora há pouco. Abra de novo para ver o texto dele.'
      using errcode = 'P0001';
  end if;
  insert into onsafe.robo_instrucoes (texto, autor) values (limpo, auth.uid()) returning id into novo;
  return novo;
end $$;
revoke all on function onsafe.robo_salvar_instrucoes(text, bigint) from public, anon;
grant execute on function onsafe.robo_salvar_instrucoes(text, bigint) to authenticated;

-- ── 4. LGPD: o "Baixar os meus dados" também mostra as instruções que a pessoa escreveu ──
-- (igual ao da parte 4, com o campo instrucoes_do_robo a mais)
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
                                 from onsafe.mudancas m where m.pedida_por = u.id), '[]'::jsonb),
    'instrucoes_do_robo', coalesce((select jsonb_agg(jsonb_build_object('texto', i.texto, 'quando', i.criado_em)
                                                     order by i.id)
                                    from onsafe.robo_instrucoes i where i.autor = u.id), '[]'::jsonb))
  from auth.users u where u.id = auth.uid()
$$;
revoke all on function onsafe.meus_dados() from public, anon;
grant execute on function onsafe.meus_dados() to authenticated;
