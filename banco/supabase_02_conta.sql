-- OnSafe no Supabase, parte 2: cadastro pela tela, aceite dos termos (LGPD) e TODOS os dados na nuvem.
-- Pedido do Ismael (24/12/2026): "todo e qualquer dado, sempre salvar no banco de dados do supabase,
-- então coloca a tela de registro e login obrigatorio ... seguindo as regras lgpd".
--
-- Roda DEPOIS de banco/supabase.sql. Pode rodar de novo sem estragar nada.
-- Quem aplica: ferramentas/aplicar_nuvem.py (só com a aprovação do Ismael).
--
-- O que muda:
--   1. Qualquer pessoa pode criar a conta pela tela do programa, mas a conta nasce DESLIGADA:
--      só funciona depois que um administrador libera (função aprovar). E-mail convidado
--      (tabela convites) já nasce liberado: é assim que o primeiro administrador entra.
--   2. O aceite dos termos e da política de privacidade fica guardado (tabela aceites), com a versão
--      e a hora, como pede a LGPD (dá para provar o consentimento).
--   3. Direitos da LGPD pelo próprio programa: ver/baixar os dados (meus_dados), corrigir
--      (corrigir_dados) e apagar a conta (excluir_minha_conta).
--   4. Tabela "registros": uma cópia de TODAS as linhas do banco do computador (obras, visitas,
--      marcações, vencimentos, feriados, resultados, coletas...). O programa sincroniza sozinho
--      (onsafe/sincronia.py): manda o que mudou aqui e baixa o que mudou em outro computador.

-- ── 1. equipe: função, situação do cadastro e quem liberou ──
alter table onsafe.equipe add column if not exists funcao text;
alter table onsafe.equipe add column if not exists aprovado_em timestamptz;
alter table onsafe.equipe add column if not exists aprovado_por uuid references auth.users(id) on delete set null;
alter table onsafe.equipe add column if not exists senha_provisoria boolean not null default false;
-- quem já estava na equipe antes desta mudança conta como liberado
update onsafe.equipe set aprovado_em = criado_em where ativo and aprovado_em is null;

-- ── 2. registros: a cópia de TODOS os dados do programa ──
-- Uma linha por linha do banco do computador. "tabela" + "chave" dizem qual é (ex.: "visitas" +
-- o código da visita; "marcacoes" + "obra|demanda|prazo"). "dados" = a linha inteira em JSON, com
-- as obras e técnicos pelo NOME (os números de cada computador são diferentes).
-- dados vazio (null) = a linha foi apagada (assim os outros computadores também apagam).
-- versao: número que só cresce; cada computador baixa só o que tem versão maior do que já viu.
create sequence if not exists onsafe.registros_versao;
create table if not exists onsafe.registros (
    tabela       text not null,
    chave        text not null,
    dados        jsonb,
    versao       bigint not null default nextval('onsafe.registros_versao'),
    alterado_em  timestamptz not null default now(),
    alterado_por uuid default auth.uid() references auth.users(id) on delete set null,
    primary key (tabela, chave)
);
create index if not exists idx_registros_versao on onsafe.registros(versao);

-- toda mudança ganha uma versão nova, a hora e quem mudou (o programa não escolhe isso)
create or replace function onsafe.registros_carimbo() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.versao := nextval('onsafe.registros_versao');
  new.alterado_em := now();
  new.alterado_por := coalesce(auth.uid(), new.alterado_por);
  return new;
end $$;
drop trigger if exists registros_carimbo on onsafe.registros;
create trigger registros_carimbo before insert or update on onsafe.registros
  for each row execute function onsafe.registros_carimbo();

alter table onsafe.registros enable row level security;
drop policy if exists "equipe onsafe" on onsafe.registros;
create policy "equipe onsafe" on onsafe.registros for all to authenticated
  using (onsafe.pode()) with check (onsafe.pode());

