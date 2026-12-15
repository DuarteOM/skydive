"""Instrutor de rádio: debriefing do salto via API da OpenAI.

Decisões de desenho (custo, latência, segurança):

- A IA é chamada **uma única vez por salto**, no fim, para o debriefing.
  Nunca por frame: a física e os avisos em tempo real são locais e
  determinísticos (um LLM não deve decidir se abres o paraquedas).
- Modelo por omissão: `gpt-6-luna`, o mais barato da linha atual
  (0,10 USD / 1M tokens de entrada, 0,50 USD / 1M de saída — página de
  preços da OpenAI, dez. 2026). Um debriefing custa frações de cêntimo.
  Muda com a variável de ambiente OPENAI_MODEL.
- Endpoint: Responses API (`POST /v1/responses`), a API principal atual
  da OpenAI, via `urllib` da biblioteca padrão — zero dependências.
- A chave vem só de OPENAI_API_KEY (ambiente ou ficheiro .env local,
  nunca do código nem do browser). Sem chave, o jogo funciona na mesma
  com o instrutor local baseado em regras.
- Qualquer falha (timeout, 429 rate limit, 5xx, resposta vazia ou
  inválida) cai para o instrutor local. O jogo nunca fica à espera da IA.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_TIMEOUT_S = 12.0
MAX_OUTPUT_TOKENS = 220

INSTRUCTIONS = (
    "És um instrutor de paraquedismo experiente a fazer o debriefing de um "
    "salto num simulador. Responde em português de Portugal, em 3 a 5 frases "
    "curtas, com tom direto e encorajador. Comenta a altitude de abertura, a "
    "velocidade máxima, a aterragem e a distância ao alvo usando os números "
    "dados. Dá um conselho concreto para o próximo salto. Não inventes "
    "números que não estejam nos dados."
)

# Limites sãos para validar estatísticas vindas do browser (não confiar no cliente).
_NUMERIC_LIMITS = {
    "exit_altitude_m": (0, 12000),
    "deploy_altitude_m": (0, 12000),
    "max_speed_kmh": (0, 600),
    "opening_g": (0, 30),
    "landing_vertical_ms": (0, 80),
    "distance_to_target_m": (0, 100000),
    "duration_s": (0, 3600),
    "score": (0, 1000),
}
_BOOL_FIELDS = ("aad_fired", "deployed_early", "deployed_late")
_KNOWN_OUTCOMES = {
    "a voar",
    "impacto fatal",
    "aterragem dura — lesões prováveis",
    "aterragem pesada",
    "aterragem perfeita no alvo",
    "aterragem segura",
}


def validate_stats(raw: object) -> dict:
    """Valida e limita as estatísticas recebidas; levanta ValueError se inválidas."""
    if not isinstance(raw, dict):
        raise ValueError("estatísticas têm de ser um objeto JSON")
    stats: dict = {}
    for field_name, (low, high) in _NUMERIC_LIMITS.items():
        value = raw.get(field_name)
        if value is None:
            if field_name in ("deploy_altitude_m", "landing_vertical_ms"):
                stats[field_name] = None
                continue
            raise ValueError(f"campo em falta: {field_name}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"campo não numérico: {field_name}")
        stats[field_name] = max(low, min(high, value))
    for field_name in _BOOL_FIELDS:
        stats[field_name] = bool(raw.get(field_name, False))
    # Lista branca: o texto livre do cliente nunca entra no prompt da IA
    # (evita prompt injection através do campo outcome).
    outcome = raw.get("outcome", "")
    stats["outcome"] = outcome if outcome in _KNOWN_OUTCOMES else ""
    return stats


def local_debrief(stats: dict) -> str:
    """Instrutor local (regras): funciona sem chave, sem rede, sem custo."""
    parts: list[str] = []
    deploy = stats.get("deploy_altitude_m")
    if stats.get("aad_fired"):
        parts.append(
            "O AAD teve de abrir o reserva por ti — isso é o último recurso, "
            "não um plano. Abre o principal bem acima dos 700 m."
        )
    elif deploy is None:
        parts.append("Nunca abriste o paraquedas. Sem velame, não há segunda oportunidade.")
    elif stats.get("deployed_late"):
        parts.append(
            f"Abriste aos {deploy:.0f} m, perigosamente tarde. "
            "Aponta para abrir entre os 700 e os 1100 m."
        )
    elif stats.get("deployed_early"):
        parts.append(
            f"Abriste aos {deploy:.0f} m, muito cedo: ficaste à deriva no vento "
            "e perdeste precisão. Espera até perto dos 900 m."
        )
    else:
        parts.append(f"Boa altitude de abertura: {deploy:.0f} m, dentro da janela ideal.")

    landing = stats.get("landing_vertical_ms")
    distance = stats.get("distance_to_target_m", 0)
    if landing is not None and landing <= 3.5:
        parts.append(f"Aterragem suave a {landing:.1f} m/s — o flare foi bem cronometrado.")
    elif landing is not None and landing <= 6.0:
        parts.append(
            f"Aterraste a {landing:.1f} m/s. Faz o flare (travar) mesmo antes do toque "
            "para pousar mais devagar."
        )
    elif landing is not None:
        parts.append(f"Impacto a {landing:.1f} m/s — demasiado rápido. Trava antes de tocar.")

    if distance <= 10:
        parts.append(f"E caíste a {distance:.0f} m do alvo. Excelente precisão!")
    elif distance <= 60:
        parts.append(f"Ficaste a {distance:.0f} m do alvo; ajusta o rumo mais cedo sob velame.")
    else:
        parts.append(
            f"Ficaste a {distance:.0f} m do alvo. Sob velame, voa para o alvo "
            "desde a abertura e corrige o vento."
        )
    parts.append(f"Pontuação: {stats.get('score', 0)}/1000. Bora para o próximo salto?")
    return " ".join(parts)


@dataclass(frozen=True)
class Debrief:
    text: str
    source: str  # "openai" ou "local"
    warning: str | None = None  # motivo da queda para local, se houve


# Transporte injetável para testes: recebe (url, headers, body_bytes, timeout)
# e devolve (status_http, body_bytes). Levanta OSError/TimeoutError em falha de rede.
Transport = Callable[[str, dict, bytes, float], tuple[int, bytes]]


def _urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:  # 4xx/5xx ainda trazem corpo útil
        return error.code, error.read()


def _extract_text(payload: object) -> str:
    """Extrai o texto de uma resposta da Responses API (vários formatos)."""
    if not isinstance(payload, dict):
        return ""
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    texts: list[str] = []
    for item in payload.get("output", []) or []:
        if not isinstance(item, dict):
            continue
        for content in item.get("content", []) or []:
            if isinstance(content, dict) and content.get("type") == "output_text":
                text = content.get("text")
                if isinstance(text, str):
                    texts.append(text)
    return "".join(texts).strip()


class Instructor:
    """Debriefing via OpenAI com queda graciosa para o instrutor local."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        transport: Transport | None = None,
    ) -> None:
        self.api_key = (api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")).strip()
        self.model = (model or os.environ.get("OPENAI_MODEL") or DEFAULT_MODEL).strip()
        self.timeout_s = timeout_s
        self.transport = transport or _urllib_transport
        self._last_ai_call = 0.0
        self.cooldown_s = 4.0  # no máximo 1 chamada paga a cada 4 s

    @property
    def ai_enabled(self) -> bool:
        return bool(self.api_key)

    def debrief(self, raw_stats: object) -> Debrief:
        stats = validate_stats(raw_stats)
        if not self.ai_enabled:
            return Debrief(local_debrief(stats), "local", "sem OPENAI_API_KEY")
        now = time.monotonic()
        if now - self._last_ai_call < self.cooldown_s:
            return Debrief(local_debrief(stats), "local", "cooldown anti-spam")
        self._last_ai_call = now
        try:
            text = self._call_openai(stats)
        except _InstructorFailure as failure:
            return Debrief(local_debrief(stats), "local", str(failure))
        if not text:
            return Debrief(local_debrief(stats), "local", "resposta da OpenAI vazia")
        return Debrief(text, "openai")

    def _call_openai(self, stats: dict) -> str:
        body = json.dumps(
            {
                "model": self.model,
                "instructions": INSTRUCTIONS,
                "input": "Dados do salto (JSON): " + json.dumps(stats, ensure_ascii=False),
                "max_output_tokens": MAX_OUTPUT_TOKENS,
            }
        ).encode("utf-8")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            status, raw = self.transport(OPENAI_RESPONSES_URL, headers, body, self.timeout_s)
        except TimeoutError:
            raise _InstructorFailure("timeout ao chamar a OpenAI") from None
        except OSError:
            raise _InstructorFailure("falha de rede ao chamar a OpenAI") from None

        if status == 429:
            raise _InstructorFailure("rate limit da OpenAI (429)")
        if status >= 500:
            raise _InstructorFailure(f"erro do servidor da OpenAI ({status})")
        if status != 200:
            raise _InstructorFailure(f"a OpenAI recusou o pedido ({status})")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise _InstructorFailure("resposta da OpenAI ilegível") from None
        return _extract_text(payload)


class _InstructorFailure(Exception):
    """Falha recuperável da chamada à IA (cai para o instrutor local)."""


def load_dotenv(path: str | Path = ".env") -> None:
    """Lê um .env simples (CHAVE=valor) sem sobrescrever o ambiente.

    Implementação mínima de propósito: sem dependências, sem execução de
    código, ignora comentários e linhas inválidas.
    """
    env_path = Path(path)
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value
