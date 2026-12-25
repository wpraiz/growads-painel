# Mudanças

## 0.1.0 (2026-12-25)

Primeira versão do GrowAds Painel, a partir do WPRaiz ContentHub AI.

### Entrou

- Entrada local: a primeira pessoa cria a conta dona; senha com hash, sessão assinada e limite de tentativas.
- Conexão com WordPress por senha de aplicativo, com reconhecimento do plugin WPRaiz Content API Tool.
- Diagnóstico de Security, Ads, AdSense e AdX, só pelo que a página pública mostra.
- Banco SQLite por padrão; PostgreSQL continua possível.
- Modelo de teste (`LLM_PROVIDER=fake`) para rodar sem chave de IA.
- `make setup`, `dev`, `test`, `lint` e `build`.

### Mudou

- Serviços externos passaram a ser opcionais: sem configuração, a função trabalha localmente ou responde "não configurado".
- Créditos e cobrança desligados por padrão.
- A API confere o endereço do site antes de acessar e bloqueia rede interna.
- O editor mantém as tabelas do artigo, com parágrafos e listas dentro da célula; antes as células viravam um parágrafo só.
- A avaliação do artigo mede o texto que o leitor vê (sem o JSON-LD) e usa o título do artigo como H1.
- Enviar de novo atualiza o mesmo post no WordPress, com o SEO salvo; post que está no ar ou agendado não volta a rascunho.
- "Atualizar no site" vale só para o post que está no ar: se ele saiu do ar ou ficou em outro site, o envio é recusado e nada é publicado.
- O envio em lote manda cada artigo como ele está na vez dele, mesmo que tenha sido editado com o lote andando.
- Editor e lote não enviam o mesmo artigo ao mesmo tempo: um espera o outro, e o WordPress fica com um post só.
- O mesmo artigo aberto em duas abas segue com um post só: a API guarda o post no artigo, passa um envio de cada vez e atualiza o mesmo post, ainda que a aba não soubesse dele.
- Os números do editor (contagem de palavras e afins) saem no formato brasileiro em qualquer navegador; antes seguiam o idioma do navegador de quem abria.
- Licença: FSL-1.1-ALv2.

### Saiu

- Telas de venda, demonstração e planos herdadas.
- Dependência de pnpm; o painel usa npm.
