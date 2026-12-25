# GrowAds Painel

Conecte seu site e gere conteúdo de alta qualidade, security, ads, AdSense e AdX.

Painel para quem tem site em WordPress. Ele conecta o site, escreve artigos com agentes de IA, publica e confere, pelo que a página pública mostra, o que falta em segurança e monetização. Roda na sua máquina, com conta local e banco em arquivo.

Por [WPRaiz](https://wpraiz.com.br). A trajetória que chegou até aqui está em [growads-startup.wpraiz.com.br](https://growads-startup.wpraiz.com.br/#trajetoria).

![Diagnóstico no GrowAds Painel: progresso de Security, Ads, AdSense e AdX](docs/publico/img/painel-diagnostico-recorte.webp)

<sub>Recorte do diagnóstico, com um site de exemplo e o modelo de teste.</sub>

## Os cinco pilares

| Pilar | O que faz |
|---|---|
| **Conteúdo** | Agentes pesquisam, montam a estrutura, escrevem e revisam o artigo. Você edita e publica no WordPress como rascunho, publicado ou agendado. |
| **Security** | Confere HTTPS, cabeçalhos de segurança, certificado, o que o WordPress deixa exposto e o `security.txt`. |
| **Ads** | Lê o `ads.txt`, aponta linha inválida ou repetida e procura sinais de anúncio e de consentimento na home. |
| **AdSense** | Confere páginas institucionais, posts, `robots.txt`, `sitemap.xml` e o que mais a máquina consegue ver antes do pedido de análise. |
| **AdX** | Parte da base do AdSense e soma os pontos de Ad Manager e de parceiro de monetização. |

O diagnóstico só lê páginas públicas do site que você conectou e marcou como seu. Ele não dá nota nem promete aprovação: mostra a evidência, como resolver e a fonte. O que máquina não confere vira lista de conferência. Detalhe de cada item em [docs/publico/diagnostico.md](docs/publico/diagnostico.md).

## Requisitos

- Git e `make`
- Node.js 20.9 ou mais novo
- Python 3.12 e [uv](https://docs.astral.sh/uv/)
- macOS ou Linux. Testado em macOS; Linux e Windows ainda não foram testados.

## Como rodar

```bash
git clone https://github.com/wpraiz/growads-painel.git
cd growads-painel
make setup
make dev
```

Abra `http://127.0.0.1:4631`. No primeiro acesso você cria a conta dona, com e-mail e senha. Depois, em **Sites**, informe o endereço do WordPress, o usuário e uma [senha de aplicativo](https://developer.wordpress.org/advanced-administration/security/application-passwords/).

O plugin [WPRaiz Content API Tool](https://wordpress.org/plugins/wpraiz-content-api-tool/) é recomendado. Sem ele, o Painel publica pela API do próprio WordPress.

O `make setup` cria `apps/agents/.env` com a chave que cifra a senha do WordPress. Guarde esse arquivo: sem a mesma chave, a senha guardada não abre.

### Testar sem chave de IA

```bash
make dev LLM_PROVIDER=fake
```

O modelo de teste devolve um texto fixo, sem rede. Serve para percorrer a geração e a publicação inteiras.

Para um WordPress no seu computador ou na sua rede, acrescente `ALLOW_PRIVATE_SITES=1`.

## Com e sem chave de IA

| Funciona sem chave | Precisa de chave do Gemini |
|---|---|
| Conta local e entrada | Gerar artigo |
| Conectar o WordPress | Imagem de destaque gerada |
| Escrever, editar e guardar artigos | Guardar conhecimento da marca para consulta |
| Publicar no WordPress | Ajuda de IA dentro do editor e sugestões |
| Diagnóstico | |

As chaves entram em dois arquivos, um para a API e outro para o painel:

```bash
# apps/agents/.env   (geração de artigo e imagem)
GOOGLE_API_KEY=

# apps/web/.env.local   (IA dentro do editor e sugestões)
GOOGLE_GENERATIVE_AI_API_KEY=
```

Opcionais, cada um só entra em uso quando configurado: DataForSEO (palavras-chave e análise de conteúdo), Tavily ou Apify (pesquisa na web), Supabase (imagens fora do disco). Lista completa em [docs/publico/configuracao.md](docs/publico/configuracao.md).

## Comandos

| Comando | O que faz |
|---|---|
| `make setup` | instala a API e o painel |
| `make dev` | liga os dois |
| `make test` | testes da API |
| `make lint` | linter da API, linter e tipos do painel |
| `make build` | versão de produção do painel |

## Documentação

- [Arquitetura](docs/publico/arquitetura.md)
- [Configuração](docs/publico/configuracao.md)
- [Diagnóstico](docs/publico/diagnostico.md)
- [Perguntas frequentes](docs/publico/perguntas-frequentes.md)

## Licença

Código aberto para uso (fair source), sob a [FSL-1.1-ALv2](LICENSE). Em palavras simples:

- **Pode** usar, estudar, mudar e redistribuir, inclusive no uso interno da sua empresa, em ensino e pesquisa não comerciais e em serviço profissional para quem usa o Painel dentro da licença.
- **Não pode** oferecer a outros, em produto ou serviço comercial, algo que substitua o Painel ou outro produto da WPRaiz feito com ele, ou que entregue a mesma função ou uma muito parecida.
- **Ao redistribuir**, leve junto a licença e os avisos de autoria. Nomes e marcas não vão junto.
- **Depois de dois anos**, cada versão passa a valer também sob Apache 2.0.

Isto é um resumo. O que vale é o texto de [LICENSE](LICENSE). O software é entregue como está, sem garantia.

Não copiamos, ampliamos, conectamos e compartilhamos.

## Como contribuir

Leia [CONTRIBUTING.md](CONTRIBUTING.md). Problema de segurança não vai em issue pública: veja [SECURITY.md](SECURITY.md). Mudanças em [CHANGELOG.md](CHANGELOG.md).

## In English

GrowAds Painel is a self-hosted panel for WordPress sites: connect a site, generate articles with AI agents, publish them, and check security, ads.txt, AdSense and AdX readiness from what the public pages show. Run `make setup` and `make dev`, then open `http://127.0.0.1:4631`. Interface and documentation are in Brazilian Portuguese. Source-available under FSL-1.1-ALv2 (fair source); each version becomes Apache 2.0 after two years. By [WPRaiz](https://wpraiz.com.br).
