// Função da nuvem "robo" (Supabase Edge Function): a ponte entre o robô do OnSafe e o GitHub.
//
// Por que existe: o programa instalado não pode ter chave do GitHub nem de administrador do banco. A pessoa
// entra só com a conta dela do OnSafe; esta função confere se ela é administradora e usa a chave, que fica
// guardada aqui na nuvem e nunca vai para o computador de ninguém.
//
// Pedidos (sempre POST, com o login do OnSafe):
//   {acao:"codigo"}                                     -> o código que está no ar (.zip) + x-onsafe-commit
//   {acao:"enviar", base, pedido, resumo, arquivos}     -> {id}   arquivos: [{caminho, conteudo (base64) | null}]
//   {acao:"situacao", id}                               -> {etapa, versao, texto, detalhe}
//   {acao:"desfazer", id}                               -> {id}
// Erro: {erro:"frase pronta para a tela"}.
//
// Segredo que precisa existir em Edge Functions > Secrets: GITHUB_ROBO_TOKEN (chave do GitHub limitada aos
// repositórios do OnSafe). O resto o Supabase já preenche.

const API = "https://api.github.com";
const FLUXO = "publicar-robo.yml"; // .github/workflows
const MAX_ARQUIVOS = 60, MAX_BYTES = 3_000_000;

// O que o robô não muda. É a mesma lista de onsafe/robo.py e de ferramentas/robo_ci.py: o programa confere para
// avisar cedo, e a nuvem confere de novo porque um programa alterado poderia pular a conferência dele.
const PROTEGIDOS = new Set(["__init__.py", "__main__.py", "atualizador.py", "atualizacoes.py", "nuvem.py",
  "sincronia.py", "entrada.py", "coletor.py", "previa.py", "robo.py", "robo_tela.py", "robo_nuvem.py",
  "recursos/robo-instrucoes.md"]);
const HISTORICO = "onsafe/recursos/robo-historico.md"; // só pode crescer (quem confere é o robo_ci.py)

// Senha ou chave escrita no código iria para todos os computadores.
const SEGREDOS = [/gh[pousr]_[A-Za-z0-9]{30,}/, /github_pat_[A-Za-z0-9_]{30,}/, /sk-[A-Za-z0-9_-]{20,}/,
  /sb_secret_[A-Za-z0-9_-]{10,}/, /eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\./, /-----BEGIN [A-Z ]*PRIVATE KEY/];

type Ambiente = Record<string, string | undefined>;
type Buscar = typeof fetch;

/** Problema com a frase pronta para a tela. */
class Recusa extends Error {
  status: number;
  constructor(frase: string, status = 400) {
    super(frase);
    this.status = status;
  }
}

export function permitido(caminho: string): boolean {
  if (caminho === "CHANGELOG.md" || caminho === HISTORICO) return true;
  // só nomes simples dentro de onsafe/: sem "..", sem pasta escondida, sem barra invertida
  if (!/^onsafe\/([A-Za-z0-9_-]+\/)*[A-Za-z0-9_-][A-Za-z0-9_.-]*\.(py|md|png|ico)$/i.test(caminho)) return false;
  return !PROTEGIDOS.has(caminho.slice("onsafe/".length).toLowerCase());
}

const subir = (v: string) => v.replace(/\d+$/, (n) => String(Number(n) + 1)); // 0.2.0 -> 0.2.1

function responder(corpo: unknown, status = 200) {
  return new Response(JSON.stringify(corpo), { status, headers: { "content-type": "application/json" } });
}

export async function atender(req: Request, amb: Ambiente, buscar: Buscar = fetch): Promise<Response> {
  try {
    if (req.method !== "POST") throw new Recusa("Pedido inválido.", 405);
    const nuvem = new Nuvem(req, amb, buscar);
    if (!(await nuvem.administrador())) throw new Recusa("Só o administrador do OnSafe muda o programa pela IA do SESMT.", 403);
    const p = await req.json().catch(() => ({}));
    const git = new Git(amb, buscar);
    if (p.acao === "codigo") return await codigo(git);
    if (p.acao === "enviar") return responder({ id: await enviar(git, nuvem, p) });
    if (p.acao === "situacao") return responder(await situacao(git, nuvem, String(p.id)));
    if (p.acao === "desfazer") return responder({ id: await desfazer(git, nuvem, String(p.id)) });
    throw new Recusa("Pedido desconhecido. Atualize o OnSafe.");
  } catch (e) {
    if (e instanceof Recusa) return responder({ erro: e.message }, e.status);
    console.error(e); // fica só no registro da nuvem; a tela não recebe detalhe técnico
    return responder({ erro: "A nuvem da IA do SESMT falhou. Tente de novo daqui a pouco." }, 500);
  }
}

