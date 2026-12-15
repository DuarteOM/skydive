# Pesquisa (Fase 1)

Resumo do que foi pesquisado antes de escrever código, com fontes.
Verificado em dezembro de 2026.

## API da OpenAI

1. A **Responses API** (`POST /v1/responses`) é a API principal atual
   para gerar texto; Chat Completions continua suportada, mas a
   documentação recomenda Responses.
   — https://developers.openai.com/api/docs
2. O modelo mais barato da linha atual é o **`gpt-6-luna`**:
   0,10 USD/1M tokens de entrada, 0,50 USD/1M de saída, contexto de
   1,05M tokens; pensado para tarefas focadas de alto volume.
   — https://developers.openai.com/api/docs/models/gpt-6-luna
   — https://developers.openai.com/api/docs/pricing
3. O `gpt-4o-mini` (0,15/0,60 USD) está **deprecated** com shutdown
   marcado para 14-01-2027 — construir algo novo sobre ele seria um
   erro; o Luna é o substituto indicado e ainda é mais barato.
4. Rate limits são por organização/projeto e por modelo (RPM/TPM);
   o nível Build dá ao Luna 5000 RPM / 2M TPM — ordens de magnitude
   acima de 1 chamada por salto. Mesmo assim tratamos 429 com queda
   para o instrutor local, sem retries que custem dinheiro.
   — https://developers.openai.com/api/docs/guides/rate-limits
5. A chave lê-se da variável de ambiente `OPENAI_API_KEY`; nunca deve
   ir no código nem no browser. Daí o desenho: browser → servidor
   local → OpenAI.
6. `max_output_tokens` limita custo e latência da resposta (usamos
   220 — chega para 3–5 frases de debriefing).

## Física real da queda livre

7. Velocidade terminal de barriga ≈53–56 m/s (**190–200 km/h**),
   atingida em ~10–12 s; resulta de arrasto = peso,
   `vt = √(2·m·g/(ρ·CdA))`, com arrasto ∝ v².
   — https://www.videophysics.com/skydiver-freefall
   — https://world-of-physics.com/blog/physics-of-skydiving-terminal-velocity-and-air-resistance/
8. A posição do corpo manda: cabeça para baixo reduz drasticamente o
   CdA e passa dos **300 km/h**; tracking/wingsuit fazem o contrário
   (menos descida, mais avanço). A densidade do ar cai com a altitude,
   por isso a vt é maior lá em cima.
9. A abertura não é instantânea: pilot chute → deployment bag →
   inflação do velame em **2–4 s** (slider a estagiar a inflação);
   sem isso o choque seria de 15–30 g. Sob velame ram-air a descida
   fica ≈5 m/s com avanço ≈10 m/s e controlo por toggles (flare).
   — https://www.edgepedia.org/parachuting
10. Altitudes de referência (USPA): abertura mínima do contentor
    3000 ft (≈915 m) para alunos/licença A e 2500 ft (≈760 m) para
    B/C/D; altitude de decisão ≥2500 ft (alunos/A); **AAD dispara o
    reserva ≈750 ft (225 m)** se a descida ainda for rápida
    (CYPRES Expert ≈225 m a >35 m/s). Saídas típicas: 3000–4500 m.
    — https://www.uspa.org/sim/4

## Jogos/simuladores existentes — boas práticas e erros

- **JumperSim** (Three.js/TypeScript): física em queda livre e sob
  velame, vento por camadas, playback — mostra que o valor está no
  modelo de voo e no feedback, não nos gráficos.
  — https://github.com/plaidroni/JumperSim
- **Terminal Velocity** (browser, Canvas 2D, ~4000 linhas TS):
  simulação a **120 ticks/s fixos**, arrasto por posição, densidade
  do ar, vento/turbulência, condições por salto com semente — e o
  servidor repete a simulação em vez de confiar no cliente. Adotámos
  o passo fixo de 120 Hz e a desconfiança do cliente (validação no
  servidor).
  — https://30products30days.com/u/thatmichaelguy/day-11/
- **Spare Altitude** (browser): glide ratio ≈3:1, travar compra tempo
  mas perde alcance, vento em camadas, flare obrigatório — e o autor
  documenta um erro clássico: a regra de aterragem anunciada era
  fisicamente impossível de cumprir. Lição: testar que os objetivos
  do jogo são alcançáveis com a física implementada (temos um teste
  de «salto bom» que aterra no alvo com >700 pontos).
  — https://launchwaygames.com/spare-altitude
- Erros comuns a evitar: inflação instantânea do velame (choque
  absurdo), velocidade terminal fixa independente da altitude/posição,
  confiar nas estatísticas enviadas pelo cliente, chamar um LLM por
  frame (custo/latência) e pôr a chave da API no frontend.

## Decisões que saíram da pesquisa

- Stack mínima: Python stdlib (servidor + física testada) + HTML/CSS/JS
  sem build. Zero dependências, zero `pip install`.
- IA só no debriefing final (1 chamada/salto, modelo mais barato,
  fallback local determinístico). Avisos de segurança em tempo real
  são regras locais — um LLM não deve decidir aberturas.
- Saída a 2500 m (salto mais curto que os 4000 m típicos) e tempo ×3
  sob velame longe do chão, para uma ronda durar ~1–2 minutos sem
  falsear a física por segundo simulado.
