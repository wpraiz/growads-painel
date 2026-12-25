# Como contribuir

Obrigado pelo interesse. Correção pequena pode vir direto como pull request. Mudança grande começa por uma issue, para combinar o caminho antes de escrever.

## Preparar

```bash
make setup
make dev LLM_PROVIDER=fake
```

`LLM_PROVIDER=fake` dispensa chave de IA. Veja os requisitos no [README](README.md).

## Antes de enviar

```bash
make lint
make test
make build
```

Os testes da API não usam rede externa. O WordPress e o site simulados sobem em portas livres de `127.0.0.1`: `make test` roda com o `make dev` ligado.

## Como escrever a mudança

- **Uma coisa por pull request.** Não reescreva o que funciona no mesmo envio.
- **Teste junto.** Correção na API leva um teste que mostra o problema resolvido.
- **Português do Brasil** em tudo que aparece na tela e na documentação. Código e nomes técnicos podem ser em inglês.
- **Sem segredo no código.** Chave e senha vêm do ambiente. Variável nova entra no `.env.example` sem valor e em [docs/publico/configuracao.md](docs/publico/configuracao.md).
- **Sem dado real.** Use `example.com` e `exemplo.com.br` em exemplos e testes.
- **Sem número, depoimento ou promessa sem prova** em tela ou texto.
- **Diagnóstico só lê.** Nada de teste de senha, varredura de porta ou exploração. Cada item cita a fonte.

## Descrição do pull request

| Parte | O que contar |
|---|---|
| Problema | o que acontece hoje |
| Solução | o que muda |
| Como testei | comandos e telas |
| Risco e volta | o que pode quebrar e como desfazer |

## Licença das contribuições

Ao enviar uma contribuição, você concorda que ela seja distribuída sob a [licença deste repositório](LICENSE) e declara que tem o direito de enviá-la. Não envie código copiado de onde a licença não permite.
