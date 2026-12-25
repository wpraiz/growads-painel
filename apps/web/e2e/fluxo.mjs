#!/usr/bin/env node
// Fluxo de ponta a ponta no Chrome do sistema, tudo local:
// primeiro acesso, login, conectar um WordPress simulado, rodar o diagnóstico,
// gerar um artigo com o modelo de teste, abrir no editor e publicar no simulado.
//
// Uso (na raiz do repositório, depois de `npm run build` em apps/web e com o
// ambiente Python de apps/agents em apps/agents/.venv):
//   node apps/web/e2e/fluxo.mjs        só o fluxo
//   node apps/web/e2e/fluxo.mjs --qa   fluxo e medição das telas (usa tools/qa-visual.mjs)
// Precisa do Google Chrome e do pacote playwright-core (`npm i -D playwright-core`).
//
// Sobe o painel (127.0.0.1:4631), a API (127.0.0.1:4632) e o WordPress simulado
// ([::1]:4632), com banco descartável em .run/, e encerra os três ao fim.
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import http from 'node:http';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const WEB = path.join(RAIZ, 'apps', 'web');
const API = path.join(RAIZ, 'apps', 'agents');
const PAINEL = 'http://127.0.0.1:4631';
const BACKEND = 'http://127.0.0.1:4632';
const SITE = 'http://[::1]:4632';
const QA = process.argv.includes('--qa') && fs.existsSync(path.join(RAIZ, 'tools', 'qa-visual.mjs'));

function carregarPlaywright() {
  const req = createRequire(import.meta.url);
  try { return req('playwright-core'); } catch { /* procura no cache do npx */ }
  const npx = path.join(os.homedir(), '.npm', '_npx');
  const achados = (fs.existsSync(npx) ? fs.readdirSync(npx) : [])
    .map((d) => path.join(npx, d, 'node_modules', 'playwright-core'))
    .filter((p) => fs.existsSync(path.join(p, 'package.json')));
  if (!achados.length) throw new Error('playwright-core não encontrado. Rode: npm i -D playwright-core');
  return req(achados[0]);
}

// ─── WordPress simulado ─────────────────────────────────────────
const wp = { user: 'editora', password: randomBytes(18).toString('base64url'), posts: [], media: [] };
// o estado atual de cada post: criar acrescenta em `posts`, atualizar muda o mesmo

const PAGINA_INICIAL = '<!doctype html><html lang="pt-BR"><head><meta name="viewport" content="width=device-width, initial-scale=1"></head>'
  + '<body><a href="/privacidade/">Política de Privacidade</a></body></html>';

function wordpress() {
  return http.createServer((req, res) => {
    const partes = [];
    req.on('data', (c) => partes.push(c));
    req.on('end', () => {
      const rota = new URL(req.url, SITE).pathname;
      const envia = (status, corpo) => {
        res.writeHead(status, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify(corpo));
      };
      const ok = req.headers.authorization === `Basic ${Buffer.from(`${wp.user}:${wp.password}`).toString('base64')}`;
      const pagina = (tipo, corpo, status = 200) => {
        res.writeHead(status, { 'Content-Type': `${tipo}; charset=utf-8` });
        res.end(corpo);
      };
      if (req.method === 'GET') {
        // o que o diagnóstico lê: uma home simples, ads.txt e a política de privacidade
        if (rota === '/') return pagina('text/html', PAGINA_INICIAL);
        if (rota === '/ads.txt') return pagina('text/plain', 'OWNERDOMAIN=exemplo.com.br\nexemplo.com, 1, DIRECT\n');
        if (rota === '/privacidade/') return pagina('text/html', '<p>Usamos cookies. Terceiros podem exibir anúncios.</p>');
        if (rota === '/wp-json/') return envia(200, { name: 'Site de teste', namespaces: ['wp/v2'] });
        if (rota === '/wp-json/wp/v2/categories') return envia(200, [{ id: 1, name: 'Guias', slug: 'guias', count: 1 }]);
        if (rota === '/wp-json/wp/v2/posts') return envia(200, [{ id: 1, title: { rendered: 'Post antigo' }, link: `${SITE}/post-antigo/`, categories: [1] }]);
        if (rota === '/wp-json/wp/v2/users/me') return ok ? envia(200, { id: 1, name: wp.user }) : envia(401, { code: 'incorrect_password' });
        if (rota === '/wp-json/wpraiz/v2/check-status') return envia(200, { plugin: 'WPRaiz Content API Tool', version: '2.2.0', status: 'active' });
        const lido = /^\/wp-json\/wp\/v2\/posts\/(\d+)$/.exec(rota);
        if (lido && ok) {
          const post = wp.posts[lido[1] - 1];
          return post ? envia(200, { status: post.status, featured_media: post.featured_media ?? 0 }) : envia(404, { code: 'rest_post_invalid_id' });
        }
        return envia(404, { code: 'rest_no_route' });
      }
      if (!ok) return envia(401, { code: 'rest_not_logged_in' });
      const corpo = () => JSON.parse(Buffer.concat(partes).toString());
      const capa = /^\/wp-json\/wp\/v2\/posts\/(\d+)$/.exec(rota);
      if (capa && wp.posts[capa[1] - 1]) {
        Object.assign(wp.posts[capa[1] - 1], corpo());
        return envia(200, { id: Number(capa[1]) });
      }
      if (rota === '/wp-json/wpraiz/v2/update-post') {
        const { post_id: n, ...mudancas } = corpo();
        if (!wp.posts[n - 1]) return envia(404, { code: 'not_found' });
        Object.assign(wp.posts[n - 1], mudancas);
        return envia(200, { message: 'atualizado', post_id: n, post_url: `${SITE}/?p=${n}` });
      }
      if (rota === '/wp-json/wp/v2/media') {
        wp.media.push(Buffer.concat(partes));
        return envia(201, { id: 77, source_url: `${SITE}/wp-content/uploads/imagem.png` });
      }
      if (rota === '/wp-json/wpraiz/v2/create-post') {
        wp.posts.push(corpo());
        const n = wp.posts.length;
        return envia(201, { message: 'criado', post_id: n, post_url: `${SITE}/?p=${n}`, edit_url: `${SITE}/wp-admin/post.php?post=${n}&action=edit` });
      }
      return envia(404, { code: 'rest_no_route' });
    });
  });
}

