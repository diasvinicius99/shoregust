# shoregust

[Português](#português) | [English](#english)

## Português

Previsão diária de vento para as praias de Florianópolis: card para o Instagram [@shoregust](https://www.instagram.com/shoregust/) e uma página para cada hospedagem cadastrada.

### Funcionamento

Todos os dias às 18h17 de Brasília, o GitHub Actions:

1. baixa a previsão da MET Norway para o dia seguinte;
2. gera o card (JPEG 1080x1350) e a legenda, e guarda ambos em `cards/`;
3. gera e publica no GitHub Pages as páginas das hospedagens ativas, em `/p/SLUG/`;
4. publica o card no Instagram, somente se a variável `PUBLICAR` for `sim`; sem ela, faz um ensaio.

O horário do GitHub Actions é aproximado: a execução pode atrasar.

### Método

A origem do vento é a média vetorial das 8h às 19h. Para cada uma das 19 praias, calcula-se o ângulo entre a origem do vento e o azimute para onde a praia abre:

| Ângulo | Classe |
|---|---|
| 120° ou mais | abrigada (vento de terra) |
| entre 60° e 120° | lateral |
| 60° ou menos | exposta (vento do mar) |

O card lista as 4 praias de maior ângulo e as 3 de menor ângulo. Quando uma delas é lateral, isso é indicado.

Limitações:

- um único ponto de previsão (27,58° S, 48,54° O) representa toda a ilha;
- morros, vales e edificações não são considerados;
- o vento é o médio; a fonte usada não inclui rajadas;
- abrigo do vento não indica mar calmo, ausência de correntes nem água própria para banho;
- o azimute do Pântano do Sul é aproximado.

### Tempo severo e falhas

Com vento médio horário de 45 km/h ou mais, ou chuva de 50 mm ou mais no dia, nenhum card é gerado, uma issue é aberta e as páginas mostram um aviso com indicação da Defesa Civil. Como a fonte não traz rajadas, o limite de vento considera um fator de rajada aproximado de 1,4: 45 km/h de vento médio correspondem a rajadas de cerca de 63 km/h.

Se a atualização falhar, as páginas passam a mostrar "previsão indisponível". O mesmo ocorre se o próprio workflow não rodar: cada página compara a data da previsão com o dia atual em Brasília e oculta dados vencidos.

Este projeto não emite alertas oficiais. Em tempo severo, consulte a [Defesa Civil](https://defesacivil.sc.gov.br/) e o INMET.

### Requisitos

- Python 3.11 ou superior;
- `python3-pil` e `fonts-inter`, para o card;
- `python3-qrcode`, para o cartaz;
- GitHub CLI (`gh`), somente para renovar tokens do login antigo.

### Uso local

```bash
python3 card.py --contato EMAIL                      # card e legenda de amanhã
python3 paginas.py                                   # páginas em site/
python3 qr.py SLUG --destino PASTA                   # cartaz A5 com QR
python3 publicar.py --dia AAAA-MM-DD --imagem URL    # ensaio
```

O contato é uma exigência da MET Norway e segue no cabeçalho `User-Agent`.

### Reels

Vídeos verticais (1080x1920, 30 fps, até 3,5 MB), gravados em `reels/` com capa JPG e legenda TXT. Requerem `python3-numpy`, `ffmpeg` e `fonts-inter`. A publicação é manual.

```bash
python3 satelite.py                 # nuvens sobre o Sul, observadas pelo GOES-19
CONTATO=EMAIL python3 virada.py     # chuva na virada do ano em 10 capitais
python3 reel.py boia                # vento de terra e segurança
```

- `satelite.py` mostra somente as imagens reais das últimas 9 h, com a hora de cada uma e sem previsão. A frase "nuvens de oeste para leste" descreve a animação de 30/12/2026; confira o movimento antes de reutilizar.
- `virada.py` soma a chuva da MET Norway das 22h às 2h e confere com o INMET para a noite de 31/12: "seco", as duas fontes sem chuva; "chuva fraca", as duas com chuva e menos de 1 mm; "leva guarda-chuva", as duas com chuva e 1 mm ou mais; "pode pingar", as fontes divergem. Cada cidade mostra os milímetros e a hora de maior volume ou, sem chuva, a temperatura à meia-noite. A ordem vai da mais seca à mais chuvosa, pelos milímetros e, no empate, pelo INMET. Cidade com aviso de chuva ou tempestade do INMET em vigor entre 22h e 2h mostra somente o aviso, com tipo, nível e validade, e vem depois das demais, da menor para a maior severidade. Outros avisos, como onda de calor, vão na legenda. Sem resposta do INMET, o vídeo não é gerado.
- O som é sintetizado pelo próprio código. Em `reel.py`, as partículas ilustram a direção do vento; não são um campo simulado.

### Hospedagens

O cadastro fica em `clientes.toml`, que é público e aceita somente três campos:

```toml
[[cliente]]
slug = "pousada-exemplo"
nome = "Pousada Exemplo"
ativo = true
```

Com `ativo = false`, a página deixa de existir na atualização seguinte. Demonstração: [Pousada Exemplo](https://diasvinicius99.github.io/shoregust/p/pousada-exemplo/).

### Configuração no GitHub

| Nome | Tipo | Conteúdo |
|---|---|---|
| `CONTATO` | variável | e-mail do `User-Agent` e dos commits diários |
| `PUBLICAR` | variável | `sim` ativa a publicação no Instagram |
| `IG_USER_ID` | variável | ID numérico da conta profissional do Instagram |
| `IG_TOKEN` | secret | token de usuário do sistema (Unified Login), com `instagram_basic` e `instagram_content_publish` |

Uma data já registrada em `publicados.json`, ou presente nas legendas recentes da conta, não é publicada de novo.

### Token

A publicação usa `graph.facebook.com` com o [Unified Login](https://developers.facebook.com/documentation/instagram-platform/content-publishing) da Meta. O token de usuário do sistema, na configuração padrão, não expira.

`renovar_token.py` e o timer `shoregust-token` servem apenas a tokens do login antigo (`graph.instagram.com`), que vencem em 60 dias. Mantenha o timer desativado com o token atual.

`card_reserva.py`, com o timer `shoregust-card` (18h40), é o plano B: se o card do dia seguinte não estiver no repositório, gera e envia. Não publica no Instagram nem atualiza as páginas. Ensaio: `python3 card_reserva.py --simular`.

### Testes

```bash
python3 -m unittest discover -s tests -v
```

### Dados

Previsão: [MET Norway](https://api.met.no/), licença [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), com adaptações.

Imagens de satélite: NOAA/GOES-19 (GeoColor, NOAA/NESDIS/STAR), em domínio público. O uso não implica endosso da NOAA.

Contorno da ilha e do continente: [GSHHG](https://www.soest.hawaii.edu/pwessel/gshhg/) 2.3.7, resolução total, licença LGPL. Wessel, P. e Smith, W. H. F. (1996), A global, self-consistent, hierarchical, high-resolution shoreline database, *J. Geophys. Res.*, 101(B4), 8741-8743.

Posições das praias no mapa: © colaboradores do [OpenStreetMap](https://www.openstreetmap.org/copyright), ODbL.

### Autor

Vinícius José Dias.

### Licença

Código distribuído sob a licença MIT. Copyright © 2026 Vinícius José Dias. Ver [`LICENSE`](LICENSE).

## English

Daily wind forecast for the beaches of Florianópolis, Brazil: a card for Instagram [@shoregust](https://www.instagram.com/shoregust/) and one page for each registered guesthouse. Commands, options and messages are in Portuguese.

### How it works

Every day at 18:17 Brasília time, GitHub Actions:

1. downloads the MET Norway forecast for the next day;
2. builds the card (1080x1350 JPEG) and its caption, and stores both in `cards/`;
3. builds the pages of the active guesthouses and publishes them on GitHub Pages, at `/p/SLUG/`;
4. publishes the card on Instagram, only if the `PUBLICAR` variable is `sim`; without it, performs a dry run.

GitHub Actions schedules are approximate: runs may be delayed.

### Method

Wind origin is the vector mean from 8:00 to 19:00. For each of the 19 beaches, the angle between the wind origin and the azimuth the beach faces is computed:

| Angle | Class |
|---|---|
| 120° or more | sheltered (offshore wind) |
| between 60° and 120° | cross-shore |
| 60° or less | exposed (onshore wind) |

The card lists the 4 beaches with the largest angle and the 3 with the smallest. Any of them that is cross-shore is marked as such.

Limitations:

- a single forecast point (27.58° S, 48.54° W) represents the whole island;
- hills, valleys and buildings are not considered;
- wind is the mean wind; the source used does not include gusts;
- shelter from the wind does not imply calm sea, absence of currents or water fit for bathing;
- the azimuth of Pântano do Sul is approximate.

### Severe weather and failures

With hourly mean wind of 45 km/h or more, or 50 mm of rain or more in the day, no card is built, an issue is opened and the pages show a warning pointing to Civil Defense. As the source has no gusts, the wind limit assumes an approximate gust factor of 1.4: 45 km/h of mean wind corresponds to gusts of about 63 km/h.

If the update fails, the pages switch to "forecast unavailable". The same happens if the workflow itself does not run: each page compares the forecast date with the current day in Brasília and hides expired data.

This project does not issue official warnings. In severe weather, check [Civil Defense](https://defesacivil.sc.gov.br/) and INMET.

### Requirements

- Python 3.11 or later;
- `python3-pil` and `fonts-inter`, for the card;
- `python3-qrcode`, for the poster;
- GitHub CLI (`gh`), only to refresh tokens from the old login.

### Local use

```bash
python3 card.py --contato EMAIL                      # card and caption for tomorrow
python3 paginas.py                                   # pages in site/
python3 qr.py SLUG --destino FOLDER                  # A5 poster with QR code
python3 publicar.py --dia YYYY-MM-DD --imagem URL    # dry run
```

The contact is required by MET Norway and is sent in the `User-Agent` header.

### Reels

Vertical videos (1080x1920, 30 fps, up to 3.5 MB), written to `reels/` with a JPG cover and a TXT caption. They require `python3-numpy`, `ffmpeg` and `fonts-inter`. Publishing is manual.

```bash
python3 satelite.py                 # clouds over southern Brazil, observed by GOES-19
CONTATO=EMAIL python3 virada.py     # New Year's Eve rain in 10 state capitals
python3 reel.py boia                # offshore wind and safety
```

- `satelite.py` shows only the real images of the last 9 h, each with its own time and with no forecast. The line "nuvens de oeste para leste" (clouds from west to east) describes the animation of 30 Dec 2026; check the motion before reusing it.
- `virada.py` adds up MET Norway rain from 22:00 to 02:00 and checks it against INMET for the night of 31 Dec: "seco" (dry), no rain in either source; "chuva fraca" (light rain), rain in both and less than 1 mm; "leva guarda-chuva" (take an umbrella), rain in both and 1 mm or more; "pode pingar" (it may drizzle), the sources disagree. Each city shows the millimetres and the wettest hour or, with no rain, the temperature at midnight. The order runs from driest to wettest, by millimetres and, in a tie, by INMET. A city under an INMET rain or storm warning between 22:00 and 02:00 shows only the warning, with its type, level and validity, and comes after the others, from lowest to highest severity. Other warnings, such as heat waves, go in the caption. If INMET does not respond, no video is generated.
- The sound is synthesized by the code itself. In `reel.py`, the particles illustrate wind direction; they are not a simulated field.

### Guesthouses

The list lives in `clientes.toml`, which is public and accepts only three fields: `slug`, `nome` (name) and `ativo` (active). With `ativo = false`, the page is gone after the next update. Demo: [Pousada Exemplo](https://diasvinicius99.github.io/shoregust/p/pousada-exemplo/).

### GitHub settings

| Name | Type | Content |
|---|---|---|
| `CONTATO` | variable | e-mail used in the `User-Agent` and in the daily commits |
| `PUBLICAR` | variable | `sim` enables publishing on Instagram |
| `IG_USER_ID` | variable | numeric ID of the Instagram professional account |
| `IG_TOKEN` | secret | system user token (Unified Login), with `instagram_basic` and `instagram_content_publish` |

A date already recorded in `publicados.json`, or found in the account's recent captions, is not published again.

### Token

Publishing uses `graph.facebook.com` with Meta's [Unified Login](https://developers.facebook.com/documentation/instagram-platform/content-publishing). The system user token does not expire in the default configuration.

`renovar_token.py` and the `shoregust-token` timer only serve tokens from the old login (`graph.instagram.com`), which expire in 60 days. Keep the timer disabled with the current token.

`card_reserva.py`, with the `shoregust-card` timer (18:40), is the fallback: if the next day's card is not in the repository, it generates and pushes it. It does not post to Instagram or update the pages. Dry run: `python3 card_reserva.py --simular`.

### Tests

```bash
python3 -m unittest discover -s tests -v
```

### Data

Forecast: [MET Norway](https://api.met.no/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) license, adapted.

Satellite imagery: NOAA/GOES-19 (GeoColor, NOAA/NESDIS/STAR), public domain. Use does not imply endorsement by NOAA.

Island and mainland outline: [GSHHG](https://www.soest.hawaii.edu/pwessel/gshhg/) 2.3.7, full resolution, LGPL license. Wessel, P. and Smith, W. H. F. (1996), A global, self-consistent, hierarchical, high-resolution shoreline database, *J. Geophys. Res.*, 101(B4), 8741-8743.

Beach positions on the map: © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors, ODbL.

### Author

Vinícius José Dias.

### License

Code released under the MIT license. Copyright © 2026 Vinícius José Dias. See [`LICENSE`](LICENSE).
