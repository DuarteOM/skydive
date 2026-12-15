# 🪂 Skydive

Simulador/jogo de paraquedismo no browser, com física calibrada pela
realidade e um **instrutor de rádio por IA** (API da OpenAI) que faz o
debriefing no fim de cada salto.

Saltas dos 2500 m, controlas a posição do corpo em queda livre
(barriga ≈200 km/h, cabeça para baixo >300 km/h, tracking), abres o
velame na janela ideal (700–1100 m), voas para o alvo com vento
aleatório e fazes o flare na aterragem. Se te esqueceres de abrir, o
AAD dispara o reserva aos 225 m — e o instrutor vai ter uma conversa
contigo sobre isso.

> ⚠️ É um jogo/simulador. Não é formação de paraquedismo nem substitui
> instrução real.

**▶ Jogar já no browser/telemóvel:** https://duarteom.github.io/skydive/
(versão GitHub Pages, com instrutor local; o debriefing por IA precisa
de correr o servidor local, abaixo.)

## Como jogar

Requisitos: Python 3.11+ (só biblioteca padrão — **zero dependências**)
e um browser moderno.

```bash
git clone https://github.com/DuarteOM/skydive.git
cd skydive
python -m skydive.server
# abre http://127.0.0.1:8000
```

| Tecla | Ação |
|---|---|
| `Espaço` | Saltar / abrir o paraquedas |
| `1` / `2` / `3` | Barriga / cabeça para baixo / tracking |
| `A` `D` ou `←` `→` | Rumo |
| `S` ou `↓` | Travar / flare (sob velame, mesmo antes do toque) |
| `P` | Pausa |
| `R` | Novo salto |

Também há botões táteis para telemóvel/tablet. Sob velame acima dos
120 m o tempo acelera ×3 (ritmo de jogo) e volta a ×1 para aterrar.

## Instrutor por IA (opcional)

Sem chave, o jogo funciona com um instrutor local baseado em regras.
Com chave, o debriefing final é gerado pela OpenAI:

```bash
cp .env.example .env   # e preenche OPENAI_API_KEY
python -m skydive.server
```

- **Uma chamada por salto**, só no fim — nunca por frame. A física e os
  avisos de segurança são locais e determinísticos; um LLM não decide
  se abres o paraquedas.
- Endpoint: Responses API (`POST https://api.openai.com/v1/responses`).
- Modelo por omissão: `gpt-6-luna` (o mais barato da linha atual:
  0,10 USD/1M tokens de entrada, 0,50 USD/1M de saída). Um debriefing
  custa frações de cêntimo. Muda com `OPENAI_MODEL` no `.env`.
- A chave vive **só no servidor** (variável de ambiente), nunca chega
  ao browser. Timeout, rate limit (429), erro 5xx ou resposta vazia
  caem automaticamente para o instrutor local — o jogo nunca bloqueia.
- Cooldown anti-spam: no máximo 1 chamada paga a cada 4 segundos.

## Física

Modelo em `skydive/physics.py` (a referência testada; `web/app.js`
replica as mesmas constantes e equações a 120 Hz):

- Gravidade 9,81 m/s²; arrasto quadrático `F = ½·ρ·CdA·v·|v|` com
  densidade do ar a cair exponencialmente com a altitude.
- Velocidade terminal de barriga ≈55 m/s (≈200 km/h); cabeça para
  baixo >85 m/s (>300 km/h); tracking cai mais devagar e avança.
- Abertura em ~3 s (inflação progressiva, como um slider real):
  choque de abertura ≈2 g em vez de dezenas de g instantâneos.
- Sob velame ram-air: descida ≈5 m/s, avanço ≈10,5 m/s; o flare
  reduz a descida para ≈2,4 m/s no toque.
- AAD aos 225 m (≈750 ft) se ainda desceres a mais de 35 m/s.

A pesquisa por trás destes números (fontes incluídas) está em
[`docs/RESEARCH.md`](docs/RESEARCH.md).

## Estrutura

```
skydive/
├── skydive/
│   ├── physics.py      # modelo físico (referência testada)
│   ├── instructor.py   # debriefing OpenAI + instrutor local + .env
│   └── server.py       # servidor stdlib: estáticos + /api/debrief
├── web/                # jogo (HTML/CSS/JS, sem build nem dependências)
├── tests/              # 53 testes (unittest, sem rede)
├── docs/RESEARCH.md    # pesquisa e fontes
└── .github/workflows/tests.yml
```

## Testes

```bash
python -m unittest discover -s tests -t . -v
```

Cobrem: velocidade terminal por posição, abertura (cedo/tarde/AAD/
choque/flare), casos extremos (altitude 0, input inválido, dt
inválido), integração OpenAI com falhas simuladas (timeout, 429, 5xx,
401, resposta vazia/ilegível, sem chave) e o servidor HTTP (incl.
bloqueio de path traversal e corpos demasiado grandes). Os mesmos
testes correm no GitHub Actions a cada push.

## Segurança

- Chave da API só por variável de ambiente / `.env` (ignorado pelo git).
- O servidor serve uma lista branca de 3 ficheiros — `/.env` e
  `/../.env` dão 404 (testado).
- Estatísticas do browser são validadas e limitadas no servidor; o
  campo de texto livre tem lista branca (sem prompt injection).
- A resposta da IA é inserida com `textContent`, nunca `innerHTML`.
- Servidor ligado a `127.0.0.1` por omissão. Se o expuseres à rede
  (`--host 0.0.0.0`), quem lhe aceder pode gastar a tua quota da
  OpenAI (o cooldown limita, mas não elimina, esse risco).

## Licença

MIT — ver [LICENSE](LICENSE).