// ─── processos ──────────────────────────────────────────────────
const filhos = [];

const portaLivre = (porta, host) => new Promise((ok) => {
  const s = net.createServer().once('error', () => ok(false)).once('listening', () => s.close(() => ok(true))).listen({ port: porta, host });
});

async function esperar(url, nome) {
  for (let i = 0; i < 100; i++) {
    try { if ((await fetch(url)).status < 500) return; } catch { /* ainda subindo */ }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`${nome} não respondeu em ${url}`);
}

function subir(nome, comando, args, cwd, env, pasta) {
  const log = fs.openSync(path.join(pasta, `${nome}.log`), 'w');
  const filho = spawn(comando, args, { cwd, env, stdio: ['ignore', log, log] });
  filhos.push(filho);
  return filho;
}

function ambiente(pasta) {
  // nada de serviço externo herdado do terminal
  const env = Object.fromEntries(Object.entries(process.env).filter(([k]) =>
    !/^(GOOGLE_|FIREBASE_|SUPABASE_|POSTHOG_|MERCADOPAGO_|DATAFORSEO_|TAVILY_|APIFY_|DB_|WP_|NEXT_PUBLIC_)|_MODEL$|^(DATABASE_URL|CLOUD_RUN|SETUP_TOKEN|CORS_ORIGINS)$/.test(k)));
  return {
    ...env,
    SKIP_DOTENV: '1', ENV: 'development', DATA_DIR: pasta,
    DATABASE_URL: `sqlite+aiosqlite:///${path.join(pasta, 'e2e.db')}`,
    AUTH_MODE: 'local', AUTH_SECRET: randomBytes(48).toString('base64url'),
    FERNET_SECRET_KEY: `${randomBytes(32).toString('base64url')}=`,
    LLM_PROVIDER: 'fake', BILLING: 'off', ALLOW_PRIVATE_SITES: '1',
    RATE_LIMIT_DEFAULT: '10000/minute', ALLOWED_HOSTS: '127.0.0.1,localhost,[::1]',
    FRONTEND_URL: PAINEL, API_BASE_URL: BACKEND, BACKEND_URL: BACKEND, NEXT_TELEMETRY_DISABLED: '1',
  };
}

