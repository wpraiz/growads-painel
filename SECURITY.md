# Segurança

## Como avisar

Escreva para **contato@wpraiz.com.br** com o assunto "Segurança: GrowAds Painel". Não abra issue pública para problema de segurança.

Conte:

- o que acontece e o que alguém conseguiria fazer com isso;
- os passos para reproduzir;
- a versão ou o commit;
- se você já contou para mais alguém.

Não mande senha, chave ou dado de outra pessoa. Teste só em instalação e site que sejam seus ou que você tenha autorização para testar.

## O que o projeto já faz

- Conta local com senha guardada por hash próprio para senha, sessão assinada e limite de tentativas.
- Senha de aplicativo do WordPress cifrada no banco.
- Bloqueio de endereço interno ao acessar o site informado.
- A API responde só pelos nomes listados em `ALLOWED_HOSTS` e às origens listadas em CORS.

## Ao rodar

- O `make dev` escuta só em `127.0.0.1`. Ele é para uso na própria máquina, não para expor na internet.
- Para expor, use `ENV=production` com `AUTH_SECRET` e `SETUP_TOKEN` definidos, HTTPS na frente e a lista de `ALLOWED_HOSTS` ajustada. Esse arranjo ainda não foi testado pelo projeto.
- Os arquivos `.env` e a pasta `.run/` têm segredo e dado seu: não entram no git e não vão em issue.

## Versões

Correção de segurança sai na versão mais recente.
