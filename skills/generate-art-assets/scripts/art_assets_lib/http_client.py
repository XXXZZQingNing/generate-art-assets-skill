import json
import mimetypes
import uuid
import urllib.parse
import urllib.request


class HttpClient:
    def request_json(self, method, url, headers=None, payload=None, timeout=120):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req_headers = {"Content-Type": "application/json", **(headers or {})}
        request = urllib.request.Request(url, data=body, method=method, headers=req_headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            data = json.loads(raw) if raw.strip() else {}
            return data, dict(response.headers)

    def request_form(self, method, url, headers=None, fields=None, files=None, timeout=120):
        body, content_type = _encode_form(fields or {}, files or {})
        req_headers = {"Content-Type": content_type, **(headers or {})}
        request = urllib.request.Request(url, data=body, method=method, headers=req_headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
            return data, dict(response.headers)

    def download(self, url, timeout=120):
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.read()


def _encode_form(fields, files):
    if not files:
        return urllib.parse.urlencode(fields).encode("utf-8"), "application/x-www-form-urlencoded"
    boundary = f"----generate-art-assets-{uuid.uuid4().hex}"
    parts = []
    for key, value in fields.items():
        parts.extend([f"--{boundary}", f'Content-Disposition: form-data; name="{key}"', "", str(value)])
    for key, path in files.items():
        data = path.read_bytes()
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        parts.extend(
            [
                f"--{boundary}",
                f'Content-Disposition: form-data; name="{key}"; filename="{path.name}"',
                f"Content-Type: {mime}",
                "",
                data,
            ]
        )
    body = bytearray()
    for part in parts:
        body.extend(part if isinstance(part, bytes) else part.encode("utf-8"))
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))
    return bytes(body), f"multipart/form-data; boundary={boundary}"