-- ── 3. aceites dos documentos (prova do consentimento, LGPD art. 8º) ──
create table if not exists onsafe.aceites (
    usuario   uuid not null references auth.users(id) on delete cascade,
    documento text not null check (documento in ('termos', 'privacidade')),
    versao    text not null,                    -- ex.: "2026-12-24" (nuvem.VERSAO_TERMOS)
    aceito_em timestamptz not null default now(),
    primary key (usuario, documento, versao)
);
alter table onsafe.aceites enable row level security;
drop policy if exists "ver os meus aceites" on onsafe.aceites;
create policy "ver os meus aceites" on onsafe.aceites for select to authenticated
  using (usuario = auth.uid() or onsafe.e_admin());

-- ── 4. convites: e-mail que já nasce liberado (o primeiro administrador entra assim) ──
create table if not exists onsafe.convites (
    email     text primary key,                 -- sempre em minúsculas
    papel     text not null default 'membro' check (papel in ('admin', 'membro')),
    criado_em timestamptz not null default now()
);
alter table onsafe.convites enable row level security;
drop policy if exists "admin cuida dos convites" on onsafe.convites;
create policy "admin cuida dos convites" on onsafe.convites for all to authenticated
  using (onsafe.e_admin()) with check (onsafe.e_admin());

-- ── 5. conta nova pela tela: cria a linha da equipe (desligada) e guarda o aceite ──
-- Roda sozinha quando o Supabase cria uma conta (gatilho em auth.users). Só age quando a conta veio
-- da tela do programa (marca "onsafe" = "cadastro" nos dados da conta); contas criadas pela
-- ferramenta do administrador (ferramentas/contas.py) seguem como antes.
-- O papel NUNCA vem da tela (a pessoa poderia mentir): vem só do convite.
create or replace function onsafe.nova_conta() returns trigger
language plpgsql security definer set search_path = '' as $$
declare
  m jsonb := coalesce(new.raw_user_meta_data, '{}'::jsonb);
  convite record;
begin
  if coalesce(m->>'onsafe', '') <> 'cadastro' then
    return new;
  end if;
  select * into convite from onsafe.convites c where c.email = lower(new.email);
  insert into onsafe.equipe (usuario, nome, funcao, papel, ativo, aprovado_em)
  values (new.id,
          left(coalesce(nullif(btrim(m->>'nome'), ''), split_part(new.email, '@', 1)), 120),
          left(nullif(btrim(m->>'funcao'), ''), 80),
          coalesce(convite.papel, 'membro'),
          convite.email is not null,                       -- convidado: já liberado
          case when convite.email is not null then now() end)
  on conflict (usuario) do nothing;
  if coalesce(m->>'versao_termos', '') <> '' then
    insert into onsafe.aceites (usuario, documento, versao)
    values (new.id, 'termos', m->>'versao_termos'), (new.id, 'privacidade', m->>'versao_termos')
    on conflict do nothing;
  end if;
  delete from onsafe.convites c where c.email = lower(new.email);
  return new;
end $$;
drop trigger if exists onsafe_nova_conta on auth.users;
create trigger onsafe_nova_conta after insert on auth.users
  for each row execute function onsafe.nova_conta();

-- ── 6. quem sou eu? Agora responde também para conta pendente ou desligada ──
-- situacao: "ativo", "pendente" (esperando o administrador) ou "desligado".
-- versao_aceita: a última versão em que a pessoa aceitou OS DOIS documentos (vazio = nunca aceitou).
create or replace function onsafe.eu() returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'nome', e.nome, 'papel', e.papel, 'funcao', e.funcao,
    'situacao', case when e.ativo then 'ativo' when e.aprovado_em is null then 'pendente' else 'desligado' end,
    'senha_provisoria', e.senha_provisoria,
    'versao_aceita', (select max(t.versao) from onsafe.aceites t
                      where t.usuario = e.usuario and t.documento = 'termos'
                        and exists (select 1 from onsafe.aceites p where p.usuario = e.usuario
                                    and p.documento = 'privacidade' and p.versao = t.versao)))
  from onsafe.equipe e where e.usuario = auth.uid()
$$;
revoke all on function onsafe.eu() from public, anon;
grant execute on function onsafe.eu() to authenticated;

