# Perguntas frequentes

**Preciso de chave de IA?**
Para gerar texto e imagem, sim, do Gemini. Para conectar o site, editar, publicar e rodar o diagnóstico, não. Para testar a geração sem chave: `make dev LLM_PROVIDER=fake`.

**Preciso do plugin da WPRaiz no meu WordPress?**
Não. Com o [WPRaiz Content API Tool](https://wordpress.org/plugins/wpraiz-content-api-tool/) o Painel publica pela rota dele. Sem o plugin, usa a API do próprio WordPress.

**Que senha do WordPress eu informo?**
Uma senha de aplicativo, criada no perfil do usuário em `wp-admin`. Não é a senha de entrar no site, e pode ser revogada sozinha. Veja a [documentação do WordPress](https://developer.wordpress.org/advanced-administration/security/application-passwords/).

**Meu WordPress roda no meu computador e a conexão é recusada.**
Endereço interno é bloqueado por segurança. Ligue com `make dev ALLOW_PRIVATE_SITES=1`.

**A API diz que falta `FERNET_SECRET_KEY`.**
O `make setup` cria a chave em `apps/agents/.env`. Se o arquivo já existia sem ela, gere uma com o comando que está em `apps/agents/.env.example` e acrescente a linha.

**Onde ficam meus dados?**
Em `.run/`, na pasta do projeto: banco, imagens e o segredo da sessão. Para guardar uma cópia, copie `.run/` e `apps/agents/.env` juntos.

**Esqueci a senha da conta dona.**
Ainda não há recuperação de senha. Apagar o banco em `.run/` recomeça do zero e perde artigos e o site conectado.

**O Painel manda dados para fora?**
Ele fala com o seu WordPress. Com IA configurada, o texto do pedido vai para o Google. Os serviços opcionais só recebem algo quando você configura a chave deles. O PostHog só liga com chave, e a telemetria do Next.js fica desligada pelo `make`.

**Dá para colocar na internet?**
O projeto é feito e testado para uso na própria máquina. Hospedar pede os cuidados de [SECURITY.md](../../SECURITY.md) e ainda não foi testado.

**Tem Docker?**
Ainda não no pacote: não foi testado.

**Posso usar no meu trabalho?**
Uso interno é permitido. O que a licença barra é oferecer a outros um produto ou serviço comercial que faça o papel do Painel. Veja [LICENSE](../../LICENSE).

**O diagnóstico aprova meu site no AdSense ou no AdX?**
Não. Ele mostra o que dá para ver de fora e o que falta conferir à mão. A decisão é do Google.
