# Diagnóstico

Os 44 itens de uma rodada em um site conectado, e de onde vem a regra de cada um. O Painel confere 37; os outros 7 são de conferência manual, com a fonte para você ler.

## Limites

- Só leitura, só no que a página pública mostra.
- Só em site que você conectou e marcou como seu ou autorizado.
- Até 25 requisições por rodada, com tempo limite curto, e uma rodada por site a cada 5 minutos.
- Identificação própria no `User-Agent`.
- Sem teste de senha, varredura de porta ou exploração.

## Como ler o resultado

| Estado | Sentido |
|---|---|
| ok | conferido e em ordem |
| atenção | vale melhorar |
| problema | precisa de correção |
| não verificado | não deu para conferir desta vez |
| manual | máquina não confere: vira lista de conferência |

O resumo conta os itens por estado, por pilar. Não há nota, e um pilar todo em ok não garante aprovação em programa nenhum: quem decide é o programa.

"Boa prática" nas tabelas abaixo quer dizer que o item é recomendação do projeto, sem uma exigência oficial citada.

## Security

O que o site mostra em público: HTTPS, certificado, cabeçalhos de proteção e pontos expostos do WordPress.

| Item | Quem confere | Fonte |
|---|---|---|
| HTTPS com redirecionamento | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#strict-transport-security) |
| HSTS | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#strict-transport-security) |
| Validade do certificado | o Painel | boa prática |
| Content-Security-Policy | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#content-security-policy) |
| X-Content-Type-Options | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#x-content-type-options) |
| Proteção contra moldura | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#x-frame-options) |
| Referrer-Policy | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#referrer-policy) |
| Permissions-Policy | o Painel | [OWASP Secure Headers](https://secure-headers-project.owasp.org/response-headers/#permissions-policy) |
| Conteúdo misto na página inicial | o Painel | boa prática |
| Versão do WordPress à mostra | o Painel | [Hardening WordPress](https://developer.wordpress.org/advanced-administration/security/hardening/) |
| xmlrpc.php aberto | o Painel | [XML-RPC no WordPress](https://developer.wordpress.org/apis/xml-rpc/) |
| Lista de usuários pela API | o Painel | [REST API do WordPress: usuários](https://developer.wordpress.org/rest-api/reference/users/) |
| Usuário revelado por ?author= | o Painel | boa prática |
| Listagem da pasta de uploads | o Painel | boa prática |
| security.txt | o Painel | [RFC 9116](https://www.rfc-editor.org/rfc/rfc9116) |

## Ads

O `ads.txt`, os scripts de anúncio da página inicial e o sinal de consentimento.

| Item | Quem confere | Fonte |
|---|---|---|
| ads.txt no lugar | o Painel | [especificação ads.txt 1.1](https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md) |
| Campos das linhas do ads.txt | o Painel | [especificação ads.txt 1.1](https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md) |
| OWNERDOMAIN e MANAGERDOMAIN | o Painel | [especificação ads.txt 1.1](https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md) |
| Linhas repetidas | o Painel | [especificação ads.txt 1.1](https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md) |
| Linha do Google no ads.txt | o Painel | [Guia do arquivo ads.txt (AdSense)](https://support.google.com/adsense/answer/12171612) |
| Scripts de anúncio na página inicial | o Painel | boa prática |
| Sinal de plataforma de consentimento | o Painel | [Requisitos de gestão de consentimento do Google](https://support.google.com/adsense/answer/13554116) |

## AdSense

Páginas institucionais, rastreamento e o que o programa pede do conteúdo. Três itens são de conferência manual.

| Item | Quem confere | Fonte |
|---|---|---|
| Política de privacidade | o Painel | [Políticas para editores do Google](https://support.google.com/adsense/answer/10502938) |
| Página Sobre | o Painel | boa prática |
| Página de Contato | o Painel | boa prática |
| Termos de uso | o Painel | boa prática |
| Posts publicados | o Painel | [Páginas prontas para o AdSense](https://support.google.com/adsense/answer/7299563) |
| robots.txt e os robôs do Google | o Painel | [Acesso do rastreador do AdSense no robots.txt](https://support.google.com/adsense/answer/10532) |
| sitemap.xml | o Painel | boa prática |
| Meta viewport | o Painel | boa prática |
| Idioma declarado | o Painel | boa prática |
| Página 404 própria | o Painel | boa prática |
| ads.txt com o ID de editor | o Painel | [Guia do arquivo ads.txt (AdSense)](https://support.google.com/adsense/answer/12171612) |
| Conteúdo original e útil | você (**manual**) | [Páginas prontas para o AdSense](https://support.google.com/adsense/answer/7299563) |
| Temas e práticas proibidos | você (**manual**) | [Políticas para editores do Google](https://support.google.com/adsense/answer/10502938) |
| Cliques e posição dos anúncios | você (**manual**) | [Políticas do programa AdSense](https://support.google.com/adsense/answer/48182) |

## AdX

A base do AdSense, mais o que entra quando há parceiro gerenciador e público na Europa. Quatro itens são de conferência manual.

| Item | Quem confere | Fonte |
|---|---|---|
| Base do AdSense | o Painel | boa prática |
| MANAGERDOMAIN quando há parceiro | o Painel | [especificação ads.txt 1.1](https://github.com/InteractiveAdvertisingBureau/Supply-Chain-Validation/blob/main/ads.txt%20v1.1.md) |
| Privacidade cita fornecedores e cookies | o Painel | [Conteúdo obrigatório (AdSense)](https://support.google.com/adsense/answer/1348695) |
| Consentimento para a Europa (sinal de TCF) | o Painel | [Requisitos de gestão de consentimento do Google](https://support.google.com/adsense/answer/13554116) |
| Plataforma de consentimento certificada | você (**manual**) | [Requisitos de gestão de consentimento do Google](https://support.google.com/adsense/answer/13554116) |
| Origem e qualidade do tráfego | você (**manual**) | [Como evitar tráfego inválido](https://support.google.com/adsense/answer/1112983) |
| Central de políticas da conta | você (**manual**) | [Problemas com as políticas (AdSense)](https://support.google.com/adsense/answer/7003627) |
| Políticas de editores no Ad Manager | você (**manual**) | [Políticas para editores do Google (Ad Manager)](https://support.google.com/admanager/answer/10502938) |

A especificação do ads.txt é do [IAB Tech Lab](https://iabtechlab.com/ads-txt/). Links abertos em 25/12/2026. Política muda: confira na fonte antes de decidir.
