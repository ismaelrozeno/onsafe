// Testa a função da nuvem do robô (banco/funcoes/robo/index.ts) com um GitHub e um banco de mentira.
// Nada sai para a internet. Rodar na raiz do projeto: node testes/teste_robo_funcao.mjs   (Node 24 ou mais novo)
import { readFileSync } from "node:fs";
import { atender, permitido } from "../banco/funcoes/robo/index.ts";

let ok = 0, ruim = 0;
const confere = (n, c, extra = "") => { console.log((c ? "OK   " : "FALHOU ") + n + (c ? "" : "  -> " + JSON.stringify(extra))); c ? ok++ : ruim++; };
const b64 = (t) => Buffer.from(t).toString("base64");
const BASE = "a".repeat(40), ANTES = "b".repeat(40), ID = "11111111-2222-3333-4444-555555555555";

// o mundo de mentira: cada teste muda só o que precisa
let m;
const zerar = (x = {}) => m = { admin: true, publicada: "0.3.0", versao: "0.3.0", linha: null, chamadas: [], run: null, jobs: [], log: "", falha: null, ...x };
const resp = (corpo, status = 200) => new Response(typeof corpo === "string" ? corpo : JSON.stringify(corpo), { status });

async function buscar(url, op = {}) {
  url = String(url);
  const metodo = op.method ?? "GET", corpo = op.body ? JSON.parse(op.body) : null, cab = op.headers ?? {};
  m.chamadas.push({ url, metodo, corpo, cab });
  if (m.falha && url.includes(m.falha)) return resp({ message: "quebrou" }, 500);
  if (url.endsWith("/rpc/e_admin")) return m.admin === null ? resp({ message: "JWT expired" }, 401) : resp(m.admin);
  if (url.endsWith("/rpc/robo_abrir")) {
    if (m.ocupado) return resp({ code: "P0001", message: "Outra mudança está sendo publicada agora." }, 400);
    m.linha = { id: ID, etapa: "conferindo", texto: "", detalhe: "", ...corpo };
    return resp(JSON.stringify(ID)); // o banco devolve o texto entre aspas
  }
  if (url.includes("/mudancas?")) {
    if (metodo === "PATCH") { Object.assign(m.linha, corpo); return resp("", 200); }
    return resp(m.linha ? [m.linha] : []);
  }
  if (url.endsWith("versao.json")) return resp({ versao: m.publicada });
  if (url.endsWith("/git/ref/heads/main")) return resp({ object: { sha: BASE } });
  if (url.includes("/contents/onsafe/__init__.py")) return resp(`VERSAO = "${m.versao}"\n`);
  if (url.includes("/zipball/")) return resp("PKzip");
  if (url.endsWith("/git/blobs")) return resp({ sha: "blob" + b64(corpo.content).length }, 201);
  if (url.includes("/git/commits/")) return resp({ tree: { sha: "arvore-base" } });
  if (url.endsWith("/git/trees")) return resp({ sha: "arvore-nova" }, 201);
  if (url.endsWith("/git/commits")) return resp({ sha: "c".repeat(40) }, 201);
  if (url.endsWith("/git/refs")) return resp({}, 201);
  if (url.endsWith("/dispatches")) return resp({ workflow_run_id: 77 });
  if (url.endsWith("/actions/runs/77")) return resp(m.run);
  if (url.endsWith("/actions/runs/77/jobs")) return resp({ jobs: m.jobs });
  if (url.endsWith("/logs")) return resp(m.log);
  throw new Error("endereço não esperado: " + url);
}
const AMB = { SUPABASE_URL: "http://banco", SUPABASE_ANON_KEY: "anon", GITHUB_ROBO_TOKEN: "chave-do-github",
  SUPABASE_SECRET_KEYS: JSON.stringify({ default: "sb_secret_x" }) };
async function pedir(corpo, amb = AMB) {
  const r = await atender(new Request("http://f/robo", { method: "POST", body: JSON.stringify(corpo),
    headers: { authorization: "Bearer pessoa", apikey: "anon" } }), amb, buscar);
  return { status: r.status, cab: r.headers, j: await r.clone().json().catch(() => null), texto: await r.text() };
}
const TELA = { caminho: "onsafe/telas.py", conteudo: b64("print('oi')\n") };
const enviar = (arquivos = [TELA], base = BASE) => pedir({ acao: "enviar", base, pedido: "botão", resumo: "fiz", arquivos });
let r;

