"""
Modelo de teste (`LLM_PROVIDER=fake`): mesma entrada, mesma saída, sem rede.

O texto produzido se identifica como texto de teste e não traz número nem fato.
"""

import hashlib
import json
import struct
import zlib

_MARK = "Texto de teste gerado pelo modelo falso."

# Cada seção tem o seu texto: o artigo de exemplo não repete frase.
# O texto fala de método (planejar, escrever, conferir, publicar) e serve para qualquer assunto.
_SECTIONS = (
    ("Por onde começar com {topic}", (
        "Antes de tratar de {topic}, defina a pergunta que a pessoa traz. Quem chega pela busca quer a "
        "resposta nas primeiras linhas, sem rodeio. Anote essa pergunta em uma frase e deixe à vista enquanto escreve.",
        "Depois, veja o que o seu site já publicou sobre o assunto. Um texto antigo pode ser atualizado em vez de "
        "ganhar um concorrente dentro de casa. Guarde os endereços para ligar os artigos entre si.",
        "Escolha então <strong>um recorte</strong>. Artigo que tenta cobrir tudo costuma ficar raso; um recorte "
        "claro rende um texto útil e abre espaço para os próximos.",
        "Se o tema for novo no site, comece por um texto de base, que apresenta o assunto e aponta para os "
        "aprofundamentos. Ele serve de porta de entrada para quem chega sem contexto.",
        "Feche esta etapa com uma frase que resume o que o artigo vai entregar. Ela vira o fio do texto: tudo "
        "o que não ajuda a cumpri-la fica de fora.",
    )),
    ("Para quem você escreve", (
        "Descreva o leitor em poucas palavras: o que ele já sabe, o que procura e o que o faria desistir da "
        "leitura. Essa descrição decide o vocabulário, os exemplos e o tamanho do texto.",
        "Quem está começando precisa de contexto e de termos explicados. Já quem conhece o tema quer ir direto "
        "ao ponto e encontra valor nos detalhes práticos. Misturar os dois públicos no mesmo artigo cansa ambos.",
        "Na dúvida, escreva para <strong>uma pessoa só</strong>. Imagine alguém real fazendo a pergunta e "
        "responda como responderia em uma conversa, com clareza e sem enfeite.",
        "Releia essa descrição antes de cada revisão. Trecho que não serve a essa pessoa, por mais bem escrito "
        "que esteja, pode sair sem prejuízo.",
        "Vale registrar também o que esse público costuma perguntar depois. As dúvidas seguintes indicam os "
        "links que fazem sentido no fim da página.",
    )),
    ("Como dividir o assunto em partes", (
        "Separe o tema em blocos que se sustentam sozinhos. Cada bloco vira uma seção, com um subtítulo que diz "
        "o que há ali, para que o visitante possa pular direto ao que interessa.",
        "Ordene os blocos do mais urgente para o mais específico. A resposta principal vem primeiro; o detalhe, "
        "o caso particular e a exceção ficam para depois.",
        "Com a lista pronta, confira se alguma parte ficou sem função. Seção que não responde a nada é candidata "
        "a sair antes mesmo de ser escrita.",
        "Guarde o que sobrar em um arquivo de ideias. O material que não coube neste artigo costuma ser o ponto "
        "de partida do seguinte.",
        "Dê a cada parte um tamanho proporcional à importância. Bloco central merece mais espaço; observação "
        "lateral cabe em poucas linhas.",
    )),
    ("Passo a passo para escrever sobre {topic}", (
        "Comece pelo esqueleto: título, subtítulos e uma linha sobre o que cada seção entrega. Só então escreva "
        "os parágrafos, um bloco por vez, na ordem que for mais fácil.",
        "Escreva a primeira versão sem parar para lapidar. Revisar enquanto se escreve trava o raciocínio; o "
        "corte e o ajuste ficam para a segunda passada, com o texto inteiro na tela.",
        "Na revisão, <strong>leia em voz alta</strong>. Frase que tropeça na fala também tropeça na leitura. "
        "Troque termos vagos por palavras concretas e corte o que repete uma ideia já dita.",
        "Peça a leitura de outra pessoa, ou deixe o artigo descansar e volte a ele mais tarde. A distância "
        "mostra saltos de lógica que passam despercebidos na hora.",
        "Termine com uma checagem simples: o título bate com o conteúdo, cada subtítulo cumpre o que anuncia e "
        "a pergunta inicial foi respondida.",
    )),
    ("Cuidados antes de publicar", (
        "Confira cada informação na fonte original. Dado sem origem não entra; opinião aparece marcada como "
        "opinião. Esse cuidado protege quem lê e a reputação do site.",
        "Veja também como o texto aparece no celular. Parágrafos curtos, subtítulos frequentes e listas ajudam "
        "a leitura em tela pequena.",
        "Revise o título e a descrição que vão para a busca. Os dois prometem o que o artigo entrega, nem mais "
        "nem menos, com as palavras que o público usaria.",
        "Abra os links um por um e veja se as imagens têm descrição. São detalhes rápidos de conferir, e que "
        "pesam para quem usa leitor de tela ou conexão lenta.",
        "Deixe anotado quem revisou e em que data. Quando surgir uma correção, esse histórico mostra o que "
        "mudou e evita refazer o caminho.",
    )),
    ("Erros comuns", (
        "Um erro que aparece cedo é escrever para o buscador e esquecer a pessoa. Repetir o mesmo termo a cada "
        "linha deixa o texto artificial e não ajuda ninguém a decidir nada.",
        "Outro deslize é prometer no título o que o texto não cumpre. O visitante percebe logo, fecha a página "
        "e dificilmente volta.",
        "Também atrapalha publicar e nunca mais olhar. Conteúdo envelhece: link quebra, regra muda, exemplo "
        "perde o sentido. Sem revisão marcada, o artigo vira um problema silencioso.",
        "Evite ainda a explicação sem exemplo. Uma ideia abstrata exige esforço; um caso concreto, mesmo "
        "simples, faz o conceito assentar.",
        "Há quem copie a estrutura de um concorrente e só troque as palavras. O resultado sai parecido com o "
        "que já existe e não dá motivo para a escolha do seu site.",
        "Desconfie do parágrafo que serve apenas para ocupar espaço. Tamanho não é qualidade; clareza é.",
    )),
    ("Como acompanhar o resultado", (
        "Defina antes o que seria um bom resultado para este artigo: mais leituras completas, mais cliques para "
        "outra página, menos dúvidas chegando pelo contato. Sem essa régua, qualquer variação parece boa ou ruim.",
        "Acompanhe por um período antes de mexer. Mudar o texto a cada oscilação impede saber o que funcionou. "
        "Registre a data de cada alteração para comparar o antes e o depois.",
        "Entenda também o caminho de quem leu: de onde veio, até onde foi e para onde seguiu. Esses sinais "
        "mostram se o artigo respondeu à pergunta ou deixou a pessoa procurando em outro lugar.",
        "Reúna as observações em um só lugar, junto do endereço do artigo. Com o tempo, esse registro mostra "
        "padrões do seu público que nenhuma ferramenta entrega pronta.",
        "Compartilhe o que aprendeu com quem escreve junto. Um resumo curto, do que funcionou e do que não "
        "funcionou, melhora o próximo texto de toda a equipe.",
    )),
    ("Próximos passos com {topic}", (
        "Com o artigo no ar, liste as dúvidas que ele não respondeu. Cada uma pode virar um texto novo, ligado "
        "ao primeiro por um link, formando um conjunto que se percorre sem sair do site.",
        "Aproveite para atualizar os textos antigos que tocam no assunto. Um parágrafo novo e um link para o "
        "artigo recente já renovam uma página que estava parada.",
        "Quando o conjunto crescer, organize uma página que reúna os artigos por tema. Ela ajuda o visitante a "
        "se localizar e mostra o caminho de leitura que você recomenda.",
        "Reserve um momento para rever o processo, além do conteúdo. O que travou na escrita desta vez é a "
        "primeira coisa a ajustar na próxima.",
        "Marque na agenda a próxima revisão. Trabalhar {topic} é um processo contínuo: planejar, escrever, "
        "conferir, publicar e voltar ao começo com o que aprendeu.",
    )),
)

