"""Servidor do jogo: ficheiros estáticos + endpoint do instrutor.

Só biblioteca padrão. A chave da OpenAI vive neste processo (variável de
ambiente), nunca é enviada para o browser: o browser manda apenas as
estatísticas do salto para POST /api/debrief e recebe o texto.

Uso:  python -m skydive.server [--port 8000] [--host 127.0.0.1]
"""

from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .instructor import Instructor, load_dotenv

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MAX_BODY_BYTES = 16 * 1024

# Lista branca de ficheiros servidos: sem isto, um pedido a /../.env
# poderia expor segredos. Nunca servir por caminho arbitrário.
_STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}


def make_handler(instructor: Instructor) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "Skydive/1.0"
        timeout = 15  # segundos; fecha ligações penduradas

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            pass  # silencioso: nada de logs com dados do jogador

        def _send(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'",
            )
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: dict) -> None:
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/api/health":
                self._send_json(200, {"ok": True, "ai_enabled": instructor.ai_enabled})
                return
            entry = _STATIC.get(path)
            if entry is None:
                self._send_json(404, {"error": "não encontrado"})
                return
            filename, content_type = entry
            file_path = WEB_DIR / filename
            if not file_path.is_file():
                self._send_json(500, {"error": "ficheiro do jogo em falta"})
                return
            self._send(200, file_path.read_bytes(), content_type)

        def do_POST(self) -> None:
            if self.path.split("?", 1)[0] != "/api/debrief":
                self._send_json(404, {"error": "não encontrado"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length <= 0 or length > MAX_BODY_BYTES:
                self._send_json(413, {"error": "corpo do pedido inválido ou demasiado grande"})
                return
            try:
                raw_stats = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, {"error": "JSON inválido"})
                return
            try:
                result = instructor.debrief(raw_stats)
            except ValueError as error:
                self._send_json(400, {"error": str(error)})
                return
            self._send_json(
                200,
                {"text": result.text, "source": result.source, "warning": result.warning},
            )

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Servidor do jogo Skydive")
    parser.add_argument("--host", default="127.0.0.1", help="endereço (omissão: só local)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    load_dotenv()
    instructor = Instructor()
    server = ThreadingHTTPServer((args.host, args.port), make_handler(instructor))
    mode = "IA ligada" if instructor.ai_enabled else "instrutor local (sem OPENAI_API_KEY)"
    print(f"Skydive em http://{args.host}:{args.port} — {mode}. Ctrl+C para parar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nA parar.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