-- ── 7. LGPD pela tela ──
-- aceitar a versão nova dos dois documentos (o programa pede quando a versão muda)
create or replace function onsafe.aceitar_documentos(versao text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if auth.uid() is null or coalesce(btrim(versao), '') = '' then
    raise exception 'Entre na sua conta para aceitar os termos.' using errcode = '42501';
  end if;
  insert into onsafe.aceites (usuario, documento, versao)
  values (auth.uid(), 'termos', versao), (auth.uid(), 'privacidade', versao)
  on conflict do nothing;
end $$;

-- corrigir o próprio nome e função (direito de correção, LGPD art. 18, III)
create or replace function onsafe.corrigir_dados(nome text, funcao text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if coalesce(btrim(nome), '') = '' then
    raise exception 'Escreva o nome completo.' using errcode = '22023';
  end if;
  update onsafe.equipe e set nome = left(btrim(corrigir_dados.nome), 120),
                             funcao = left(nullif(btrim(corrigir_dados.funcao), ''), 80)
  where e.usuario = auth.uid();
end $$;

-- tudo o que o OnSafe guarda sobre a pessoa (direito de acesso e portabilidade, LGPD art. 18, II e V)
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
                           where r.tabela = 'marcacoes' and r.dados->>'marcado_por' = e.nome), '[]'::jsonb))
  from auth.users u where u.id = auth.uid()
$$;

-- é o último administrador ativo? (não deixa a equipe ficar sem ninguém para liberar contas)
create or replace function onsafe.ultimo_admin(quem uuid) returns boolean
language sql stable security definer set search_path = '' as $$
  select exists (select 1 from onsafe.equipe e where e.usuario = quem and e.ativo and e.papel = 'admin')
     and not exists (select 1 from onsafe.equipe e where e.usuario <> quem and e.ativo and e.papel = 'admin')
$$;

-- apagar a própria conta (direito de eliminação, LGPD art. 18, VI). As marcações nas obras ficam,
-- com o nome trocado por "pessoa removida", porque fazem parte do histórico de segurança da obra.
create or replace function onsafe.excluir_minha_conta() returns void
language plpgsql security definer set search_path = '' as $$
declare
  meu_nome text;
begin
  if auth.uid() is null then
    raise exception 'Entre na sua conta para apagar.' using errcode = '42501';
  end if;
  if onsafe.ultimo_admin(auth.uid()) then
    raise exception 'Você é o único administrador. Passe a administração para outra pessoa antes de apagar a conta.'
      using errcode = 'P0001';
  end if;
  select e.nome into meu_nome from onsafe.equipe e where e.usuario = auth.uid();
  if meu_nome is not null then
    update onsafe.registros r set dados = jsonb_set(r.dados, '{marcado_por}', '"pessoa removida"')
    where r.tabela = 'marcacoes' and r.dados->>'marcado_por' = meu_nome;
  end if;
  -- apagar a conta do login apaga junto a linha da equipe e os aceites (on delete cascade)
  delete from auth.users u where u.id = auth.uid();
end $$;

-- ── 8. administrador: ver os pedidos, liberar, desligar, trocar a senha de alguém ──
create or replace function onsafe.cadastros() returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe vê os cadastros.' using errcode = '42501';
  end if;
  return coalesce((
    select jsonb_agg(jsonb_build_object(
             'usuario', e.usuario, 'email', u.email, 'nome', e.nome, 'funcao', e.funcao, 'papel', e.papel,
             'situacao', case when e.ativo then 'ativo' when e.aprovado_em is null then 'pendente'
                              else 'desligado' end,
             'criado_em', e.criado_em, 'ultimo_acesso', u.last_sign_in_at)
           order by e.ativo, e.criado_em desc)
    from onsafe.equipe e join auth.users u on u.id = e.usuario), '[]'::jsonb);
end $$;