// quem pode
zerar({ admin: false }); r = await enviar();
confere("quem não é administrador é barrado antes de chegar no GitHub", r.status === 403 && !m.chamadas.some((c) => c.url.includes("github")), r);
zerar({ admin: null }); r = await enviar();
confere("login vencido", r.status === 401 && /sessão expirou/.test(r.j.erro), r);
zerar(); r = await pedir({ acao: "codigo" }, { ...AMB, GITHUB_ROBO_TOKEN: undefined });
confere("sem a chave configurada: ainda não está ligado", r.status === 503 && /não está ligado/.test(r.j.erro), r);
zerar(); r = await pedir({ acao: "apagar tudo" });
confere("pedido desconhecido", r.status === 400, r);

// baixar o código
zerar(); r = await pedir({ acao: "codigo" });
confere("entrega o código com a marca", r.texto === "PKzip" && r.cab.get("x-onsafe-commit") === BASE && r.cab.get("x-onsafe-versao") === "0.3.0", r);
confere("a resposta não leva a chave do GitHub", !JSON.stringify([r.texto, [...r.cab]]).includes("chave-do-github"));
zerar({ publicada: "0.4.0" }); r = await pedir({ acao: "codigo" });
confere("código guardado atrás da versão publicada: para", r.status === 409 && /0\.3\.0.*0\.4\.0/.test(r.j.erro), r);

// enviar
zerar(); r = await enviar([TELA, { caminho: "onsafe/velho.py", conteudo: null }, { caminho: "CHANGELOG.md", conteudo: b64("ç") }]);
confere("envio aceito", r.j?.id === ID, r);
const disparo = m.chamadas.find((c) => c.url.endsWith("/dispatches"))?.corpo;
confere("manda montar a versão seguinte", disparo?.inputs.versao === "0.3.1" && disparo.inputs.base === BASE && disparo.ref === "main", disparo);
const arvore = m.chamadas.find((c) => c.url.endsWith("/git/trees"))?.corpo;
confere("arquivo apagado vai como apagado", arvore?.tree.find((a) => a.path === "onsafe/velho.py").sha === null, arvore);
confere("a mudança fica num galho separado", m.chamadas.find((c) => c.url.endsWith("/git/refs"))?.corpo.ref === `refs/heads/robo/${ID}`);
confere("guarda o número da montagem", m.linha.execucao === 77, m.linha);
confere("a linha é aberta com o login da pessoa, não com a chave de serviço",
  m.chamadas.find((c) => c.url.endsWith("robo_abrir")).cab.Authorization === "Bearer pessoa");
zerar(); r = await enviar([TELA], ANTES);
confere("partiu de código velho: recusa", r.status === 409 && !m.linha, r);
zerar({ ocupado: true }); r = await enviar();
confere("já tem uma no meio: frase do banco", r.status === 409 && /Outra mudança/.test(r.j.erro), r);
zerar({ falha: "/git/trees" }); r = await enviar();
confere("GitHub falhou: fecha a linha para não travar a próxima", r.status === 500 && m.linha.etapa === "recusada", [r, m.linha]);

// o que não passa
for (const ruimzinho of ["onsafe/nuvem.py", "onsafe/NUVEM.py", "onsafe/robo_nuvem.py", "onsafe/__init__.py", "onsafe/../ferramentas/build.py", "onsafe/./nuvem.py",
  "onsafe//nuvem.py", "onsafe\\nuvem.py", ".github/workflows/publicar-robo.yml", "ferramentas/robo_ci.py", "testes/teste_coleta.py", "onsafe/x.exe", "onsafe/.env.py", "onsafe/recursos/robo-instrucoes.md"]) {
  zerar(); r = await enviar([{ ...TELA, caminho: ruimzinho }]);
  confere("protegido: " + ruimzinho, r.status === 400 && !m.linha, r);
}
for (const [nome, segredo] of [["GitHub", "ghp_" + "a".repeat(36)], ["OpenAI", "sk-proj-" + "a".repeat(30)], ["Supabase", "sb_secret_" + "a".repeat(20)]]) {
  zerar(); r = await enviar([{ ...TELA, conteudo: b64(`CHAVE = "${segredo}"`) }]);
  confere(`chave escrita no código (${nome}) é barrada`, /senha ou chave/.test(r.j?.erro ?? ""), r);
}
zerar(); confere("só o CHANGELOG não é mudança", (await enviar([{ caminho: "CHANGELOG.md", conteudo: b64("x") }])).status === 400);
zerar(); confere("grande demais", /grande demais/.test((await enviar([{ ...TELA, conteudo: b64("a".repeat(3_100_000)) }])).j.erro));
zerar(); confere("arquivo repetido", (await enviar([TELA, TELA])).status === 400);
zerar(); confere("vazia", (await enviar([])).status === 400);

