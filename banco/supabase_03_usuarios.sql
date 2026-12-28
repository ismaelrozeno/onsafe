-- OnSafe no Supabase, parte 3: duas travas para a página Usuários (só administradores).
-- Pedido do Ismael (28/12/2026): "preciso de uma pagina de usuarios para os admins, pra os admins
-- poder aprovar os cadastros, mudar acesso".
--
-- Roda DEPOIS de supabase.sql e supabase_02_conta.sql. Pode rodar de novo sem estragar nada.
-- Se um dia rodar o supabase.sql outra vez, rode este depois: aquele devolve a permissão tirada aqui.
-- Não mexe em nenhum dado: só troca uma função e uma permissão.
--
-- As funções que a página usa (cadastros, aprovar, desligar, redefinir_senha) já existem na parte 2.

-- ── 1. a equipe só muda pelas funções ──
-- As funções conferem se quem pede é administrador e não deixam o OnSafe ficar sem nenhum. Mas a
-- tabela também aceitava gravação direta de um administrador, por fora do programa, sem essa
-- conferência. Tirando a permissão, sobra só o caminho seguro. Ler continua igual, e as funções
-- continuam gravando, porque rodam com o dono do banco ("security definer").
revoke insert, update, delete on onsafe.equipe from authenticated;

-- ── 2. tirar o acesso: avisa quando a pessoa não existe mais ──
-- Antes, se a pessoa tivesse apagado a própria conta com a lista aberta na tela do administrador,
-- o programa dizia "ficou sem acesso" sem ter feito nada. O resto da função é igual ao da parte 2.
create or replace function onsafe.desligar(usuario uuid) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if not onsafe.e_admin() then
    raise exception 'Só o administrador do OnSafe desliga contas.' using errcode = '42501';
  end if;
  if onsafe.ultimo_admin(desligar.usuario) then
    raise exception 'Este é o único administrador: libere outro antes.' using errcode = 'P0001';
  end if;
  -- desligado = sem acesso agora (não volta para "pendente"); vale também para pedido recusado
  update onsafe.equipe e set ativo = false, aprovado_em = coalesce(e.aprovado_em, now())
  where e.usuario = desligar.usuario;
  if not found then
    raise exception 'Cadastro não encontrado.' using errcode = 'P0002';
  end if;
  -- derruba as sessões abertas da pessoa em todos os computadores
  delete from auth.sessions s where s.user_id = desligar.usuario;
end $$;
revoke all on function onsafe.desligar(uuid) from public, anon;
grant execute on function onsafe.desligar(uuid) to authenticated;
