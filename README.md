# Prumo (nome provisório)

Até a versão 0.3.4 o programa se chamava OnSafe. O nome antigo continua na pasta do código, na pasta de dados e no
banco, para ninguém perder dados nem o login ao atualizar.

Programa da Segurança do Trabalho (Regional DF) que lê a OnSafety sozinho e monta o calendário de demandas
e o ranking dos técnicos. Mesmo molde do Gestão DP: Python no Windows, sem pedir administrador.

## Estado: prova de conceito (sem tela ainda)

```
python teste_semana.py "DF - OBRA 171C" 2026-12-14
```

Entra na OnSafety, pega as visitas da obra naquela semana, baixa o Relatório de auditoria de cada uma
(Excel, sem fotos) e mostra quais demandas da rotina semanal ficaram no prazo, com atraso ou pendentes.

## Como está dividido

| Arquivo | O que faz |
|---|---|
| `onsafe/coletor.py` | Abre o navegador (Playwright + Edge), garante o login, lista obras e visitas, emite o relatório |
| `onsafe/leitor_auditoria.py` | Lê o Excel da OnSafety: técnico, horário e setores inspecionados |
| `onsafe/rotina.py` | Rotina semanal do Calendário SSMA 2027 e a ligação de cada demanda com os setores da OnSafety |
| `onsafe/banco.py` | Banco local (SQLite): visitas, catálogo de demandas, marcações à mão, resultados e ranking |
| `banco/supabase.sql` | As mesmas tabelas para o Supabase (ainda **não aplicado**; só com aprovação do Ismael) |
| `teste_semana.py` | Baixa as visitas de uma obra numa semana, imprime o resultado e grava as visitas no banco |
| `atualizar_banco.py` | Lê os relatórios já baixados, recalcula semana e mês e gera o `painel_<data>.json` das telas |

Formato do painel para as telas: `OpenBot\Shared\OnSafe\dados\formato.md`.

## Onde ficam os dados

- Login da OnSafety: no perfil do navegador do programa, `%LOCALAPPDATA%\OnSafe\navegador`.
- Relatórios baixados e resultados: `%LOCALAPPDATA%\OnSafe\coletas` (fora do projeto e do git).
- Banco: `%LOCALAPPDATA%\OnSafe\onsafe.db` e o painel `%LOCALAPPDATA%\OnSafe\painel_<data>.json`.

## Instalar em outro PC de desenvolvimento

```
pip install -r requirements.txt
```

O Playwright usa o Edge que já vem no Windows; não precisa baixar navegador.

## IA do SESMT: a parte da nuvem

O administrador pede a mudança dentro do Prumo; o ChatGPT ou o Claude altera uma cópia do código no computador dele.
Ao enviar, o caminho é este:

1. `onsafe/robo_nuvem.py` manda os arquivos com o login do Prumo. O programa não tem chave de nada.
2. A função `robo` do Supabase (`banco/funcoes/robo/index.ts`) confere se a conta é de administrador e se a mudança só
   mexe no permitido. Ela guarda o pedido em `onsafe.mudancas` (`banco/supabase_04_robo.sql`).
3. O GitHub confere, testa, abre todas as telas, monta o instalador e publica
   (`.github/workflows/publicar-robo.yml` e `ferramentas/robo_ci.py`). Se algo falhar, nada é publicado.
4. A versão nova aparece em Atualizações para todos. Desfazer publica de novo o programa de antes, com número maior.

### Ligar pela primeira vez (só com a aprovação do Ismael)

1. Criar o repositório `ismaelrozeno/prumo` e mandar este código para a `main`. Ela tem que estar na mesma
   versão que está publicada.
2. Rodar `banco/supabase_04_robo.sql` e depois `banco/supabase_05_instrucoes_robo.sql` no SQL Editor do Supabase.
3. Criar no GitHub uma chave "fine-grained" só para `prumo` e `prumo-atualizacoes`, com **Contents** e **Actions** em
   "Read and write".
4. Guardar essa chave em dois lugares: no Supabase (Edge Functions › Secrets) como `GITHUB_ROBO_TOKEN` e no GitHub
   (repositório `prumo` › Settings › Secrets and variables › Actions) como `ONSAFE_PUBLICAR`.
5. No Supabase, criar a função `robo` com o conteúdo de `banco/funcoes/robo/index.ts`.
6. Publicar uma versão do Prumo que já tenha a IA do SESMT.

### Como a IA do SESMT e o time ficam sabendo das coisas

| Caminho | Onde fica | Quando vale |
|---|---|---|
| Decisões do projeto → IA | `onsafe/recursos/robo-instrucoes.md` | Na próxima versão publicada |
| Instruções dos administradores → IA | Supabase, `onsafe.robo_instrucoes` | No pedido seguinte, em todos os computadores |
| Mudanças da IA → time | `onsafe/recursos/robo-historico.md` e `CHANGELOG.md`, na `main` | Assim que ela publica |

Quem for mexer no Prumo puxa a `main` e lê o histórico antes de começar. Nunca escrever senha, chave ou dado de pessoa
nas instruções: elas vão para a OpenAI ou a Anthropic.

### Regras depois de ligado

- A `main` é sempre o que está publicado. Trabalho no meio fica em outro galho (branch).
- Antes de publicar pelo `ferramentas/publicar.py`, puxe a `main` (a IA pode ter publicado). Depois, mande o código:
  enquanto a `main` estiver em outra versão, a nuvem não aceita mudança da IA.
- A lista de arquivos protegidos está em três lugares: `onsafe/robo.py`, `ferramentas/robo_ci.py` e
  `banco/funcoes/robo/index.ts`. O teste `testes/teste_robo_funcao.mjs` confere se combinam.

### Testes

```
python testes/teste_robo_nuvem.py
node testes/teste_robo_funcao.mjs
```
