"""Física do salto: queda livre, abertura do paraquedas e voo sob velame.

Modelo (unidades SI, velocidade vertical positiva para baixo):

- Gravidade constante g = 9,81 m/s².
- Resistência do ar quadrática: F = ½·ρ·CdA·v·|v|, com densidade do ar
  a diminuir exponencialmente com a altitude, ρ(h) = 1,225·e^(−h/8500).
  É isto que produz a velocidade terminal: quando o arrasto iguala o
  peso, a aceleração anula-se (posição de barriga ≈ 55 m/s ≈ 200 km/h;
  cabeça para baixo, com CdA muito menor, passa dos 300 km/h).
- Abertura: o velame não infla instantaneamente. Durante ~3 s o fator
  de inflação sobe de 0 a 1 (smoothstep) e a aerodinâmica transita da
  queda livre para o voo sob velame (descida ≈ 5 m/s, avanço ≈ 10,5 m/s,
  como um velame ram-air real). Isto limita o choque de abertura a
  poucos g, como nos sistemas reais com slider.
- AAD (dispositivo de ativação automática): se aos 225 m (≈750 ft)
  ainda desceres a mais de 35 m/s sem velame, o reserva abre sozinho.

Este módulo é a referência testada do jogo; `web/app.js` replica as
mesmas constantes e equações para correr a 120 Hz no browser.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum

G = 9.81  # m/s²
RHO_SEA_LEVEL = 1.225  # kg/m³
SCALE_HEIGHT_M = 8500.0  # altura de escala da densidade do ar
DEPLOY_SECONDS = 3.0  # tempo de inflação do velame
CANOPY_SINK_MS = 5.0  # descida típica sob velame
CANOPY_FORWARD_MS = 10.5  # avanço típico sob velame
AAD_ALTITUDE_M = 225.0  # ≈750 ft
AAD_MIN_SPEED_MS = 35.0
IDEAL_DEPLOY_MIN_M = 700.0
IDEAL_DEPLOY_MAX_M = 1100.0
EARLY_DEPLOY_M = 2000.0  # acima disto: abertura demasiado cedo
LATE_DEPLOY_M = 600.0  # abaixo disto: abertura perigosamente tarde
MAX_STEP_S = 1.0 / 240.0  # subpasso máximo de integração (estabilidade)


class BodyPosition(Enum):
    """Posições do corpo em queda livre e o seu CdA efetivo (m²)."""

    BELLY = 0.55  # barriga para a terra: vt ≈ 55 m/s à altitude típica
    HEAD_DOWN = 0.22  # cabeça para baixo: vt > 80 m/s
    TRACKING = 0.75  # tracking: cai mais devagar e avança na horizontal

    @property
    def cd_area(self) -> float:
        return self.value


def air_density(altitude_m: float) -> float:
    """Densidade do ar (kg/m³) à altitude dada; nunca negativa."""
    return RHO_SEA_LEVEL * math.exp(-max(0.0, altitude_m) / SCALE_HEIGHT_M)


def terminal_velocity(mass_kg: float, cd_area: float, altitude_m: float = 0.0) -> float:
    """vt = √(2·m·g / (ρ·CdA)) — velocidade a que arrasto = peso."""
    if mass_kg <= 0 or cd_area <= 0:
        raise ValueError("massa e CdA têm de ser positivos")
    return math.sqrt(2.0 * mass_kg * G / (air_density(altitude_m) * cd_area))


@dataclass(frozen=True)
class JumpConfig:
    """Parâmetros de um salto. Validados na criação."""

    exit_altitude_m: float = 2500.0
    mass_kg: float = 85.0  # paraquedista + equipamento
    wind_ms: float = 0.0  # vento horizontal (+ = a favor do alvo)
    target_x_m: float = 250.0

    def __post_init__(self) -> None:
        if not 0.0 <= self.exit_altitude_m <= 12000.0:
            raise ValueError("altitude de saída fora do intervalo [0, 12000] m")
        if not 30.0 <= self.mass_kg <= 200.0:
            raise ValueError("massa fora do intervalo [30, 200] kg")
        if not -20.0 <= self.wind_ms <= 20.0:
            raise ValueError("vento fora do intervalo [-20, 20] m/s")


@dataclass(frozen=True)
class Control:
    """Comandos do jogador num passo de simulação."""

    position: BodyPosition = BodyPosition.BELLY
    steer: float = 0.0  # -1 (esquerda) .. +1 (direita)
    deploy: bool = False
    brake: float = 0.0  # 0..1, travões/flare sob velame

    def __post_init__(self) -> None:
        if not isinstance(self.position, BodyPosition):
            raise ValueError("posição do corpo inválida")
        if not -1.0 <= self.steer <= 1.0:
            raise ValueError("steer fora do intervalo [-1, 1]")
        if not 0.0 <= self.brake <= 1.0:
            raise ValueError("brake fora do intervalo [0, 1]")


@dataclass
class Skydiver:
    """Estado de um salto. Avança com `step(dt, control)`."""

    config: JumpConfig = field(default_factory=JumpConfig)
    altitude_m: float = field(init=False)
    x_m: float = 0.0
    vertical_speed_ms: float = 0.0  # positivo = a descer
    horizontal_speed_ms: float = 0.0
    time_s: float = 0.0
    heading: float = 1.0  # direção do velame: +1 direita, -1 esquerda
    deploy_altitude_m: float | None = None
    inflation: float = 0.0  # 0 = fechado, 1 = velame totalmente aberto
    aad_fired: bool = False
    max_speed_ms: float = 0.0
    max_opening_g: float = 0.0
    landed: bool = field(init=False)
    landing_vertical_ms: float | None = None

    def __post_init__(self) -> None:
        self.altitude_m = self.config.exit_altitude_m
        self.landed = self.altitude_m <= 0.0
        if self.landed:
            self.landing_vertical_ms = 0.0

    # -- propriedades derivadas -------------------------------------------
    @property
    def under_canopy(self) -> bool:
        return self.deploy_altitude_m is not None

    @property
    def deployed_early(self) -> bool:
        return self.deploy_altitude_m is not None and self.deploy_altitude_m > EARLY_DEPLOY_M

    @property
    def deployed_late(self) -> bool:
        return self.deploy_altitude_m is not None and self.deploy_altitude_m < LATE_DEPLOY_M

    @property
    def distance_to_target_m(self) -> float:
        return abs(self.x_m - self.config.target_x_m)

    # -- ações -------------------------------------------------------------
    def deploy(self) -> bool:
        """Inicia a abertura. Devolve False se já aberto ou já no chão."""
        if self.landed or self.under_canopy or self.altitude_m <= 0.0:
            return False
        self.deploy_altitude_m = self.altitude_m
        return True

    def step(self, dt: float, control: Control | None = None) -> None:
        """Avança a simulação `dt` segundos (subdividido para estabilidade)."""
        if not math.isfinite(dt) or dt <= 0.0 or dt > 1.0:
            raise ValueError("dt tem de estar em (0, 1] segundos")
        if self.landed:
            return
        control = control or Control()
        remaining = dt
        while remaining > 0.0 and not self.landed:
            h = min(MAX_STEP_S, remaining)
            self._substep(h, control)
            remaining -= h

    def _substep(self, dt: float, control: Control) -> None:
        if control.deploy:
            self.deploy()
        if (
            not self.under_canopy
            and self.altitude_m <= AAD_ALTITUDE_M
            and self.vertical_speed_ms > AAD_MIN_SPEED_MS
        ):
            self.aad_fired = True
            self.deploy()

        if control.steer != 0.0:
            self.heading = 1.0 if control.steer > 0 else -1.0

        # Inflação do velame (smoothstep ao longo de DEPLOY_SECONDS).
        if self.under_canopy and self.inflation < 1.0:
            raw = min(1.0, self.inflation + dt / DEPLOY_SECONDS)
            self.inflation = raw  # guardamos o progresso linear…
        f = self.inflation * self.inflation * (3.0 - 2.0 * self.inflation)  # …e suavizamos

        rho = air_density(self.altitude_m)
        v = self.vertical_speed_ms

        # Aceleração vertical em queda livre: gravidade − arrasto.
        drag_accel = 0.5 * rho * control.position.cd_area * v * abs(v) / self.config.mass_kg
        freefall_accel = G - drag_accel

        # Sob velame: aproximação exponencial à descida/avanço típicos.
        # O flare (brake) reduz a descida no momento da aterragem.
        sink_target = CANOPY_SINK_MS - 2.6 * control.brake
        canopy_accel = (sink_target - v) / 0.9
        accel = (1.0 - f) * freefall_accel + f * canopy_accel

        if self.under_canopy and self.inflation < 1.0:
            # Choque de abertura: desaceleração líquida em g.
            self.max_opening_g = max(self.max_opening_g, max(0.0, -accel) / G)

        self.vertical_speed_ms = max(0.0, v + accel * dt)

        # Horizontal: em queda livre o corpo deriva com o vento e o
        # jogador empurra lateralmente; sob velame voa na direção do rumo.
        if self.under_canopy:
            forward = CANOPY_FORWARD_MS - 5.5 * control.brake
            vx_target = self.heading * forward * f + self.config.wind_ms
            self.horizontal_speed_ms += (vx_target - self.horizontal_speed_ms) * min(1.0, dt / 1.2)
        else:
            tracking_push = 12.0 if control.position is BodyPosition.TRACKING else 0.0
            vx_target = self.config.wind_ms + control.steer * 8.0 + tracking_push * self.heading
            self.horizontal_speed_ms += (vx_target - self.horizontal_speed_ms) * min(1.0, dt / 2.5)

        self.altitude_m -= self.vertical_speed_ms * dt
        self.x_m += self.horizontal_speed_ms * dt
        self.time_s += dt
        self.max_speed_ms = max(self.max_speed_ms, self.vertical_speed_ms)

        if self.altitude_m <= 0.0:
            self.altitude_m = 0.0
            self.landed = True
            self.landing_vertical_ms = self.vertical_speed_ms

    # -- resultado ---------------------------------------------------------
    def outcome(self) -> str:
        """Veredito da aterragem (só faz sentido depois de aterrar)."""
        if not self.landed:
            return "a voar"
        v = self.landing_vertical_ms or 0.0
        if not self.under_canopy or v > 12.0:
            return "impacto fatal"
        if v > 8.0:
            return "aterragem dura — lesões prováveis"
        if v > 6.0:
            return "aterragem pesada"
        if self.distance_to_target_m <= 10.0:
            return "aterragem perfeita no alvo"
        return "aterragem segura"

    def score(self) -> int:
        """Pontuação 0–1000: precisão, suavidade e altitude de abertura."""
        if not self.landed or self.outcome() == "impacto fatal":
            return 0
        points = 1000.0
        points -= min(500.0, self.distance_to_target_m * 2.0)
        v = self.landing_vertical_ms or 0.0
        points -= max(0.0, (v - 2.5)) * 60.0
        if self.deploy_altitude_m is not None:
            if self.deploy_altitude_m < IDEAL_DEPLOY_MIN_M:
                points -= (IDEAL_DEPLOY_MIN_M - self.deploy_altitude_m) * 0.4
            elif self.deploy_altitude_m > IDEAL_DEPLOY_MAX_M:
                points -= (self.deploy_altitude_m - IDEAL_DEPLOY_MAX_M) * 0.15
        if self.aad_fired:
            points -= 300.0
        return max(0, round(points))

    def stats(self) -> dict:
        """Resumo do salto para o instrutor (IA ou local)."""
        return {
            "exit_altitude_m": round(self.config.exit_altitude_m),
            "deploy_altitude_m": (
                round(self.deploy_altitude_m) if self.deploy_altitude_m is not None else None
            ),
            "max_speed_kmh": round(self.max_speed_ms * 3.6),
            "opening_g": round(self.max_opening_g, 1),
            "landing_vertical_ms": (
                round(self.landing_vertical_ms, 1) if self.landing_vertical_ms is not None else None
            ),
            "distance_to_target_m": round(self.distance_to_target_m),
            "aad_fired": self.aad_fired,
            "deployed_early": self.deployed_early,
            "deployed_late": self.deployed_late,
            "duration_s": round(self.time_s),
            "outcome": self.outcome(),
            "score": self.score(),
        }