_ANSWER = (
    "Compare o resultado com a régua definida antes de publicar. Se a pessoa encontra a resposta, segue para "
    "outra página e volta ao site, o conteúdo está cumprindo o papel dele."
)


def _heading(index: int, topic: str) -> str:
    return _SECTIONS[index][0].format(topic=topic)


def _paragraphs(index: int, topic: str) -> list[str]:
    return [f"<p>{text.format(topic=topic)}</p>" for text in _SECTIONS[index][1]]


def _article(topic: str) -> str:
    blocks = [
        f"<h1>{topic}: guia prático de teste</h1>",
        f"<blockquote>Guia de teste sobre {topic}, com passos simples para começar hoje.</blockquote>",
        f"<p>{_MARK} Ele mostra como fica um artigo sobre {topic}, do título à publicação, sem afirmar fato nem número.</p>",
    ]
    for index in range(len(_SECTIONS)):
        blocks.append(f"<h2>{_heading(index, topic)}</h2>")
        paragraphs = _paragraphs(index, topic)
        if index == 2:
            paragraphs.insert(2, "<ul><li>Liste o objetivo do artigo</li><li>Separe o material de apoio</li><li>Marque uma data de revisão</li></ul>")
        if index == 4:
            paragraphs.insert(
                2,
                "<table><thead><tr><th>Item</th><th>O que olhar</th></tr></thead><tbody>"
                "<tr><td>Objetivo</td><td>Está escrito em uma frase</td></tr>"
                "<tr><td>Fontes</td><td>Abertas e conferidas</td></tr>"
                "<tr><td>Revisão</td><td>Tem data marcada</td></tr>"
                "</tbody></table>",
            )
        blocks.extend(paragraphs)
    blocks.append(f"<h3>Como saber se {topic} está rendendo no seu site?</h3>")
    blocks.append(f"<p>{_ANSWER}</p>")
    return "\n\n".join(blocks)