// acompanhar
const linha = { id: ID, etapa: "conferindo", versao: "0.3.1", versao_antes: "0.3.0", base: ANTES, execucao: 77, texto: "", detalhe: "", arquivos: [] };
const passos = (nome, conclusion, status = "completed") => [{ id: 5, conclusion, steps: [{ name: nome, conclusion, status }] }];
const ver = () => pedir({ acao: "situacao", id: ID });
zerar({ linha: { ...linha }, run: { status: "in_progress" }, jobs: passos("Testes", null, "in_progress") });
confere("conferindo", (await ver()).j.etapa === "conferindo");
zerar({ linha: { ...linha }, run: { status: "in_progress" }, jobs: passos("Montar o instalador", null, "in_progress") });
confere("montando", (await ver()).j.etapa === "montando" && m.linha.etapa === "montando");
zerar({ linha: { ...linha }, run: { status: "completed", conclusion: "success" } });
r = await ver(); confere("publicada", r.j.etapa === "publicada" && r.j.versao === "0.3.1" && m.linha.etapa === "publicada", r);
m.chamadas = []; await ver();
confere("depois de pronta não pergunta mais ao GitHub", !m.chamadas.some((c) => c.url.includes("github")));
zerar({ linha: { ...linha }, run: { status: "completed", conclusion: "failure" }, jobs: passos("Testes", "failure"),
  log: "2026-12-28T12:00:00.1234567Z FALHOU nota 50%\n2026-12-28T12:00:01.1234567Z RECUSA: a mudança quebrou uma regra: \"nota\".\n2026-12-28T12:00:02.1Z ##[error]Process completed with exit code 1.\n" });
r = await ver(); confere("recusada com a frase do robo_ci", r.j.etapa === "recusada" && r.j.texto === 'a mudança quebrou uma regra: "nota".' && r.j.detalhe.includes("FALHOU nota"), r);
zerar({ linha: { ...linha }, run: { status: "completed", conclusion: "failure" }, jobs: passos("Montar o instalador", "failure"), log: "erro" });
confere("sem frase: usa a do passo", (await ver()).j.texto === "não deu para montar o instalador.");
zerar({ linha: { ...linha }, run: { status: "completed", conclusion: "cancelled" }, jobs: [] });
confere("cancelada vira recusada", (await ver()).j.etapa === "recusada");
zerar(); confere("mudança que não existe", (await ver()).status === 404);
zerar(); confere("id estranho", (await pedir({ acao: "situacao", id: "x&select=*" })).status === 404);

// desfazer
zerar({ versao: "0.3.1", publicada: "0.3.1", linha: { ...linha, etapa: "publicada" } }); r = await pedir({ acao: "desfazer", id: ID });
const volta = m.chamadas.find((c) => c.url.endsWith("/dispatches"))?.corpo.inputs;
confere("desfazer sobe um número novo e aponta o código de antes", r.j?.id === ID && volta?.versao === "0.3.2" && volta.volta === ANTES && volta.tipo === "desfazer", [r, volta]);
zerar({ versao: "0.3.2", publicada: "0.3.2", linha: { ...linha, etapa: "publicada" } });
confere("já saiu outra versão: não desfaz por cima", (await pedir({ acao: "desfazer", id: ID })).status === 409);
zerar({ linha: { ...linha, etapa: "recusada" } });
confere("não desfaz o que não foi publicado", (await pedir({ acao: "desfazer", id: ID })).status === 409);

// a mesma lista de protegidos nos três lugares
const lista = (arq, ini) => { const t = readFileSync(new URL("../" + arq, import.meta.url), "utf8"); const x = t.slice(t.indexOf(ini)); return [...x.slice(0, x.search(/[}\]]\)?\s*;?\r?\n/)).matchAll(/"([^"]+\.(?:py|md))"/g)].map((a) => a[1]); };
const py = lista("onsafe/robo.py", "PROTEGIDOS = {"), ci = lista("ferramentas/robo_ci.py", "PROTEGIDOS = {");
confere("programa e montagem protegem os mesmos arquivos", py.length > 10 && JSON.stringify(py.sort()) === JSON.stringify(ci.sort()), [py, ci]);
confere("a nuvem protege todos eles também", py.filter((n) => n !== "recursos/robo-historico.md").every((n) => !permitido("onsafe/" + n)));

console.log(`\n${ok} OK, ${ruim} falharam`);
process.exit(ruim ? 1 : 0);