const passos = [];
async function ate(condicao, texto) {
  for (let i = 0; i < 150; i++) {
    if (await condicao()) return;
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error(`não aconteceu: ${texto}`);
}
const focado = (alvo) => alvo.evaluate((e) => e === document.activeElement);
const passo = (texto) => { passos.push(texto); console.log(`ok  ${texto}`); };

function medir(rota, rotulo, sessao, espera, preparo) {
  const args = [path.join(RAIZ, 'tools', 'qa-visual.mjs'), `${PAINEL}${rota}`, rotulo];
  if (sessao) args.push('--sessao', sessao);
  if (espera) args.push('--espera', espera);
  if (preparo) args.push('--preparo', preparo);
  // assíncrono: o WordPress simulado vive neste processo e precisa seguir respondendo
  return new Promise((ok) => {
    let saida = '';
    const p = spawn(process.execPath, args, { cwd: RAIZ });
    p.stdout.on('data', (d) => { saida += d; });
    p.stderr.on('data', (d) => { saida += d; });
    p.on('close', (codigo) => {
      console.log(`${codigo === 0 ? 'qa ok ' : 'qa NÃO'}  ${rota}`);
      if (codigo !== 0) console.log(saida.split('\n').slice(-25).join('\n'));
      ok(codigo === 0);
    });
  });
}

async function main() {
  for (const [porta, host] of [[4631, '127.0.0.1'], [4632, '127.0.0.1'], [4632, '::1']]) {
    if (!(await portaLivre(porta, host))) throw new Error(`porta ${porta} (${host}) ocupada: encerre o que está nela antes`);
  }
  if (!fs.existsSync(path.join(WEB, '.next', 'BUILD_ID'))) throw new Error('rode `npm run build` em apps/web antes');

  fs.mkdirSync(path.join(RAIZ, '.run'), { recursive: true });
  const pasta = fs.mkdtempSync(path.join(RAIZ, '.run', 'e2e-'));
  const env = ambiente(pasta);
  const simulado = wordpress();
  let navegador;
  let reprovadas = 0;
  try {
    await new Promise((ok) => simulado.listen({ port: 4632, host: '::1', ipv6Only: true }, ok));
    subir('api', path.join(API, '.venv', 'bin', 'python'), ['-m', 'uvicorn', 'main:app', '--host', '127.0.0.1', '--port', '4632', '--no-proxy-headers'], path.join(API, 'src'), env, pasta);
    subir('painel', process.execPath, [path.join(WEB, 'node_modules', 'next', 'dist', 'bin', 'next'), 'start', '-H', '127.0.0.1', '-p', '4631'], WEB, env, pasta);
    await esperar(`${BACKEND}/api/v1/auth/status`, 'API');
    await esperar(`${PAINEL}/login`, 'painel');

    // a tela de primeiro acesso só existe com o banco vazio
    if (QA && !(await medir('/login', 'primeiro-acesso', null, '#password'))) reprovadas++;

    const { chromium } = carregarPlaywright();
    navegador = await chromium.launch({ channel: 'chrome', headless: true });
    // O navegador de teste roda em inglês de propósito: quem abre o painel num Chrome em inglês
    // tem de ver número e data em português. Com o navegador em pt-BR, o formato errado passava batido.
    const contexto = await navegador.newContext({ viewport: { width: 1440, height: 900 }, locale: 'en-US' });
    const page = await contexto.newPage();
    page.setDefaultTimeout(30000);
    const erros = [];
    page.on('pageerror', (e) => erros.push(`página: ${e.message}`));
    page.on('console', (m) => { if (m.type() === 'error') erros.push(`console: ${m.text()} ${m.location().url}`); });
    const botao = (nome) => page.getByRole('button', { name: nome, exact: true });

    const email = 'dona@example.com';
    const senha = randomBytes(18).toString('base64url');

    await page.goto(PAINEL);
    await page.waitForURL(`${PAINEL}/login`);
    await page.locator('#email').fill(email);
    await page.locator('#password').fill(senha);
    await page.locator('#confirm').fill(senha);
    await page.locator('form button[type=submit]').click();
    await page.waitForURL(`${PAINEL}/dashboard`);
    passo('primeiro acesso: conta dona criada, Início aberto');

    await botao('Sair').first().click();
    await page.waitForURL(`${PAINEL}/login`);
    await page.locator('#email').fill(email);
    await page.locator('#password').fill(senha);
    await page.locator('form button[type=submit]').click();
    await page.waitForURL(`${PAINEL}/dashboard`);
    passo('sair e entrar de novo');

    await page.goto(`${PAINEL}/sites`);
    const endereco = page.getByLabel(/endereço|url/i).first();
    await endereco.fill('exemplo.com.br');
    await endereco.blur();
    await ate(async () => (await endereco.inputValue()) === 'https://exemplo.com.br', 'o endereço ganhar https://');
    await endereco.fill('sem-dominio');
    await page.getByLabel(/usuário/i).first().fill(wp.user);
    await page.locator('input[type=password]').first().fill(wp.password);
    await page.locator('form button[type=submit]').click();
    await page.getByText('Endereço inválido').waitFor();
    passo('endereço sem https:// é completado e endereço errado é explicado na tela');
    await endereco.fill(SITE);
    await page.getByLabel(/usuário/i).first().fill(wp.user);
    await page.locator('input[type=password]').first().fill(wp.password);
    await page.locator('form button[type=submit]').click();
    await page.getByText(/plugin .*(2\.2\.0)/i).first().waitFor();
    passo('WordPress simulado conectado e plugin reconhecido');

    await page.goto(`${PAINEL}/dashboard`);
    await page.getByRole('link', { name: 'Rodar diagnóstico' }).waitFor();
    passo('Início convida a rodar o primeiro diagnóstico');

    await page.goto(`${PAINEL}/diagnostico`);
    await botao('Rodar diagnóstico').waitFor();
    if (await botao('Rodar diagnóstico').isEnabled()) throw new Error('o diagnóstico liberou sem a confirmação');
    await page.getByLabel(/tenho autorização/i).check();
    await botao('Rodar diagnóstico').click();
    await page.locator('#pilar-adx').waitFor({ timeout: 40000 });
    await page.getByText(/Nova rodada neste site em \d+ min/).waitFor();
    const [download] = await Promise.all([page.waitForEvent('download'), botao('Exportar em Markdown').click()]);
    const relatorio = fs.readFileSync(await download.path(), 'utf8');
    if (!relatorio.startsWith('# Diagnóstico') || !relatorio.includes('## AdX')) throw new Error('o Markdown exportado veio incompleto');
    passo('diagnóstico rodado, com intervalo entre rodadas e exportação em Markdown');

    await page.goto(`${PAINEL}/dashboard`);
    await page.getByRole('progressbar').nth(3).waitFor();
    if ((await page.getByRole('progressbar').count()) !== 4) throw new Error('o Início não mostrou os quatro pilares');
    passo('Início mostra o progresso dos quatro pilares');

    let imagensPedidas = 0;
    page.on('request', (r) => { if (r.url().endsWith('/api/v1/publish/image')) imagensPedidas++; });
    await page.goto(`${PAINEL}/planner/new`);
    await page.locator('#new-keyword').fill('horta em apartamento');
    await botao('Gerar artigo').click();
    await page.waitForURL(/\/editor\//);
    const editor = new URL(page.url()).pathname;
    await page.locator('.ProseMirror h2').first().waitFor({ timeout: 90000 });
    passo('artigo gerado com o modelo de teste e aberto no editor');

    // ao abrir o artigo, sem digitar nada, Sumário e contagem já leem o texto
    await page.reload();
    await page.locator('.ProseMirror h2').first().waitFor();
    const contador = (await page.getByText(/^[\d.,]+ palavras$/).first().innerText()).trim();
    const palavras = Number(contador.replace(/\D/g, ''));
    if (palavras < 1000) throw new Error(`o artigo de teste tem ${palavras} palavras: sem milhar, a conferência do separador não prova nada`);
    const esperado = `${String(palavras).replace(/\B(?=(\d{3})+(?!\d))/g, '.')} palavras`;
    if (contador !== esperado) throw new Error(`contagem fora do formato brasileiro: "${contador}" (esperado: "${esperado}")`);
    await botao('Sumário').first().click();
    await page.getByRole('button', { name: /^H2/ }).first().waitFor();
    await botao('Pauta').click();
    await page.getByText('Roteiro', { exact: true }).waitFor();
    await botao('Conteúdo').last().click();
    passo('Sumário, contagem de palavras e Pauta preenchidos ao abrir');

    // outra aba abre o mesmo artigo antes do primeiro envio: ela fica sem saber do post que esta vai criar
    const outraAba = await contexto.newPage();
    await outraAba.goto(`${PAINEL}${editor}`);
    await outraAba.locator('.ProseMirror h2').first().waitFor();
    await page.bringToFront();

    const campoDescricao = () => page.getByPlaceholder('Resumo de até 160 caracteres que aparece no Google');
    const capaNoEditor = () => page.getByRole('link', { name: 'Ver original' });
    await capaNoEditor().waitFor();
    await botao('Config. SEO').click();
    const gerada = await campoDescricao().inputValue();
    if (!gerada.startsWith('Guia de teste sobre')) throw new Error(`a meta descrição gerada não veio preenchida: "${gerada}"`);
    await page.getByRole('button', { name: 'Fechar painel' }).click();
    await botao('Enviar rascunho').click();
    await page.getByText('Rascunho criado no WordPress').waitFor();
    if (wp.posts[0]?.seo_desc !== gerada) throw new Error(`a meta descrição gerada não chegou: ${wp.posts[0]?.seo_desc}`);
    const naTela = Buffer.from(await (await fetch(await capaNoEditor().getAttribute('href'))).arrayBuffer());
    if (wp.media.length !== 1 || !wp.media[0].equals(naTela)) throw new Error(`a capa enviada não é a do editor (${wp.media.length} envios)`);
    if (imagensPedidas) throw new Error(`o editor pediu ${imagensPedidas} imagem(ns) além da que veio com a geração`);
    passo('a capa que vai ao WordPress é a do editor, gerada uma vez só');
    passo('meta descrição gerada vem preenchida e vai no rascunho');

    // a tabela do artigo segue tabela: sem suporte no editor, as células viravam um parágrafo de palavras coladas
    const CELULAS = ['Item', 'O que olhar', 'Objetivo', 'Está escrito em uma frase', 'Fontes', 'Abertas e conferidas', 'Revisão', 'Tem data marcada'];
    const noEditor = await page.locator('.ProseMirror table').locator('th, td').allTextContents();
    if (JSON.stringify(noEditor) !== JSON.stringify(CELULAS)) {
      const trecho = /.{0,90}Está escrito.{0,90}/.exec(await page.locator('.ProseMirror').innerHTML())?.[0];
      throw new Error(`a tabela no editor ficou ${JSON.stringify(noEditor)}; no lugar dela: ${trecho}`);
    }
    if (process.env.PRINT_TABELA) await page.locator('.ProseMirror table').screenshot({ path: process.env.PRINT_TABELA });
    const enviado = String(wp.posts[0]?.content ?? '');
    const celulasEnviadas = [...enviado.matchAll(/<t[hd]\b[^>]*>([\s\S]*?)<\/t[hd]>/g)].map((m) => m[1].replace(/<[^>]+>/g, '').trim());
    if (JSON.stringify(celulasEnviadas) !== JSON.stringify(CELULAS)) {
      throw new Error(`a tabela no rascunho enviado ficou ${JSON.stringify(celulasEnviadas)}; campos do post: ${Object.keys(wp.posts[0] ?? {})}`);
    }
    const sobra = /<colgroup|<table[^>]*\sstyle=|(?:col|row)span="1"|<t[hd][^>]*>\s*<p\b/.exec(enviado)?.[0];
    if (sobra) throw new Error(`a tabela enviada leva marca do editor: ${sobra}`);
    passo('a tabela do artigo segue tabela no editor e no rascunho enviado');

    // a aba aberta antes do primeiro envio manda o mesmo artigo: a API atualiza o post, sem criar outro nem repetir a capa
    await outraAba.bringToFront();
    await outraAba.getByRole('button', { name: 'Enviar rascunho' }).click();
    await outraAba.getByText('Rascunho atualizado no WordPress').waitFor();
    await outraAba.getByText(/atualizei o mesmo post/).waitFor();
    if (wp.posts.length !== 1) throw new Error(`a segunda aba criou outro post: ${wp.posts.length} no simulado`);
    if (wp.media.length !== 1) throw new Error(`a segunda aba mandou a capa de novo (${wp.media.length} envios)`);
    await outraAba.close();
    await page.bringToFront();
    passo('aba aberta antes do primeiro envio atualiza o mesmo post, sem criar outro');

    // de cada tabela de um HTML: as partes, as marcas que leva e, por célula, os blocos e o texto
    const tabelasDe = (html) => page.evaluate((h) => [...new DOMParser().parseFromString(h, 'text/html').querySelectorAll('table')].map((t) => ({
      partes: [...t.children].map((parte) => parte.tagName.toLowerCase()).join('+'),
      marcas: [t, ...t.querySelectorAll('tr, th, td')].flatMap((e) => [...e.attributes].map((a) => `${e.tagName.toLowerCase()}[${a.name}]`)),
      linhas: [...t.rows].map((l) => [...l.cells].map((c) => `${c.tagName.toLowerCase()} ${[...c.children].map((b) => b.tagName.toLowerCase()).join('+') || 'texto'}: ${c.textContent.trim()}`)),
    })), html);
    const noEditorAgora = async () => (await tabelasDe(await page.locator('.ProseMirror').innerHTML())).map((t) => t.linhas);
    const faltas = [];
    const ARTIGO = [['Item', 'O que olhar'], ['Objetivo', 'Está escrito em uma frase'], ['Fontes', 'Abertas e conferidas'], ['Revisão', 'Tem data marcada']];
    const comoArtigo = { partes: 'thead+tbody', marcas: [], linhas: ARTIGO.map((l, i) => l.map((texto) => `${i ? 'td' : 'th'} texto: ${texto}`)) };
    const primeiroEnvio = await tabelasDe(enviado);
    if (JSON.stringify(primeiroEnvio) !== JSON.stringify([comoArtigo])) faltas.push(`a tabela do primeiro envio não é a do artigo: ${JSON.stringify(primeiroEnvio)}`);

    // tabela colada com blocos na célula (dois parágrafos, uma lista) e uma célula vazia: tudo segue dentro dela.
    // A segunda tem um cabeçalho que desce até a linha de dados (rowspan): essa não ganha <thead> na saída.
    await page.locator('.ProseMirror h2').first().click();
    await page.keyboard.press('End');
    await page.locator('.ProseMirror').evaluate((el, html) => {
      const dados = new DataTransfer();
      dados.setData('text/html', html);
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dados, bubbles: true, cancelable: true }));
    }, '<table><tbody><tr><th>Passo</th><th>Detalhe</th><th>Nota</th></tr><tr><td><p>Um</p><p>Dois</p></td><td><ul><li>A</li><li>B</li></ul></td><td></td></tr></tbody></table>'
      + '<table><tbody><tr><th rowspan="2">Plano</th><th>Preço</th></tr><tr><td>10</td></tr></tbody></table>');
    await page.locator('.ProseMirror').getByText('Detalhe', { exact: true }).waitFor();
    const COLADA_NO_EDITOR = [['th p: Passo', 'th p: Detalhe', 'th p: Nota'], ['td p+p: UmDois', 'td ul: AB', 'td p: ']];
    const DESCE_NO_EDITOR = [['th p: Plano', 'th p: Preço'], ['td p: 10']];
    const comColada = await noEditorAgora();
    if (JSON.stringify(comColada) !== JSON.stringify([COLADA_NO_EDITOR, DESCE_NO_EDITOR, ARTIGO.map((l, i) => l.map((texto) => `${i ? 'td' : 'th'} p: ${texto}`))])) {
      faltas.push(`com a tabela colada, o editor ficou com ${JSON.stringify(comColada)}`);
    } else {
      // Enter numa célula vazia abre outro parágrafo nela: não cria linha nem tira o vizinho do lugar
      await page.locator('.ProseMirror table').first().locator('td').nth(2).click();
      await page.keyboard.press('Enter');
      const comEnter = (await noEditorAgora())[0];
      if (JSON.stringify(comEnter) !== JSON.stringify([COLADA_NO_EDITOR[0], ['td p+p: UmDois', 'td ul: AB', 'td p+p: ']])) faltas.push(`Enter na célula vazia deixou ${JSON.stringify(comEnter)}`);
      await page.keyboard.press('Backspace');
    }

    const descricao = 'Como começar uma horta em apartamento, com pouco espaço.';
    await botao('Config. SEO').click();
    await campoDescricao().fill(descricao);
    await page.getByPlaceholder('horta-em-apartamento').first().fill('Horta Prática');
    await botao('Salvar SEO').click();
    await page.getByRole('button', { name: 'Fechar painel' }).click();

    const seta = botao('Escolher o modo de publicação');
    await seta.click();
    await page.getByRole('button', { name: /Fica como rascunho/ }).click();
    await botao('Enviar rascunho').click();
    await ate(() => wp.posts[0]?.seo_desc === descricao && wp.posts[0]?.slug === 'horta-pratica', 'SEO salvo chegar ao WordPress');
    passo('rascunho atualizado no WordPress simulado, com slug e meta descrição');

    const comoColada = { partes: 'thead+tbody', marcas: [], linhas: [['th texto: Passo', 'th texto: Detalhe', 'th texto: Nota'], ['td p+p: UmDois', 'td ul: AB', 'td texto: ']] };
    const comoDesce = { partes: 'tbody', marcas: ['th[rowspan]'], linhas: [['th texto: Plano', 'th texto: Preço'], ['td texto: 10']] };
    const segundoEnvio = await tabelasDe(String(wp.posts[0].content));
    if (JSON.stringify(segundoEnvio) !== JSON.stringify([comoColada, comoDesce, comoArtigo])) faltas.push(`as tabelas do segundo envio ficaram ${JSON.stringify(segundoEnvio)}`);
    if (faltas.length) throw new Error(faltas.join('\n'));
    passo('tabela colada com parágrafos e lista na célula segue inteira, cabeçalho que desce fica no lugar, e as tabelas saem do editor como HTML de artigo');

    await seta.click();
    await page.getByText('Modo de publicação', { exact: true }).waitFor();
    await page.keyboard.press('Escape');
    await page.getByText('Modo de publicação', { exact: true }).waitFor({ state: 'detached' });
    if (!(await focado(seta))) throw new Error('o foco não voltou para o botão do menu');
    passo('Esc fecha o menu de publicação');

    await seta.click();
    await page.getByRole('button', { name: /Publicar agora/ }).click();
    // trocar o modo muda o botão na hora, sem esperar o aviso anterior sumir
    await botao('Publicar').click({ timeout: 3000 });
    await page.getByText('Publicado no WordPress', { exact: true }).waitFor();
    if (wp.posts.length !== 1 || wp.posts[0].status !== 'publish') throw new Error(`o simulado ficou com ${JSON.stringify(wp.posts.map((p) => p.status))}`);
    passo('publicado no WordPress simulado: o mesmo post passou de rascunho para publicado');

    await ate(async () => (await capaNoEditor().count()) === 1, 'a capa continuar depois de publicar');
    if (wp.media.length !== 1) throw new Error(`a mesma capa foi enviada ${wp.media.length} vezes`);

    // digitando: poucos pedidos, e o fim da frase não se perde ao recarregar na hora
    let gravacoes = 0;
    const contar = (pedido) => { if (pedido.method() === 'PATCH') gravacoes++; };
    await page.waitForTimeout(1500);
    page.on('request', contar);
    const frase = 'Frase digitada para conferir o salvamento do texto.';
    await page.locator('.ProseMirror p').last().click();
    await page.keyboard.press('End');
    await page.keyboard.type(` ${frase}`, { delay: 40 });
    await page.reload();
    page.off('request', contar);
    await page.locator('.ProseMirror').getByText(frase).waitFor();
    if (gravacoes > 6) throw new Error(`${gravacoes} gravações para uma frase`);
    await capaNoEditor().waitFor();
    await botao('Atualizar no site').waitFor();
    await botao('Config. SEO').click();
    const guardada = await campoDescricao().inputValue();
    if (guardada !== descricao) throw new Error(`a meta descrição não voltou: ${guardada}`);
    passo(`texto, capa e SEO continuam depois de recarregar (${gravacoes} gravações para a frase digitada)`);

    // o painel sabe do post pelo último envio. Se ele voltou a rascunho no WordPress, "Atualizar no site" não o publica sozinho
    const faltasEnvio = [];
    const semRecusa = (desde) => erros.push(...erros.splice(desde).filter((e) => !/409 \(Conflict\).*\/api\/v1\/publish$/.test(e)));
    await page.getByRole('button', { name: 'Fechar painel' }).click();
    const antesDaRecusa = erros.length;
    wp.posts[0].status = 'draft';
    await botao('Atualizar no site').click();
    await ate(async () => wp.posts[0].status === 'publish' || (await page.getByText(/não está mais no ar/).count()) > 0, 'a resposta ao Atualizar no site');
    if (wp.posts[0].status === 'publish') {
      faltasEnvio.push('"Atualizar no site" publicou de novo um post que tinha voltado a rascunho no WordPress');
    } else {
      // a recusa 409 é a resposta esperada, e o navegador a anota no console
      semRecusa(antesDaRecusa);
      await botao('Enviar rascunho').waitFor();
      await seta.click();
      await page.getByRole('button', { name: /Publicar agora/ }).click();
      await botao('Publicar').click({ timeout: 3000 });
      await ate(() => wp.posts[0].status === 'publish', 'o post voltar ao ar quando a pessoa escolhe publicar');
    }
    await botao('Config. SEO').click();   // o painel volta aberto: é nele que está o botão de gerar de novo

    const [exportado] = await Promise.all([page.waitForEvent('download'), botao('Exportar').click()]);
    if (!/^[a-z0-9-]+\.doc$/.test(exportado.suggestedFilename())) throw new Error(`nome do arquivo: ${exportado.suggestedFilename()}`);

    const regerar = page.getByRole('button', { name: 'Gerar o artigo de novo' });
    // o botão só trava depois de o pedido sair: esperar a resposta começar antes de olhar
    const regerado = page.waitForResponse((r) => r.url().endsWith('/api/v1/articles/generate'));
    await regerar.click();
    await regerado;
    await ate(() => regerar.isEnabled(), 'o artigo terminar de ser gerado de novo');
    passo('gerar de novo termina no mesmo artigo');

    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();
    await page.getByText('Mostrando 1 artigo').waitFor();
    const nota = (await page.getByText(/^SEO \d+%$/).filter({ visible: true }).first().textContent()).replace('SEO ', '');
    await page.goto(`${PAINEL}${editor}`);
    await page.locator('.ProseMirror h2').first().waitFor();
    await botao('Pontuação SEO').click();
    await page.getByText(nota, { exact: true }).waitFor();
    passo(`lista e editor mostram a mesma nota (${nota})`);
    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();

    const abrirLote = botao('Criar em lote');
    await abrirLote.click();
    for (let i = 0; i < 8; i++) {
      await page.keyboard.press('Tab');
      if (!(await page.evaluate(() => document.activeElement === document.body || Boolean(document.activeElement.closest('dialog'))))) {
        throw new Error('o Tab saiu da janela para a página de trás');
      }
    }
    await page.keyboard.press('Escape');
    await page.getByRole('dialog').waitFor({ state: 'detached' });
    if (!(await focado(abrirLote))) throw new Error('o foco não voltou para o botão que abriu a janela');
    passo('janela prende o Tab, fecha com Esc e devolve o foco');

    await abrirLote.click();
    await page.getByRole('dialog').locator('textarea').fill('adubo caseiro\ncompostagem em casa');
    await page.getByRole('button', { name: 'Gerar 2 artigos' }).click();
    await page.getByRole('dialog').waitFor({ state: 'detached' });
    await page.getByText('Mostrando 3 artigos').waitFor();
    // sair da página no meio do lote não perde o texto
    await page.reload();
    await page.getByText('Mostrando 3 artigos').waitFor();
    await page.waitForFunction(() => [...document.querySelectorAll('main span')].filter((e) => e.textContent.trim() === 'Gerado' && e.offsetParent).length === 3, null, { timeout: 120000 });
    passo('dois artigos em lote gerados, mesmo recarregando a página');

    // o lote monta o mesmo envio do editor: SEO do artigo, e o post que já existe é reconhecido
    const publicarLote = async (resumo) => {
      const antes = erros.length;
      await page.getByRole('checkbox', { name: 'Selecionar todos' }).check();
      await botao('Publicar em lote').click();
      const aviso = page.getByRole('status').filter({ hasText: resumo });
      await aviso.waitFor({ timeout: 60000 });
      const texto = (await aviso.textContent()).trim();
      await botao('Fechar notificação').click();
      // a recusa 409 do post que está no ar é a resposta esperada, e o navegador a anota no console
      semRecusa(antes);
      return texto;
    };

    // o lote está enviando um artigo que ainda não tem post, e a pessoa o envia pelo editor: um espera o outro, e nasce um post só
    {
      const antesDoPortao = erros.length;
      let abrir;
      const fechado = new Promise((ok) => { abrir = ok; });
      let retido = '';
      const pedidos = [];
      let respostas = 0;
      let gravados = 0;
      const contaGravado = (r) => { if (r.request().method() === 'PATCH' && r.request().postDataJSON()?.wp_post_id) gravados++; };
      page.on('response', contaGravado);
      await page.route('**/api/v1/publish', async (rota) => {
        const { title } = rota.request().postDataJSON();
        pedidos.push(title);
        if (!retido && !/horta/i.test(title)) {
          retido = title;
          await fechado;
        }
        await rota.fulfill({ response: await rota.fetch() });
        respostas++;
      });
      await page.getByRole('checkbox', { name: 'Selecionar todos' }).check();
      await botao('Publicar em lote').click();
      await ate(() => Boolean(retido), 'o lote chegar ao primeiro rascunho');
      await page.getByRole('row', { name: /adubo/i.test(retido) ? /adubo caseiro/i : /compostagem em casa/i }).getByRole('button', { name: 'Abrir artigo' }).click();
      await page.waitForURL(/\/editor\//);
      await page.locator('.ProseMirror h2').first().waitFor();
      await botao('Enviar rascunho').click();
      await page.waitForTimeout(1500);
      const juntos = pedidos.filter((titulo) => titulo === retido).length;
      abrir();
      // três envios do lote (um deles recusado, o do post no ar) e o do editor; cada envio aceito grava o post no artigo
      await ate(() => respostas >= 4 && gravados >= 3, 'o lote e o editor terminarem os envios e gravarem o post em cada artigo');
      await page.unroute('**/api/v1/publish');
      page.off('response', contaGravado);
      semRecusa(antesDoPortao);
      if (juntos !== 1) faltasEnvio.push(`com o lote enviando o artigo, o envio pelo editor saiu ao mesmo tempo (${juntos} pedidos abertos para o mesmo artigo)`);
      if (wp.posts.length !== 3) faltasEnvio.push(`lote e editor enviando o mesmo artigo deixaram ${wp.posts.length} posts no simulado (esperado: 3)`);
      if (faltasEnvio.length) throw new Error(faltasEnvio.join('\n'));
      passo('lote e editor enviando o mesmo artigo: um espera o outro, e o WordPress fica com um post só');
      await page.goto(`${PAINEL}/planner`);
      await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();
    }

    await publicarLote(/2 de 3 enviados ao WordPress como rascunho\. 1 já está publicado ou agendado no site e ficou como está/);
    if (wp.posts.length !== 3) throw new Error(`o lote deixou ${wp.posts.length} posts no simulado (esperado: 3)`);
    if (wp.posts[0].status !== 'publish') throw new Error(`o lote mudou o post que estava no ar para ${wp.posts[0].status}`);
    const semDescricao = wp.posts.slice(1).filter((p) => !String(p.seo_desc ?? '').startsWith('Guia de teste sobre'));
    if (semDescricao.length) throw new Error(`post do lote sem a meta descrição do artigo: ${semDescricao.map((p) => p.title).join(', ')}`);
    passo('lote envia com a meta descrição do artigo e deixa no ar o post já publicado');

    await publicarLote(/2 de 3 enviados ao WordPress como rascunho/);
    if (wp.posts.length !== 3) throw new Error(`o segundo lote criou post novo: ${wp.posts.length} no simulado`);
    passo('lote de novo atualiza os mesmos posts, sem criar outro');

    // aberto pela lista (o caminho normal), sem recarregar: o Sumário já lê o texto
    await page.getByRole('row', { name: /adubo caseiro/i }).getByRole('button', { name: 'Abrir artigo' }).click();
    await page.waitForURL(/\/editor\//);
    await page.locator('.ProseMirror h2').first().waitFor();
    await botao('Sumário').first().click();
    await page.getByRole('button', { name: /^H2/ }).first().waitFor({ timeout: 5000 });
    await botao('Conteúdo').last().click();
    passo('artigo aberto pela lista mostra o Sumário sem recarregar');

    await botao('Enviar rascunho').click();
    await page.getByText('Rascunho atualizado no WordPress').waitFor();
    if (wp.posts.length !== 3) throw new Error(`o envio pelo editor depois do lote criou post novo: ${wp.posts.length} no simulado`);
    passo('envio pelo editor depois do lote atualiza o mesmo post');

    // o selo editorial é da pessoa: "Publicado" posto à mão não muda o que o botão envia nem tira o artigo do lote
    const selo = page.getByTitle('Clique para alterar status editorial');
    for (const rotulo of ['Em revisão', 'Publicado']) {
      const gravado = page.waitForResponse((r) => r.request().method() === 'PATCH' && r.url().includes('/api/v1/articles/'));
      await selo.click();
      await selo.filter({ hasText: rotulo }).waitFor();
      await gravado;
    }
    await page.reload();
    await selo.filter({ hasText: 'Publicado' }).waitFor();
    await ate(async () => (await botao('Enviar rascunho').count()) + (await botao('Atualizar no site').count()) > 0, 'o botão de envio aparecer');
    if (await botao('Atualizar no site').count()) faltasEnvio.push('com o selo "Publicado" posto à mão num rascunho, o botão principal virou "Atualizar no site"');
    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();
    const comSelo = await publicarLote(/ao WordPress como rascunho/);
    if (!/2 de 3 enviados/.test(comSelo)) faltasEnvio.push(`com o selo "Publicado" posto à mão num rascunho, o lote respondeu: ${comSelo}`);

    // durante o lote a pessoa abre um artigo da fila e salva o SEO: na vez dele, o lote envia o artigo como está
    const DURANTE = 'Descrição salva enquanto o lote enviava.';
    const antesDoLote = erros.length;
    let soltar;
    const portao = new Promise((ok) => { soltar = ok; });
    let primeiro = '';
    const respondidos = [];
    await page.route('**/api/v1/publish', async (rota) => {
      const { title } = rota.request().postDataJSON();
      if (!primeiro && !/horta/i.test(title)) {
        primeiro = title;
        await portao;
      }
      await rota.fulfill({ response: await rota.fetch() });
      respondidos.push(title);
    });
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).check();
    await botao('Publicar em lote').click();
    await ate(() => Boolean(primeiro), 'o lote chegar ao primeiro rascunho');
    const outro = /adubo/i.test(primeiro) ? /compostagem em casa/i : /adubo caseiro/i;
    await page.getByRole('row', { name: outro }).getByRole('button', { name: 'Abrir artigo' }).click();
    await page.waitForURL(/\/editor\//);
    await botao('Config. SEO').click();
    await campoDescricao().fill(DURANTE);
    await botao('Salvar SEO').click();
    soltar();
    await ate(() => respondidos.some((titulo) => outro.test(titulo)), 'o lote enviar o artigo aberto durante o envio').catch((e) => faltasEnvio.push(e.message));
    await page.unroute('**/api/v1/publish');
    semRecusa(antesDoLote);
    const enviadoNoLote = wp.posts.find((post) => outro.test(String(post.title)))?.seo_desc;
    if (enviadoNoLote !== DURANTE) faltasEnvio.push(`o lote enviou o artigo como estava no clique, sem o SEO salvo depois: "${enviadoNoLote}"`);
    await page.waitForTimeout(1000);
    await page.reload();
    await botao('Config. SEO').click();
    const ficou = await campoDescricao().inputValue();
    if (ficou !== DURANTE) faltasEnvio.push(`o lote gravou por cima do SEO salvo durante o envio: ficou "${ficou}"`);
    if (faltasEnvio.length) throw new Error(faltasEnvio.join('\n'));
    passo('o post que saiu do ar não volta sozinho, o selo à mão não muda o envio e o lote envia o artigo como está na vez dele');
    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();

    // a conexão acaba depois da primeira etapa, sem `complete` nem `error`
    await page.route('**/api/v1/articles/generate', (rota) => rota.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      body: `event: phase_update\ndata: ${JSON.stringify({ phase: 'started', data: {} })}\n\n`,
    }));
    await page.goto(`${PAINEL}/planner/new`);
    await page.locator('#new-keyword').fill('geração interrompida');
    await botao('Gerar artigo').click();
    await page.getByText('A conexão caiu antes do fim da geração').waitFor();
    await page.unroute('**/api/v1/articles/generate');
    passo('fim sem complete aparece como geração interrompida');

    const interrompido = new URL(page.url()).pathname;
    const semEnvio = async () => {
      await page.getByText('Sem texto no artigo').waitFor();
      if (await botao('Enviar rascunho').isEnabled()) throw new Error('artigo sem texto liberou o envio');
    };
    await semEnvio();
    await botao('Salvar').click();
    await page.waitForTimeout(1000);
    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('checkbox', { name: 'Selecionar todos' }).waitFor();
    await page.goto(`${PAINEL}${interrompido}`);
    await page.getByText('A geração não terminou').waitFor();
    await botao('Gerar de novo').waitFor();
    await semEnvio();
    passo('artigo interrompido reabre com o aviso e Gerar de novo, e sem texto não é enviado');

    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto(`${PAINEL}/planner`);
    await page.getByRole('button', { name: /^Gerar agora: geração interrompida/ }).click();
    await page.waitForURL(`${PAINEL}${interrompido}`);
    await page.locator('.ProseMirror h2').first().waitFor({ timeout: 90000 });
    await page.setViewportSize({ width: 1440, height: 900 });
    passo('a lista em 375 gera de novo o artigo interrompido');

    if (erros.length) throw new Error(`erros no navegador:\n${erros.join('\n')}`);
    passo('sem erro de console');

    const sessao = path.join(pasta, 'sessao.json');
    await contexto.storageState({ path: sessao });
    await navegador.close();
    navegador = undefined;

    if (QA) {
      const telas = [
        ['/dashboard', 'inicio'], ['/planner', 'artigos'], ['/planner/new', 'criar-artigo'],
        [editor, 'editor', '.ProseMirror h2'], ['/knowledge', 'marca'], ['/presets', 'predefinicoes'],
        ['/keywords', 'palavras-chave'], ['/diagnostico', 'diagnostico', '#pilar-adx'], ['/sites', 'sites'], ['/settings', 'ajustes'],
      ];
      for (const [rota, rotulo, espera] of telas) if (!(await medir(rota, rotulo, sessao, espera ?? 'main h1'))) reprovadas++;
      // o estado de pilar fechado, que o simulado sozinho não alcança
      const fechado = path.join(WEB, 'e2e', 'pilar-fechado.mjs');
      if (!(await medir('/diagnostico', 'diagnostico-pilar-fechado', sessao, '#pilar-adx', fechado))) reprovadas++;
      if (!(await medir('/login', 'entrar', null, '#password'))) reprovadas++;
    }
    console.log(`\n${passos.length} passos; ${QA ? `${reprovadas} tela(s) reprovada(s) no QA` : 'QA visual não pedido'}`);
    process.exitCode = reprovadas ? 1 : 0;
  } catch (erro) {
    console.error(`parou depois de "${passos.at(-1) ?? 'nenhum passo'}": ${erro.message}`);
    console.error(`logs em ${pasta}`);
    process.exitCode = 1;
  } finally {
    await navegador?.close();
    for (const filho of filhos) filho.kill('SIGTERM');
    simulado.close();
    simulado.closeAllConnections();
    // banco, sessão e logs só ficam quando algo precisa ser lido
    if (!process.exitCode) fs.rmSync(pasta, { recursive: true, force: true });
  }
}

await main();
