import html
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .apiyi_models import DEFAULT_ASPECT_RATIO
from .config import default_config_path, load_config, save_config


class ClosingThreadingHTTPServer(ThreadingHTTPServer):
    def shutdown(self):
        super().shutdown()
        self.server_close()


def start_config_ui_server(config_path=None, port=8765, open_browser=True):
    config_path = Path(config_path or default_config_path())

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self._send(_render(load_config(config_path)))

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            form = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8"))
            current = load_config(config_path)
            updated = _config_from_form(form)
            for k, v in updated.items():
                current[k] = v
            save_config(current, config_path)
            self._send(_render(load_config(config_path), "Saved."))

        def log_message(self, *_):
            return

        def _send(self, body):
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ClosingThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    if open_browser:
        webbrowser.open(url)
    return server, thread, url


def _value(config, dotted):
    current = config
    for part in dotted.split("."):
        current = current.get(part, {})
    return current if not isinstance(current, dict) else ""


def _render(config, message=""):
    rows = "".join(_input(config, name) for name in _FIELD_NAMES)
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Generate Art Assets</title>
<style>body{{font:14px system-ui;margin:32px;max-width:760px}}label{{display:block;margin:12px 0 4px}}input{{width:100%;padding:8px}}button{{margin-top:18px;padding:10px 16px}}</style></head>
<body><h1>Generate Art Assets</h1><p>{html.escape(message)}</p><form method="post">{rows}<button>Save config</button></form></body></html>"""


def _input(config, name):
    value = _value(config, name)
    if isinstance(value, list):
        value = ",".join(value)
    input_type = "password" if _is_secret_field(name) else "text"
    return f'<label>{html.escape(name)}</label><input type="{input_type}" name="{html.escape(name)}" value="{html.escape(str(value))}">'


def _config_from_form(form):
    return {
        "apiyi": {
            "api_key": _first(form, "apiyi.api_key"),
            "base_url": _first(form, "apiyi.base_url"),
            "image_model": _first(form, "apiyi.image_model"),
            "aspect_ratio": _first(form, "apiyi.aspect_ratio") or DEFAULT_ASPECT_RATIO,
        },
        "koukoutu": {
            "api_key": _first(form, "koukoutu.api_key"),
            "background_model": _first(form, "koukoutu.background_model"),
        },
        "meshy": {
            "api_key": _first(form, "meshy.api_key"),
            "base_url": _first(form, "meshy.base_url"),
            "ai_model": _first(form, "meshy.ai_model"),
            "target_formats": [part.strip() for part in _first(form, "meshy.target_formats").split(",") if part.strip()],
        },
        "three_d": {"provider": _first(form, "three_d.provider") or "hunyuan3d"},
        "hunyuan3d": {
            "secret_id": _first(form, "hunyuan3d.secret_id"),
            "secret_key": _first(form, "hunyuan3d.secret_key"),
            "region": _first(form, "hunyuan3d.region") or "ap-guangzhou",
            "endpoint": _first(form, "hunyuan3d.endpoint") or "ai3d.tencentcloudapi.com",
            "generation_mode": _first(form, "hunyuan3d.generation_mode") or "pro",
            "model": _first(form, "hunyuan3d.model") or "3.1",
            "target_formats": [part.strip() for part in _first(form, "hunyuan3d.target_formats").split(",") if part.strip()],
            "enable_pbr": _bool(_first(form, "hunyuan3d.enable_pbr")),
            "face_count": _int(_first(form, "hunyuan3d.face_count"), 100000),
            "generate_type": _first(form, "hunyuan3d.generate_type") or "Normal",
        },
        "output": {"default_dir": _first(form, "output.default_dir")},
    }


def _first(form, key):
    return form.get(key, [""])[0]


def _bool(value):
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(value, default):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _is_secret_field(name):
    lowered = name.lower()
    return "secret" in lowered or "api_key" in lowered or lowered.endswith(".key") or "token" in lowered


_FIELD_NAMES = [
    "apiyi.api_key",
    "apiyi.base_url",
    "apiyi.image_model",
    "apiyi.aspect_ratio",
    "koukoutu.api_key",
    "koukoutu.background_model",
    "meshy.api_key",
    "meshy.base_url",
    "meshy.ai_model",
    "meshy.target_formats",
    "three_d.provider",
    "hunyuan3d.secret_id",
    "hunyuan3d.secret_key",
    "hunyuan3d.region",
    "hunyuan3d.endpoint",
    "hunyuan3d.generation_mode",
    "hunyuan3d.model",
    "hunyuan3d.target_formats",
    "hunyuan3d.enable_pbr",
    "hunyuan3d.face_count",
    "hunyuan3d.generate_type",
    "output.default_dir",
]