def _outline(topic: str) -> str:
    sections = [{"type": "intro", "heading": None, "target_words": 150}]
    sections += [
        {"type": "h2", "heading": _heading(index, topic), "target_words": 200, "format": "paragraphs"}
        for index in range(len(_SECTIONS))
    ]
    return json.dumps(
        {
            "title_suggestion": f"{topic}: guia prático de teste",
            "meta_description": f"Guia de teste sobre {topic}.",
            "total_target_words": 1800,
            "sections": sections,
        },
        ensure_ascii=False,
    )


def _brand(topic: str) -> str:
    return json.dumps(
        {
            "brand_name": "Marca de teste",
            "niche": "Teste",
            "about_brand": _MARK,
            "target_audience": ["Leitores de teste"],
            "brand_voice": ["clara", "direta"],
            "competitors": [],
            "content_pillars": ["Guias", "Dúvidas comuns"],
            "tone": "claro e direto",
        },
        ensure_ascii=False,
    )


def _topics(topic: str) -> str:
    return json.dumps(
        [
            {
                "title": f"Tema de teste {n}: {topic}",
                "pillar": "Guias",
                "difficulty": "MÉDIO",
                "description": _MARK,
            }
            for n in (1, 2, 3)
        ],
        ensure_ascii=False,
    )


def generate(purpose: str, prompt: str, context: dict) -> str:
    topic = (str(context.get("topic") or "").strip() or "assunto de teste")[:120]
    topic = topic.replace("<", "").replace(">", "")
    if purpose == "article":
        return _article(topic)
    if purpose == "section":
        return f"<h2>{topic}</h2>\n\n" + "\n\n".join(_paragraphs(0, topic))
    if purpose == "outline":
        return _outline(topic)
    if purpose == "brand_profile":
        return _brand(topic)
    if purpose == "topics":
        return _topics(topic)
    return f"{_MARK} {hashlib.sha256(prompt.encode()).hexdigest()[:12]}"


def embedding(text: str, size: int = 768) -> list[float]:
    seed = hashlib.sha256(text.encode()).digest()
    return [(seed[i % len(seed)] - 128) / 128 for i in range(size)]


def image(width: int = 160, height: int = 90) -> bytes:
    """PNG 16:9 de uma cor só, montado na hora."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    rows = (b"\x00" + bytes((17, 94, 89)) * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")