create or replace function onsafe.aprovar(usuario uuid, papel text default 'membro') returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe libera contas.' using errcode = '42501';
  end if;
  if aprovar.papel not in ('admin', 'membro') then
    raise exception 'Papel deve ser admin ou membro.' using errcode = '22023';
  end if;
  if aprovar.usuario = auth.uid() and aprovar.papel = 'membro' and onsafe.ultimo_admin(auth.uid()) then
    raise exception 'Você é o único administrador: não dá para tirar o seu próprio papel.' using errcode = 'P0001';
  end if;
  update onsafe.equipe e set ativo = true, papel = aprovar.papel,
                             aprovado_em = coalesce(e.aprovado_em, now()), aprovado_por = auth.uid()
  where e.usuario = aprovar.usuario;
  if not found then
    raise exception 'Cadastro não encontrado.' using errcode = 'P0002';
  end if;
end $$;

create or replace function onsafe.desligar(usuario uuid) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe desliga contas.' using errcode = '42501';
  end if;
  if onsafe.ultimo_admin(desligar.usuario) then
    raise exception 'Este é o único administrador: libere outro antes.' using errcode = 'P0001';
  end if;
  -- desligado = aprovado antes, mas sem acesso agora (não volta para "pendente")
  update onsafe.equipe e set ativo = false, aprovado_em = coalesce(e.aprovado_em, now())
  where e.usuario = desligar.usuario;
  -- derruba as sessões abertas da pessoa em todos os computadores
  delete from auth.sessions s where s.user_id = desligar.usuario;
end $$;

-- Sem servidor de e-mail próprio, o "esqueci a senha" é com o administrador: ele gera uma senha
-- provisória no programa (forte, aleatória), passa para a pessoa, e ela troca ao entrar.
-- A senha é guardada embaralhada (bcrypt), como o próprio Supabase faz.
create or replace function onsafe.redefinir_senha(usuario uuid, provisoria text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe troca a senha de outra pessoa.' using errcode = '42501';
  end if;
  if length(coalesce(provisoria, '')) < 12 then
    raise exception 'A senha provisória precisa de 12 caracteres ou mais.' using errcode = '22023';
  end if;
  update auth.users u set encrypted_password = extensions.crypt(provisoria, extensions.gen_salt('bf')),
                          updated_at = now()
  where u.id = redefinir_senha.usuario;
  if not found then
    raise exception 'Conta não encontrada.' using errcode = 'P0002';
  end if;
  update onsafe.equipe e set senha_provisoria = true where e.usuario = redefinir_senha.usuario;
  delete from auth.sessions s where s.user_id = redefinir_senha.usuario;
end $$;

-- a pessoa trocou a senha provisória: tira o aviso
create or replace function onsafe.senha_trocada() returns void
language sql security definer set search_path = '' as $$
  update onsafe.equipe e set senha_provisoria = false where e.usuario = auth.uid()
$$;

-- ── 9. permissões ──
revoke all on onsafe.aceites, onsafe.convites, onsafe.registros from anon, public;
grant select on onsafe.aceites to authenticated;
grant select, insert, update, delete on onsafe.convites, onsafe.registros to authenticated;
grant all on onsafe.aceites, onsafe.convites, onsafe.registros to service_role;
grant usage, select on sequence onsafe.registros_versao to authenticated, service_role;

revoke all on function onsafe.nova_conta(), onsafe.ultimo_admin(uuid) from public, anon, authenticated;
revoke all on function onsafe.aceitar_documentos(text), onsafe.corrigir_dados(text, text), onsafe.meus_dados(),
  onsafe.excluir_minha_conta(), onsafe.cadastros(), onsafe.aprovar(uuid, text), onsafe.desligar(uuid),
  onsafe.redefinir_senha(uuid, text), onsafe.senha_trocada() from public, anon;
grant execute on function onsafe.aceitar_documentos(text), onsafe.corrigir_dados(text, text), onsafe.meus_dados(),
  onsafe.excluir_minha_conta(), onsafe.cadastros(), onsafe.aprovar(uuid, text), onsafe.desligar(uuid),
  onsafe.redefinir_senha(uuid, text), onsafe.senha_trocada() to authenticated;