// ── o banco do OnSafe ──

class Nuvem {
  url: string; buscar: Buscar; pessoa: Record<string, string>; servico: Record<string, string>;

  constructor(req: Request, amb: Ambiente, buscar: Buscar) {
    this.buscar = buscar;
    this.url = `${amb.SUPABASE_URL}/rest/v1`;
    const publica = req.headers.get("apikey") ?? amb.SUPABASE_ANON_KEY ?? "";
    this.pessoa = { apikey: publica, Authorization: req.headers.get("authorization") ?? "" };
    // chave de serviço: o Supabase entrega no formato novo (lista em JSON) ou no antigo
    let chave = amb.SUPABASE_SERVICE_ROLE_KEY ?? "";
    try {
      chave = JSON.parse(amb.SUPABASE_SECRET_KEYS ?? "{}").default ?? chave;
    } catch { /* fica com a antiga */ }
    this.servico = { apikey: chave, ...(chave.startsWith("eyJ") ? { Authorization: `Bearer ${chave}` } : {}) };
  }

  async pedir(quem: Record<string, string>, metodo: string, caminho: string, corpo?: unknown) {
    const perfil = metodo === "GET" ? "Accept-Profile" : "Content-Profile";
    const r = await this.buscar(this.url + caminho, {
      method: metodo,
      headers: { ...quem, [perfil]: "onsafe", "content-type": "application/json" },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
    const texto = await r.text();
    const dados = texto ? JSON.parse(texto) : null;
    if (r.ok) return dados;
    if (r.status === 401) throw new Recusa("A sessão expirou: entre de novo.", 401);
    // frases que o próprio banco escreve, já em português
    if (["P0001", "P0002", "22023", "42501"].includes(dados?.code)) throw new Recusa(dados.message, 409);
    throw new Error(`banco ${r.status}: ${texto.slice(0, 300)}`);
  }

  administrador() { // quem confere o login e o papel é o banco, não esta função
    return this.pedir(this.pessoa, "POST", "/rpc/e_admin", {});
  }
  abrir(dados: Record<string, unknown>): Promise<string> {
    return this.pedir(this.pessoa, "POST", "/rpc/robo_abrir", dados);
  }
  async ler(id: string) {
    if (!/^[0-9a-f-]{36}$/.test(id)) throw new Recusa("Mudança não encontrada.", 404);
    const [linha] = await this.pedir(this.pessoa, "GET", `/mudancas?id=eq.${id}&select=*`);
    if (!linha) throw new Recusa("Mudança não encontrada.", 404);
    return linha;
  }
  gravar(id: string, campos: Record<string, unknown>) {
    return this.pedir(this.servico, "PATCH", `/mudancas?id=eq.${id}`, { ...campos, atualizada_em: new Date().toISOString() });
  }
}

// ── o GitHub ──

class Git {
  buscar: Buscar; token: string; repo: string; publico: string;

  constructor(amb: Ambiente, buscar: Buscar) {
    if (!amb.GITHUB_ROBO_TOKEN) throw new Recusa("A IA do SESMT ainda não está ligada na nuvem do OnSafe.", 503);
    this.buscar = buscar;
    this.token = amb.GITHUB_ROBO_TOKEN;
    this.repo = amb.ROBO_REPO_CODIGO ?? "ismaelrozeno/onsafe";
    this.publico = amb.ROBO_REPO_ATUALIZACOES ?? "ismaelrozeno/onsafe-atualizacoes";
  }

  cru(metodo: string, caminho: string, corpo?: unknown, aceita = "application/vnd.github+json") {
    return this.buscar(`${API}/repos/${this.repo}${caminho}`, {
      method: metodo,
      headers: {
        Authorization: `Bearer ${this.token}`, Accept: aceita, "User-Agent": "OnSafe-robo",
        "X-GitHub-Api-Version": "2026-03-10", "content-type": "application/json",
      },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    });
  }
  async pedir(metodo: string, caminho: string, corpo?: unknown) {
    const r = await this.cru(metodo, caminho, corpo);
    const texto = await r.text();
    if (!r.ok) throw new Error(`GitHub ${r.status} em ${metodo} ${caminho}: ${texto.slice(0, 300)}`);
    return texto ? JSON.parse(texto) : null;
  }

  /** O código do topo e a versão dele, conferindo se é mesmo o que está publicado. */
  async noAr() {
    const commit = (await this.pedir("GET", "/git/ref/heads/main")).object.sha as string;
    const init = await (await this.cru("GET", `/contents/onsafe/__init__.py?ref=${commit}`, undefined,
      "application/vnd.github.raw+json")).text();
    const versao = init.match(/VERSAO = "(\d+\.\d+\.\d+)"/)?.[1];
    if (!versao) throw new Error("não achei a VERSAO no código");
    // Se o time publicou pelo caminho antigo e esqueceu de mandar o código, uma mudança feita agora apagaria a
    // novidade dele em todos os computadores. Melhor parar.
    const r = await this.buscar(`https://github.com/${this.publico}/releases/latest/download/versao.json`);
    if (!r.ok) throw new Error(`versao.json ${r.status}`);
    const publicada = (await r.json()).versao;
    if (publicada !== versao) {
      throw new Recusa(`O código guardado na nuvem é da versão ${versao}, mas a publicada é a ${publicada}. ` +
        "Avise a equipe que faz o OnSafe antes de usar a IA do SESMT.", 409);
    }
    return { commit, versao };
  }

  async disparar(entradas: Record<string, string>): Promise<number> {
    return (await this.pedir("POST", `/actions/workflows/${FLUXO}/dispatches`, { ref: "main", inputs: entradas }))
      .workflow_run_id;
  }
}

// ── as quatro ações ──

async function codigo(git: Git) {
  const { commit, versao } = await git.noAr();
  const zip = await git.cru("GET", `/zipball/${commit}`);
  if (!zip.ok) throw new Error(`zipball ${zip.status}`);
  // o arquivo passa por aqui: o computador não recebe nem o endereço nem a chave do GitHub
  return new Response(zip.body, {
    headers: { "content-type": "application/zip", "x-onsafe-commit": commit, "x-onsafe-versao": versao },
  });
}

type Arquivo = { caminho: string; conteudo: string | null };

export function conferirArquivos(arquivos: unknown): Arquivo[] {
  if (!Array.isArray(arquivos) || !arquivos.length) throw new Recusa("A mudança veio vazia.");
  if (arquivos.length > MAX_ARQUIVOS) throw new Recusa("A mudança mexe em arquivos demais. Divida em pedidos menores.");
  let total = 0;
  const vistos = new Set<string>();
  for (const a of arquivos) {
    const caminho = String(a?.caminho);
    if (!permitido(caminho)) throw new Recusa(`Esta parte do programa é protegida: ${caminho.split("/").pop()}.`);
    if (vistos.has(caminho.toLowerCase())) throw new Recusa("O mesmo arquivo veio duas vezes.");
    vistos.add(caminho.toLowerCase());
    if (a.conteudo === null) {
      if (caminho === "CHANGELOG.md" || caminho === HISTORICO) throw new Recusa("O histórico não pode ser apagado.");
      continue;
    }
    if (typeof a.conteudo !== "string") throw new Recusa("A mudança veio incompleta. Envie de novo.");
    let cru: string;
    try {
      cru = atob(a.conteudo);
    } catch {
      throw new Recusa("A mudança veio estragada. Envie de novo.");
    }
    total += cru.length;
    if (total > MAX_BYTES) throw new Recusa("A mudança ficou grande demais. Divida em pedidos menores.");
    if (/\.(py|md)$/i.test(caminho) && SEGREDOS.some((s) => s.test(cru))) {
      throw new Recusa("O código tem uma senha ou chave escrita nele. Peça à IA do SESMT para tirar antes de enviar.");
    }
  }
  if ([...vistos].every((c) => c === "changelog.md" || c === HISTORICO)) {
    throw new Recusa("A mudança não altera nada no programa.");
  }
  return arquivos as Arquivo[];
}

async function enviar(git: Git, nuvem: Nuvem, p: Record<string, unknown>) {
  const arquivos = conferirArquivos(p.arquivos);
  const { commit, versao } = await git.noAr();
  if (p.base !== commit) {
    throw new Recusa("Saiu uma versão nova enquanto você fazia esta mudança. Descarte e peça de novo, para a IA do SESMT " +
      "partir do programa atual.", 409);
  }
  const id = await nuvem.abrir({
    tipo: "mudanca", base: commit, versao_antes: versao, versao: subir(versao), pedido: String(p.pedido ?? ""),
    resumo: String(p.resumo ?? ""), arquivos: arquivos.map((a) => a.caminho),
  });
  return await soltar(nuvem, id, async () => {
    // monta um "commit" (uma foto do código) num galho separado: o código principal só muda depois dos testes
    const tree = await Promise.all(arquivos.map(async (a) => ({
      path: a.caminho, mode: "100644", type: "blob",
      sha: a.conteudo === null ? null
        : (await git.pedir("POST", "/git/blobs", { content: a.conteudo, encoding: "base64" })).sha,
    })));
    const base = await git.pedir("GET", `/git/commits/${commit}`);
    const arvore = await git.pedir("POST", "/git/trees", { base_tree: base.tree.sha, tree });
    const foto = await git.pedir("POST", "/git/commits",
      { message: `Mudança pedida à IA do SESMT (${id})`, tree: arvore.sha, parents: [commit] });
    await git.pedir("POST", "/git/refs", { ref: `refs/heads/robo/${id}`, sha: foto.sha });
    return await git.disparar({ id, tipo: "mudanca", base: commit, versao: subir(versao), volta: "" });
  });
}

async function desfazer(git: Git, nuvem: Nuvem, id: string) {
  const alvo = await nuvem.ler(id);
  if (alvo.etapa !== "publicada") throw new Recusa("Esta mudança não chegou a ser publicada.", 409);
  const { commit, versao } = await git.noAr();
  if (versao !== alvo.versao) {
    throw new Recusa(`Já saiu a versão ${versao} depois desta mudança. Para desfazer só ela, peça à IA do SESMT.`, 409);
  }
  const novo = await nuvem.abrir({
    tipo: "desfazer", base: commit, versao_antes: versao, versao: subir(versao), arquivos: alvo.arquivos,
    pedido: `Desfazer a versão ${versao}`, resumo: `O programa voltou a ser como na versão ${alvo.versao_antes}.`,
    desfaz: id,
  });
  return await soltar(nuvem, novo, () =>
    git.disparar({ id: novo, tipo: "desfazer", base: commit, versao: subir(versao), volta: alvo.base }));
}

/** Põe a montagem para rodar. Se algo falhar no caminho, fecha a linha para não travar a próxima mudança. */
async function soltar(nuvem: Nuvem, id: string, fazer: () => Promise<number>) {
  try {
    await nuvem.gravar(id, { execucao: await fazer() });
  } catch (e) {
    await nuvem.gravar(id, { etapa: "recusada", texto: "Não consegui começar a publicação." }).catch(console.error);
    throw e;
  }
  return id;
}

const FRASES: Record<string, string> = { // nome do passo no publicar-robo.yml -> frase da tela
  "Conferir o pedido": "a mudança não passou na conferência.",
  "Testes": "a mudança quebrou uma regra do programa (os testes não passaram).",
  "Abrir todas as telas": "uma tela deu erro ao abrir.",
  "Montar o instalador": "não deu para montar o instalador.",
  "Abrir o programa montado": "o programa montado não abriu.",
  "Publicar": "a versão foi montada, mas não consegui publicar.",
};

async function situacao(git: Git, nuvem: Nuvem, id: string) {
  const m = await nuvem.ler(id);
  const mostrar = (x: Record<string, unknown>) =>
    ({ etapa: x.etapa, versao: x.versao, texto: x.texto ?? "", detalhe: x.detalhe ?? "" });
  if (["publicada", "recusada"].includes(m.etapa) || !m.execucao) return mostrar(m);

  const run = await git.pedir("GET", `/actions/runs/${m.execucao}`);
  const { jobs } = await git.pedir("GET", `/actions/runs/${m.execucao}/jobs`);
  const novo: Record<string, unknown> = {};
  if (run.status !== "completed") {
    const passos = jobs.flatMap((j: any) => j.steps ?? []);
    const montar = passos.find((s: any) => s.name === "Montar o instalador");
    novo.etapa = montar && montar.status !== "queued" && montar.status !== "pending" ? "montando" : "conferindo";
  } else if (run.conclusion === "success") {
    novo.etapa = "publicada";
  } else {
    const job = jobs.find((j: any) => !["success", "skipped", null].includes(j.conclusion));
    const passo = job?.steps?.find((s: any) => s.conclusion === "failure")?.name;
    const registro = job ? await (await git.cru("GET", `/actions/jobs/${job.id}/logs`)).text().catch(() => "") : "";
    const linhas = registro.split("\n").map((l) => l.replace(/^\uFEFF?\d{4}-\S+Z /, "").trimEnd());
    // robo_ci.py escreve "RECUSA: frase" quando sabe explicar; é a melhor frase para a pessoa
    const motivo = linhas.filter((l) => l.startsWith("RECUSA: ")).pop()?.slice(8);
    const fim = linhas.findIndex((l) => l.startsWith("##[error]"));
    novo.etapa = "recusada";
    novo.texto = motivo ?? FRASES[passo] ?? "a conferência parou no meio. Tente enviar de novo.";
    novo.detalhe = linhas.slice(0, fim < 0 ? undefined : fim).join("\n").slice(-3000);
  }
  if (novo.etapa !== m.etapa) await nuvem.gravar(id, novo);
  return mostrar({ ...m, ...novo });
}

// No Supabase quem liga é o Deno; nos testes (node) só as funções acima são usadas.
const deno = (globalThis as any).Deno;
if (deno?.serve && !deno.env.get("ONSAFE_TESTE")) deno.serve((req: Request) => atender(req, deno.env.toObject()));
