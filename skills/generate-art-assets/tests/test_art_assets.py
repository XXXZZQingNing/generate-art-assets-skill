import base64
import contextlib
import importlib.util
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "art_assets.py"
SPEC = importlib.util.spec_from_file_location("art_assets", SCRIPT_PATH)
art_assets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(art_assets)
from art_assets_lib import runner as art_runner
from art_assets_lib import cli as art_cli
from art_assets_lib import three_d as three_d_router
from art_assets_lib.hunyuan3d import build_signed_headers


class FakeHttp:
    def __init__(self):
        self.calls = []
        self.json_queue = []
        self.downloads = {}
        self.http_errors = []
        self.seen_headers = []

    def request_json(self, method, url, headers=None, payload=None, timeout=120):
        self.calls.append(("json", method, url, payload))
        self.seen_headers.append(headers or {})
        if self.http_errors:
            raise self.http_errors.pop(0)
        if not self.json_queue:
            raise AssertionError("No queued JSON response")
        return self.json_queue.pop(0), {"x-request-id": "req-123"}

    def request_form(self, method, url, headers=None, fields=None, files=None, timeout=120):
        self.calls.append(("form", method, url, fields, files))
        if not self.json_queue:
            raise AssertionError("No queued form response")
        return self.json_queue.pop(0), {"x-request-id": "req-123"}

    def download(self, url, timeout=120):
        self.calls.append(("download", "GET", url, None))
        return self.downloads[url]


class ArtAssetsTests(unittest.TestCase):
    def test_config_roundtrip_merges_defaults_and_redacts_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / "config.json"
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "apiyi-secret"
            config["koukoutu"]["api_key"] = "koukoutu-secret"
            config["meshy"]["api_key"] = "meshy-secret"
            config["hunyuan3d"]["secret_id"] = "hunyuan-id"
            config["hunyuan3d"]["secret_key"] = "hunyuan-secret"
            config["output"]["default_dir"] = str(Path(temp) / "generated")

            art_assets.save_config(config, config_path)
            loaded = art_assets.load_config(config_path)

            self.assertEqual(loaded["apiyi"]["image_model"], "gpt-image-2.5-flare")
            self.assertEqual(loaded["apiyi"]["aspect_ratio"], "3:4")
            self.assertEqual(loaded["three_d"]["provider"], "hunyuan3d")
            self.assertEqual(loaded["hunyuan3d"]["region"], "ap-guangzhou")
            self.assertEqual(loaded["hunyuan3d"]["target_formats"], ["glb", "fbx"])
            self.assertEqual(loaded["meshy"]["target_formats"], ["fbx", "glb"])
            self.assertEqual(loaded["apiyi"]["api_key"], "apiyi-secret")

            redacted = art_assets.redact_secrets(loaded)
            self.assertEqual(redacted["apiyi"]["api_key"], "***")
            self.assertEqual(redacted["koukoutu"]["api_key"], "***")
            self.assertEqual(redacted["meshy"]["api_key"], "***")
            self.assertEqual(redacted["hunyuan3d"]["secret_id"], "***")
            self.assertEqual(redacted["hunyuan3d"]["secret_key"], "***")

    def test_hunyuan3d_signing_headers_are_stable(self):
        api = art_assets.default_config()["hunyuan3d"]
        api["secret_id"] = "AKIDEXAMPLE"
        api["secret_key"] = "SECRETEXAMPLE"
        headers = build_signed_headers(
            api,
            "SubmitHunyuanTo3DProJob",
            {"Prompt": "Stylized coin"},
            timestamp=1700000000,
        )

        self.assertEqual(headers["Host"], "ai3d.tencentcloudapi.com")
        self.assertEqual(headers["X-TC-Action"], "SubmitHunyuanTo3DProJob")
        self.assertEqual(headers["X-TC-Version"], "2025-05-13")
        self.assertEqual(headers["X-TC-Region"], "ap-guangzhou")
        self.assertEqual(headers["X-TC-Timestamp"], "1700000000")
        self.assertIn("Credential=AKIDEXAMPLE/2023-11-14/ai3d/tc3_request", headers["Authorization"])
        self.assertIn("SignedHeaders=content-type;host;x-tc-action", headers["Authorization"])
        self.assertIn("Signature=", headers["Authorization"])

    def test_manifest_validation_accepts_supported_items_and_rejects_bad_data(self):
        manifest = {
            "items": [
                {
                    "id": "coin",
                    "type": "model-3d",
                    "prompt": "Stylized gold coin",
                    "target_path": "Assets/_Surf/Models/Coin.fbx",
                },
                {
                    "id": "logo",
                    "type": "ui-sprite",
                    "prompt": "Transparent game logo",
                    "target_path": "Assets/_Surf/UI/Sprites/Logo.png",
                },
            ]
        }

        items = art_assets.validate_manifest_data(manifest)
        self.assertEqual([item["id"] for item in items], ["coin", "logo"])

        with self.assertRaisesRegex(art_assets.ManifestError, "unsupported type"):
            art_assets.validate_manifest_data(
                {"items": [{"id": "bad", "type": "audio", "target_path": "x.wav"}]}
            )

        with self.assertRaisesRegex(art_assets.ManifestError, "missing required field"):
            art_assets.validate_manifest_data({"items": [{"type": "image"}]})

    def test_manifest_validation_allows_model_3d_image_url_without_prompt(self):
        items = art_assets.validate_manifest_data(
            {
                "items": [
                    {
                        "id": "image-model",
                        "type": "model-3d",
                        "target_path": "Models/ImageModel.glb",
                        "provider_options": {"image_url": "https://files.example/input.png"},
                    }
                ]
            }
        )

        self.assertEqual(items[0]["id"], "image-model")
        self.assertEqual(items[0]["provider_options"]["image_url"], "https://files.example/input.png")

    def test_generate_image_saves_base64_and_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "UI" / "Logo.png"
            fake = FakeHttp()
            fake.json_queue.append(
                {"data": [{"b64_json": base64.b64encode(b"PNGDATA").decode("ascii")}]}
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"

            record = art_assets.generate_image(
                prompt="A bold surf game logo",
                target_path=target,
                config=config,
                http=fake,
                provider_options={"model": "gpt-image-2"},
                metadata_dir=Path(temp),
            )

            self.assertEqual(target.read_bytes(), b"PNGDATA")
            self.assertEqual(record["provider"], "apiyi")
            self.assertEqual(record["model"], "gpt-image-2")
            metadata = (Path(temp) / "metadata.jsonl").read_text(encoding="utf-8")
            self.assertIn('"provider": "apiyi"', metadata)
            self.assertIn('"prompt_hash"', metadata)

    def test_generate_image_uses_agent_chosen_model_size_and_format(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "card.webp"
            fake = FakeHttp()
            fake.json_queue.append(
                {"data": [{"b64_json": base64.b64encode(b"WEBP").decode("ascii")}]}
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            config["apiyi"]["image_model"] = "configured-fallback"

            record = art_assets.generate_image(
                prompt="Wide event card",
                target_path=target,
                config=config,
                http=fake,
                size="1920x1080",
                provider_options={
                    "model": "gpt-image-2-vip",
                    "output_format": "webp",
                    "quality": "high",
                },
                metadata_dir=Path(temp),
            )

            payload = fake.calls[0][3]
            self.assertEqual(payload["model"], "gpt-image-2-vip")
            self.assertNotIn("size", payload)
            self.assertNotIn("output_format", payload)
            self.assertNotIn("n", payload)
            self.assertEqual(payload["response_format"], "b64_json")
            self.assertEqual(payload["quality"], "high")
            self.assertEqual(record["model"], "gpt-image-2-vip")

    def test_generate_image_routes_nano_banana_to_gemini_protocol(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "UI" / "Poster.png"
            fake = FakeHttp()
            fake.json_queue.append(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "ok"},
                                    {
                                        "inlineData": {
                                            "mimeType": "image/png",
                                            "data": base64.b64encode(b"NANO").decode("ascii"),
                                        }
                                    },
                                ]
                            }
                        }
                    ]
                }
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"

            record = art_assets.generate_image(
                prompt="Sunset surf poster with Chinese title",
                target_path=target,
                config=config,
                http=fake,
                size="1920x1080",
                provider_options={"model": "gemini-3-pro-image-preview"},
                metadata_dir=Path(temp),
            )

            kind, method, url, payload = fake.calls[0]
            self.assertEqual(kind, "json")
            self.assertIn("/v1beta/models/gemini-3-pro-image-preview:generateContent", url)
            self.assertEqual(payload["contents"][0]["parts"][0]["text"], "Sunset surf poster with Chinese title")
            self.assertEqual(payload["generationConfig"]["imageConfig"]["aspectRatio"], "16:9")
            self.assertEqual(payload["generationConfig"]["imageConfig"]["imageSize"], "2K")
            self.assertEqual(payload["generationConfig"]["responseModalities"], ["IMAGE"])
            self.assertEqual(fake.seen_headers[0]["x-goog-api-key"], "secret")
            self.assertEqual(fake.seen_headers[0]["Authorization"], "Bearer secret")
            self.assertEqual(target.read_bytes(), b"NANO")
            self.assertEqual(record["model"], "gemini-3-pro-image-preview")

    def test_generate_image_gemini_size_options_override_defaults(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "icon.png"
            fake = FakeHttp()
            fake.json_queue.append(
                {
                    "candidates": [
                        {"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": base64.b64encode(b"IMG").decode("ascii")}}]}}
                    ]
                }
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"

            art_assets.generate_image(
                prompt="Square app icon",
                target_path=target,
                config=config,
                http=fake,
                provider_options={
                    "model": "gemini-2.5-flash-image",
                    "image_size": "4K",
                    "aspect_ratio": "1:1",
                },
                metadata_dir=Path(temp),
            )

            payload = fake.calls[0][3]
            image_config = payload["generationConfig"]["imageConfig"]
            self.assertNotIn("imageSize", image_config)
            self.assertEqual(image_config["aspectRatio"], "1:1")

    def test_generate_image_rejects_illegal_official_size_before_request(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeHttp()
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            with self.assertRaisesRegex(RuntimeError, "总像素"):
                art_assets.generate_image(
                    prompt="Ultra wide skinny banner",
                    target_path=Path(temp) / "banner.png",
                    config=config,
                    http=fake,
                    size="1024x512",
                    metadata_dir=Path(temp),
                )
            self.assertEqual(fake.calls, [])

            with self.assertRaisesRegex(RuntimeError, "16 的倍数"):
                art_assets.generate_image(
                    prompt="Tiny button",
                    target_path=Path(temp) / "button.png",
                    config=config,
                    http=fake,
                    size="520x90",
                    metadata_dir=Path(temp),
                )
            self.assertEqual(fake.calls, [])

    def test_remove_background_polls_and_downloads_result(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "cutout.png"
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"data": {"task_id": "cutout-task"}},
                    {"data": {"state": 0}},
                    {"data": {"state": 1, "result_file": "https://files.example/cutout.png"}},
                ]
            )
            fake.downloads["https://files.example/cutout.png"] = b"CUTOUT"
            config = art_assets.default_config()
            config["koukoutu"]["api_key"] = "secret"

            record = art_assets.remove_background(
                image_url="https://example.com/input.jpg",
                target_path=target,
                config=config,
                http=fake,
                poll_interval=0,
                timeout_seconds=5,
                metadata_dir=Path(temp),
            )

            self.assertEqual(target.read_bytes(), b"CUTOUT")
            self.assertEqual(record["task_id"], "cutout-task")
            self.assertEqual(record["provider"], "koukoutu")

    def test_meshy_generate_3d_downloads_requested_formats_and_raises_on_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Coin.fbx"
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"result": "mesh-task"},
                    {
                        "status": "SUCCEEDED",
                        "model_urls": {
                            "fbx": "https://files.example/coin.fbx",
                            "glb": "https://files.example/coin.glb",
                        },
                    },
                ]
            )
            fake.downloads["https://files.example/coin.fbx"] = b"FBX"
            fake.downloads["https://files.example/coin.glb"] = b"GLB"
            config = art_assets.default_config()
            config["meshy"]["api_key"] = "secret"

            record = art_assets.generate_3d(
                prompt="Stylized gold coin",
                target_path=target,
                config=config,
                http=fake,
                provider="meshy",
                refine=False,
                poll_interval=0,
                timeout_seconds=5,
                metadata_dir=Path(temp),
            )

            self.assertEqual(target.read_bytes(), b"FBX")
            self.assertEqual((Path(temp) / "Coin.glb").read_bytes(), b"GLB")
            self.assertEqual(record["task_id"], "mesh-task")

            failing = FakeHttp()
            failing.json_queue.extend(
                [
                    {"result": "bad-task"},
                    {"status": "FAILED", "task_error": {"message": "nope"}},
                ]
            )
            with self.assertRaisesRegex(RuntimeError, "nope"):
                art_assets.generate_3d(
                    prompt="Broken",
                    target_path=Path(temp) / "Broken.fbx",
                    config=config,
                    http=failing,
                    provider="meshy",
                    refine=False,
                    poll_interval=0,
                    timeout_seconds=5,
                    metadata_dir=Path(temp),
                )

    def test_meshy_generation_uses_agent_chosen_model_and_formats(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Hero.glb"
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"result": "mesh-task"},
                    {"status": "SUCCEEDED", "model_urls": {"glb": "https://files.example/hero.glb"}},
                ]
            )
            fake.downloads["https://files.example/hero.glb"] = b"GLB"
            config = art_assets.default_config()
            config["meshy"]["api_key"] = "secret"
            config["meshy"]["ai_model"] = "configured-fallback"
            config["meshy"]["target_formats"] = ["fbx"]

            record = art_assets.generate_3d(
                prompt="Hero prop for web",
                target_path=target,
                config=config,
                http=fake,
                provider="meshy",
                refine=False,
                poll_interval=0,
                timeout_seconds=5,
                provider_options={"ai_model": "meshy-6", "target_formats": ["glb"]},
                metadata_dir=Path(temp),
            )

            payload = fake.calls[0][3]
            self.assertEqual(payload["ai_model"], "meshy-6")
            self.assertEqual(payload["target_formats"], ["glb"])
            self.assertEqual(target.read_bytes(), b"GLB")
            self.assertEqual(record["model"], "meshy-6")

    def test_hunyuan_generate_3d_downloads_requested_formats_and_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "Hero.glb"
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"Response": {"JobId": "hunyuan-job", "RequestId": "submit-req"}},
                    {"Response": {"Status": "RUN", "RequestId": "poll-1"}},
                    {
                        "Response": {
                            "Status": "DONE",
                            "ResultFile3Ds": [
                                {"Type": "GLB", "Url": "https://files.example/hero.glb"},
                                {"Type": "FBX", "Url": "https://files.example/hero.fbx"},
                            ],
                            "RequestId": "poll-2",
                        }
                    },
                ]
            )
            fake.downloads["https://files.example/hero.glb"] = b"GLB"
            fake.downloads["https://files.example/hero.fbx"] = b"FBX"
            config = art_assets.default_config()
            config["hunyuan3d"]["secret_id"] = "sid"
            config["hunyuan3d"]["secret_key"] = "skey"

            record = art_assets.generate_3d(
                prompt="Stylized hero prop",
                target_path=target,
                config=config,
                http=fake,
                poll_interval=0,
                timeout_seconds=5,
                metadata_dir=Path(temp),
            )

            first_payload = fake.calls[0][3]
            self.assertEqual(first_payload["Prompt"], "Stylized hero prop")
            self.assertEqual(first_payload["Model"], "3.1")
            self.assertEqual(first_payload["ResultFormat"], "FBX")
            self.assertTrue(first_payload["EnablePBR"])
            self.assertEqual(target.read_bytes(), b"GLB")
            self.assertEqual((Path(temp) / "Hero.fbx").read_bytes(), b"FBX")
            self.assertEqual(record["provider"], "hunyuan3d")
            self.assertEqual(record["task_id"], "hunyuan-job")

    def test_hunyuan_generate_3d_raises_on_failed_task(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"Response": {"JobId": "bad-job"}},
                    {
                        "Response": {
                            "Status": "FAIL",
                            "ErrorCode": "InvalidParameter",
                            "ErrorMessage": "bad prompt",
                        }
                    },
                ]
            )
            config = art_assets.default_config()
            config["hunyuan3d"]["secret_id"] = "sid"
            config["hunyuan3d"]["secret_key"] = "skey"

            with self.assertRaisesRegex(RuntimeError, "InvalidParameter: bad prompt"):
                art_assets.generate_3d(
                    prompt="Broken",
                    target_path=Path(temp) / "Broken.glb",
                    config=config,
                    http=fake,
                    poll_interval=0,
                    timeout_seconds=5,
                    metadata_dir=Path(temp),
                )

    def test_config_ui_saves_and_reloads_plaintext_config(self):
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / "config.json"
            server, thread, url = art_assets.start_config_ui_server(
                config_path=config_path,
                port=0,
                open_browser=False,
            )
            try:
                page = urllib.request.urlopen(url, timeout=5).read().decode("utf-8")
                self.assertIn("gpt-image-2.5-flare", page)
                self.assertIn("apiyi.aspect_ratio", page)
                self.assertIn('value="3:4"', page)

                form = urllib.parse.urlencode(
                    {
                        "apiyi.api_key": "apiyi-secret",
                        "apiyi.base_url": "https://api.apiyi.com",
                        "apiyi.image_model": "gpt-image-2",
                        "apiyi.aspect_ratio": "16:9",
                        "koukoutu.api_key": "koukoutu-secret",
                        "koukoutu.background_model": "background-removal",
                        "meshy.api_key": "meshy-secret",
                        "meshy.base_url": "https://api.meshy.ai",
                        "meshy.ai_model": "latest",
                        "meshy.target_formats": "fbx,glb",
                        "three_d.provider": "hunyuan3d",
                        "hunyuan3d.secret_id": "hunyuan-id",
                        "hunyuan3d.secret_key": "hunyuan-secret",
                        "hunyuan3d.region": "ap-shanghai",
                        "hunyuan3d.endpoint": "ai3d.tencentcloudapi.com",
                        "hunyuan3d.generation_mode": "pro",
                        "hunyuan3d.model": "3.1",
                        "hunyuan3d.target_formats": "glb,fbx",
                        "hunyuan3d.enable_pbr": "true",
                        "hunyuan3d.face_count": "100000",
                        "hunyuan3d.generate_type": "Normal",
                        "output.default_dir": str(Path(temp) / "generated"),
                    }
                ).encode("utf-8")
                request = urllib.request.Request(url, data=form, method="POST")
                response = urllib.request.urlopen(request, timeout=5)
                self.assertEqual(response.status, 200)

                loaded = json.loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual(loaded["apiyi"]["api_key"], "apiyi-secret")
                self.assertEqual(loaded["apiyi"]["image_model"], "gpt-image-2")
                self.assertEqual(loaded["apiyi"]["aspect_ratio"], "16:9")
                self.assertEqual(loaded["meshy"]["target_formats"], ["fbx", "glb"])
                self.assertEqual(loaded["three_d"]["provider"], "hunyuan3d")
                self.assertEqual(loaded["hunyuan3d"]["secret_id"], "hunyuan-id")
                self.assertEqual(loaded["hunyuan3d"]["secret_key"], "hunyuan-secret")
                self.assertEqual(loaded["hunyuan3d"]["region"], "ap-shanghai")
                self.assertEqual(loaded["hunyuan3d"]["target_formats"], ["glb", "fbx"])
                self.assertTrue(loaded["hunyuan3d"]["enable_pbr"])
                self.assertEqual(loaded["hunyuan3d"]["face_count"], 100000)
                self.assertIn('name="hunyuan3d.secret_key"', page)
                self.assertIn('type="password"', page)
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_run_manifest_passes_agent_chosen_size_format_and_output_root(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            output_root = Path(temp) / "batch"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "hero-card",
                                "type": "image",
                                "prompt": "Hero card",
                                "target_path": "Web/cards/hero.webp",
                                "size": "1920x1080",
                                "format": "webp",
                                "provider_options": {"model": "gpt-image-2-vip"},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            captured = {}
            original = art_runner.generate_image

            def fake_generate_image(prompt, target_path, config, **kwargs):
                captured.update({"prompt": prompt, "target_path": Path(target_path), **kwargs})
                return {"output_paths": [str(target_path)]}

            art_runner.generate_image = fake_generate_image
            try:
                art_assets.run_manifest(manifest, art_assets.default_config(), output_root)
            finally:
                art_runner.generate_image = original

            self.assertEqual(captured["target_path"], output_root / "Web/cards/hero.webp")
            self.assertEqual(captured["size"], "1920x1080")
            self.assertEqual(captured["output_format"], "webp")
            self.assertEqual(captured["provider_options"]["model"], "gpt-image-2-vip")

    def test_run_manifest_runs_items_concurrently_and_preserves_manifest_order(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            output_root = Path(temp) / "batch"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "slow",
                                "type": "image",
                                "prompt": "slow",
                                "target_path": "UI/Slow.png",
                            },
                            {
                                "id": "fast",
                                "type": "image",
                                "prompt": "fast",
                                "target_path": "UI/Fast.png",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            barrier = threading.Barrier(2)
            original = art_runner.generate_image

            def fake_generate_image(prompt, target_path, config, **kwargs):
                barrier.wait(timeout=1)
                if prompt == "slow":
                    time.sleep(0.05)
                return {"prompt": prompt, "output_paths": [str(target_path)]}

            art_runner.generate_image = fake_generate_image
            try:
                records = art_assets.run_manifest(manifest, art_assets.default_config(), output_root)
            finally:
                art_runner.generate_image = original

            self.assertEqual([record["prompt"] for record in records], ["slow", "fast"])

    def test_run_manifest_max_workers_one_runs_items_sequentially(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {"id": "a", "type": "image", "prompt": "a", "target_path": "a.png"},
                            {"id": "b", "type": "image", "prompt": "b", "target_path": "b.png"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            calls = []
            original = art_runner.generate_image

            def fake_generate_image(prompt, target_path, config, **kwargs):
                calls.append(prompt)
                return {"prompt": prompt, "output_paths": [str(target_path)]}

            art_runner.generate_image = fake_generate_image
            try:
                records = art_assets.run_manifest(manifest, art_assets.default_config(), temp, max_workers=1)
            finally:
                art_runner.generate_image = original

            self.assertEqual(calls, ["a", "b"])
            self.assertEqual([record["prompt"] for record in records], ["a", "b"])

    def test_run_manifest_rejects_invalid_max_workers(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(json.dumps({"items": []}), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "max_workers"):
                art_assets.run_manifest(manifest, art_assets.default_config(), temp, max_workers=0)

    def test_run_manifest_cli_forwards_max_workers(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {"id": "icon", "type": "image", "prompt": "Coin", "target_path": "Coin.png"}
                        ]
                    }
                ),
                encoding="utf-8",
            )
            captured = {}
            original = art_cli.run_manifest

            def fake_run_manifest(path, config, output_root=None, max_workers=None):
                captured.update(
                    {
                        "path": Path(path),
                        "output_root": Path(output_root),
                        "max_workers": max_workers,
                    }
                )
                return [{"ok": True}]

            art_cli.run_manifest = fake_run_manifest
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    art_assets.main(
                        [
                            "run-manifest",
                            str(manifest),
                            "--output-root",
                            temp,
                            "--confirmed",
                            "--max-workers",
                            "2",
                        ]
                    )
            finally:
                art_cli.run_manifest = original

            self.assertEqual(captured["path"], manifest)
            self.assertEqual(captured["output_root"], Path(temp))
            self.assertEqual(captured["max_workers"], 2)

    def test_run_manifest_routes_3d_items_to_default_hunyuan_and_explicit_meshy(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            output_root = Path(temp) / "batch"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "hero",
                                "type": "model-3d",
                                "prompt": "Hero",
                                "target_path": "Models/Hero.glb",
                            },
                            {
                                "id": "coin",
                                "type": "model-3d",
                                "prompt": "Coin",
                                "target_path": "Models/Coin.glb",
                                "provider_options": {"provider": "meshy"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            captured = []
            original_hunyuan = three_d_router.hunyuan_generate_3d
            original_meshy = three_d_router.meshy_generate_3d

            def fake_hunyuan(prompt, target_path, config, **kwargs):
                captured.append(("hunyuan3d", prompt, Path(target_path), kwargs))
                return {"provider": "hunyuan3d", "output_paths": [str(target_path)]}

            def fake_meshy(prompt, target_path, config, **kwargs):
                captured.append(("meshy", prompt, Path(target_path), kwargs))
                return {"provider": "meshy", "output_paths": [str(target_path)]}

            three_d_router.hunyuan_generate_3d = fake_hunyuan
            three_d_router.meshy_generate_3d = fake_meshy
            try:
                art_assets.run_manifest(manifest, art_assets.default_config(), output_root)
            finally:
                three_d_router.hunyuan_generate_3d = original_hunyuan
                three_d_router.meshy_generate_3d = original_meshy

            self.assertEqual(captured[0][0], "hunyuan3d")
            self.assertEqual(captured[0][2], output_root / "Models" / "Hero.glb")
            self.assertEqual(captured[1][0], "meshy")

    def test_run_manifest_passes_animation_prompt_to_default_hunyuan(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            output_root = Path(temp) / "batch"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "walk",
                                "type": "animation",
                                "prompt": "A person walks forward",
                                "target_path": "Models/Walk.fbx",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            captured = {}
            original = three_d_router.hunyuan_animate

            def fake_animate(target_path, config, **kwargs):
                captured.update({"target_path": Path(target_path), **kwargs})
                return {"provider": "hunyuan3d", "output_paths": [str(target_path)]}

            three_d_router.hunyuan_animate = fake_animate
            try:
                art_assets.run_manifest(manifest, art_assets.default_config(), output_root)
            finally:
                three_d_router.hunyuan_animate = original

            self.assertEqual(captured["target_path"], output_root / "Models" / "Walk.fbx")
            self.assertEqual(captured["prompt"], "A person walks forward")

    def test_default_3d_routes_rig_animation_and_convert_to_hunyuan(self):
        with tempfile.TemporaryDirectory() as temp:
            captured = []
            originals = (
                three_d_router.hunyuan_rig,
                three_d_router.hunyuan_animate,
                three_d_router.hunyuan_convert,
            )

            def fake_rig(target_path, config, **kwargs):
                captured.append(("rig", Path(target_path), kwargs))
                return {"provider": "hunyuan3d"}

            def fake_animate(target_path, config, **kwargs):
                captured.append(("animate", Path(target_path), kwargs))
                return {"provider": "hunyuan3d"}

            def fake_convert(target_path, config, **kwargs):
                captured.append(("convert", Path(target_path), kwargs))
                return {"provider": "hunyuan3d"}

            three_d_router.hunyuan_rig = fake_rig
            three_d_router.hunyuan_animate = fake_animate
            three_d_router.hunyuan_convert = fake_convert
            try:
                config = art_assets.default_config()
                art_assets.rig(Path(temp) / "Rigged.fbx", config, model_url="https://files.example/hero.fbx")
                art_assets.animate(Path(temp) / "Walk.fbx", config, prompt="A person walks forward")
                art_assets.convert(Path(temp) / "Hero.fbx", config, model_url="https://files.example/hero.glb", target_formats=["fbx"])
            finally:
                three_d_router.hunyuan_rig, three_d_router.hunyuan_animate, three_d_router.hunyuan_convert = originals

            self.assertEqual([item[0] for item in captured], ["rig", "animate", "convert"])
            self.assertEqual(captured[0][2]["model_url"], "https://files.example/hero.fbx")
            self.assertEqual(captured[1][2]["prompt"], "A person walks forward")
            self.assertEqual(captured[2][2]["target_formats"], ["fbx"])

    def test_preview_manifest_lists_prompts_and_planned_models(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "logo",
                                "type": "ui-sprite",
                                "prompt": "Surf game logo",
                                "target_path": "UI/Logo.png",
                                "size": "1024x512",
                            },
                            {
                                "id": "btn",
                                "type": "ui-sprite",
                                "prompt": "Orange button",
                                "target_path": "UI/Btn.png",
                                "size": "520x90",
                                "provider_options": {"model": "gpt-image-2"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            self.assertEqual(preview["count"], 2)
            self.assertEqual(preview["items"][0]["prompt"], "Surf game logo")
            self.assertEqual(preview["items"][0]["planned"]["model"], "gpt-image-2.5-flare")
            self.assertEqual(preview["items"][0]["planned"]["protocol"], "openai-images")
            self.assertIn("总像素", preview["items"][0]["planned"]["size_error"])
            self.assertEqual(preview["items"][1]["planned"]["model"], "gpt-image-2")
            self.assertIn("16 的倍数", preview["items"][1]["planned"]["size_error"])

    def test_preview_manifest_shows_hunyuan3d_for_3d_items(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "hero",
                                "type": "model-3d",
                                "prompt": "Hero prop",
                                "target_path": "Models/Hero.glb",
                            },
                            {
                                "id": "walk",
                                "type": "animation",
                                "prompt": "A person walks forward",
                                "target_path": "Models/Walk.fbx",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import format_preview_text, preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            self.assertEqual(preview["items"][0]["planned"]["provider"], "hunyuan3d")
            self.assertEqual(preview["items"][0]["planned"]["model"], "pro-3.1")
            self.assertEqual(preview["items"][0]["planned"]["target_formats"], ["glb", "fbx"])
            self.assertEqual(preview["items"][1]["planned"]["protocol"], "hunyuan3d-animation")
            text = format_preview_text(preview)
            self.assertIn("hunyuan3d / pro-3.1 (hunyuan3d-pro)", text)
            self.assertIn("target_formats: ['glb', 'fbx']", text)

    def test_run_manifest_requires_confirmed_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "icon",
                                "type": "image",
                                "prompt": "Coin icon",
                                "target_path": "Coin.png",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit):
                art_assets.main(["run-manifest", str(manifest), "--output-root", temp])

    def test_default_flare_request_is_three_by_four_without_quality_or_n(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "card.png"
            fake = _queue_png(b"CARD")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"

            record = art_assets.generate_image(
                prompt="Painted character card",
                target_path=target,
                config=config,
                http=fake,
                metadata_dir=Path(temp),
            )

            payload = fake.calls[0][3]
            self.assertEqual(payload["model"], "gpt-image-2.5-flare")
            self.assertEqual(payload["size"], "1536x2048")
            self.assertEqual(payload["output_format"], "png")
            self.assertNotIn("quality", payload)
            self.assertNotIn("n", payload)
            self.assertNotIn("response_format", payload)
            self.assertEqual(record["model"], "gpt-image-2.5-flare")
            self.assertEqual(target.read_bytes(), b"CARD")

    def test_explicit_legal_size_overrides_default_ratio(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"WIDE")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            art_assets.generate_image(
                prompt="Menu background",
                target_path=Path(temp) / "menu.png",
                config=config,
                http=fake,
                size="2048x1152",
                metadata_dir=Path(temp),
            )
            self.assertEqual(fake.calls[0][3]["size"], "2048x1152")
            self.assertEqual(fake.calls[0][3]["model"], "gpt-image-2.5-flare")

    def test_aspect_ratio_maps_to_two_k_pixels(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"SQUARE")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            art_assets.generate_image(
                prompt="Square icon",
                target_path=Path(temp) / "icon.png",
                config=config,
                http=fake,
                provider_options={"aspect_ratio": "1:1"},
                metadata_dir=Path(temp),
            )
            self.assertEqual(fake.calls[0][3]["size"], "2048x2048")

    def test_flare_sends_xhigh_and_gpt_image_2_downgrades_it(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            flare = _queue_png(b"A")
            art_assets.generate_image(
                prompt="Detailed portrait",
                target_path=Path(temp) / "a.png",
                config=config,
                http=flare,
                quality="xhigh",
                metadata_dir=Path(temp),
            )
            self.assertEqual(flare.calls[0][3]["quality"], "xhigh")

            older = _queue_png(b"B")
            art_assets.generate_image(
                prompt="Detailed portrait",
                target_path=Path(temp) / "b.png",
                config=config,
                http=older,
                quality="xhigh",
                provider_options={"model": "gpt-image-2"},
                metadata_dir=Path(temp),
            )
            self.assertEqual(older.calls[0][3]["quality"], "high")
            self.assertEqual(older.calls[0][3]["model"], "gpt-image-2")

    def test_all_channel_prefixes_ratio_and_omits_size(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"ALL")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            art_assets.generate_image(
                prompt="A bold logo",
                target_path=Path(temp) / "logo.png",
                config=config,
                http=fake,
                provider_options={"model": "gpt-image-2.5-all"},
                metadata_dir=Path(temp),
            )
            payload = fake.calls[0][3]
            self.assertEqual(payload["model"], "gpt-image-2.5-all")
            self.assertTrue(payload["prompt"].startswith("3:4，"))
            self.assertEqual(payload["response_format"], "b64_json")
            self.assertNotIn("size", payload)
            self.assertNotIn("quality", payload)
            self.assertNotIn("n", payload)
            self.assertNotIn("output_format", payload)

    def test_vip_alias_rewrites_model_and_keeps_three_by_four_size(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"ALIAS")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            record = art_assets.generate_image(
                prompt="Portrait",
                target_path=Path(temp) / "portrait.png",
                config=config,
                http=fake,
                provider_options={"model": "gpt-image-2.5-vip"},
                metadata_dir=Path(temp),
            )
            payload = fake.calls[0][3]
            self.assertEqual(payload["model"], "gpt-image-2.5-sunburst-vip")
            self.assertEqual(payload["size"], "1536x2048")
            self.assertEqual(payload["response_format"], "b64_json")
            self.assertNotIn("output_format", payload)
            self.assertEqual(record["model"], "gpt-image-2.5-sunburst-vip")

    def test_fast_vip_429_retries_gpt_image_2_vip(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeHttp()
            fake.http_errors.append(_http_error(429, "Model service unavailable, choose another model"))
            fake.json_queue.append({"data": [{"b64_json": base64.b64encode(b"RETRY").decode("ascii")}]})
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            record = art_assets.generate_image(
                prompt="Portrait",
                target_path=Path(temp) / "portrait.png",
                config=config,
                http=fake,
                provider_options={"model": "gpt-image-2.5-flare-vip"},
                metadata_dir=Path(temp),
            )
            self.assertEqual(fake.calls[0][3]["model"], "gpt-image-2.5-flare-vip")
            self.assertEqual(fake.calls[1][3]["model"], "gpt-image-2-vip")
            self.assertEqual(fake.calls[1][3]["response_format"], "b64_json")
            self.assertEqual(record["model"], "gpt-image-2-vip")
            self.assertEqual((Path(temp) / "portrait.png").read_bytes(), b"RETRY")

    def test_quality_429_does_not_switch_models(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeHttp()
            fake.http_errors.append(_http_error(429, "quality is not supported"))
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            with self.assertRaisesRegex(RuntimeError, "画质参数不被该模型接受"):
                art_assets.generate_image(
                    prompt="Portrait",
                    target_path=Path(temp) / "portrait.png",
                    config=config,
                    http=fake,
                    quality="high",
                    provider_options={"model": "gpt-image-2.5-flare-vip"},
                    metadata_dir=Path(temp),
                )
            self.assertEqual(len(fake.calls), 1)

    def test_gemini_unsupported_ratio_falls_back_when_pixels_are_legal(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"FALLBACK")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            record = art_assets.generate_image(
                prompt="Wide banner",
                target_path=Path(temp) / "banner.png",
                config=config,
                http=fake,
                size="1280x640",
                provider_options={"model": "gemini-3-pro-image-preview"},
                metadata_dir=Path(temp),
            )
            kind, _method, url, payload = fake.calls[0]
            self.assertEqual(kind, "json")
            self.assertIn("/v1/images/generations", url)
            self.assertEqual(payload["model"], "gpt-image-2.5-flare")
            self.assertEqual(payload["size"], "1280x640")
            self.assertEqual(record["model"], "gpt-image-2.5-flare")

    def test_gemini_safety_is_retried_once(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"candidates": [{"finishReason": "IMAGE_SAFETY"}]},
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "inlineData": {
                                                "mimeType": "image/png",
                                                "data": base64.b64encode(b"SAFE").decode("ascii"),
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                ]
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            art_assets.generate_image(
                prompt="Portrait",
                target_path=Path(temp) / "safe.png",
                config=config,
                http=fake,
                provider_options={"model": "gemini-3-pro-image-preview"},
                metadata_dir=Path(temp),
            )
            self.assertEqual(len(fake.calls), 2)
            self.assertEqual((Path(temp) / "safe.png").read_bytes(), b"SAFE")

    def test_generic_models_keep_exact_size(self):
        with tempfile.TemporaryDirectory() as temp:
            fake = _queue_png(b"SEED")
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"
            art_assets.generate_image(
                prompt="Seedream banner",
                target_path=Path(temp) / "banner.png",
                config=config,
                http=fake,
                size="1024x512",
                provider_options={"model": "seedream-4-0-250828"},
                metadata_dir=Path(temp),
            )
            payload = fake.calls[0][3]
            self.assertEqual(payload["model"], "seedream-4-0-250828")
            self.assertEqual(payload["size"], "1024x512")
            self.assertEqual(payload["output_format"], "png")
            self.assertNotIn("response_format", payload)

    def test_preview_manifest_shows_default_three_by_four_size(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "card",
                                "type": "image",
                                "prompt": "Character card",
                                "target_path": "UI/Card.png",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import format_preview_text, preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            planned = preview["items"][0]["planned"]
            self.assertEqual(planned["model"], "gpt-image-2.5-flare")
            self.assertEqual(planned["size"], "1536x2048")
            self.assertEqual(planned["aspect_ratio"], "3:4")
            self.assertFalse(planned.get("size_error"))
            text = format_preview_text(preview)
            self.assertIn("gpt-image-2.5-flare", text)
            self.assertIn("1536x2048", text)

    def test_catalog_loads_four_categories_and_resolves_defaults_and_overrides(self):
        from art_assets_lib import catalog

        data = catalog.load_catalog()
        cat_ids = [c["id"] for c in catalog.categories(data)]
        self.assertEqual(cat_ids[:5], ["frontend-2d", "concept-art", "scene-3d", "model-3d", "skybox"])

        config = art_assets.default_config()
        resolved_2d = catalog.resolve(config, "frontend-2d", "image")
        self.assertEqual(resolved_2d["provider"], "runninghub")
        self.assertEqual(resolved_2d["model"], "rhart-image-g-2.5-official-token-flare-edit")

        resolved_gif = catalog.resolve(config, "frontend-2d", "gif")
        self.assertEqual(resolved_gif["provider"], "runninghub")
        self.assertEqual(resolved_gif["model"], "rhart-image-g-2.6-official-token-flare-edit")
        self.assertTrue(resolved_gif.get("gif"))

        resolved_concept = catalog.resolve(config, "concept-art", "image")
        self.assertEqual(resolved_concept["provider"], "fal")
        self.assertEqual(resolved_concept["model"], "fal-ai/nano-banana-2/edit")

        resolved_scene_3d = catalog.resolve(config, "scene-3d", "image_to_3d")
        self.assertEqual(resolved_scene_3d["provider"], "fal")
        self.assertEqual(resolved_scene_3d["model"], "fal-ai/hunyuan3d-v3/image-to-3d")

        # User switches frontend-2d.image to Volcengine Seedream 4.5 and scene-3d.image_to_3d to Tripo
        config["use_cases"]["frontend-2d"]["image"] = {
            "provider": "volcengine",
            "model": "doubao-seedream-4-5-251128",
        }
        config["use_cases"]["scene-3d"]["image_to_3d"] = {
            "provider": "tripo",
            "model": "v3.1-20260211",
        }
        self.assertEqual(catalog.resolve(config, "frontend-2d", "image")["provider"], "volcengine")
        self.assertEqual(catalog.resolve(config, "scene-3d", "image_to_3d")["provider"], "tripo")

        # Invalid selection raises
        config["use_cases"]["frontend-2d"]["image"] = {"provider": "fal", "model": "not-in-catalog"}
        with self.assertRaisesRegex(ValueError, "not a valid choice"):
            catalog.resolve(config, "frontend-2d", "image")

    def test_new_config_blocks_roundtrip_and_redact(self):
        with tempfile.TemporaryDirectory() as temp:
            config_path = Path(temp) / "config.json"
            config = art_assets.default_config()
            config["runninghub"]["api_key"] = "rh-secret"
            config["volcengine"]["api_key"] = "volc-secret"
            config["fal"]["api_key"] = "fal-secret"
            config["tripo"]["api_key"] = "tripo-secret"
            config["cutout"]["koukoutu"]["api_key"] = "kk-secret"
            config["cutout"]["picwish"]["api_key"] = "pw-secret"
            config["use_cases"]["frontend-2d"]["image"] = {
                "provider": "volcengine",
                "model": "doubao-seedream-5-0-pro-260628",
            }
            art_assets.save_config(config, config_path)
            loaded = art_assets.load_config(config_path)

            self.assertEqual(loaded["runninghub"]["api_key"], "rh-secret")
            self.assertEqual(loaded["volcengine"]["api_key"], "volc-secret")
            self.assertEqual(loaded["fal"]["api_key"], "fal-secret")
            self.assertEqual(loaded["tripo"]["api_key"], "tripo-secret")
            self.assertEqual(loaded["use_cases"]["frontend-2d"]["image"]["provider"], "volcengine")

            redacted = art_assets.redact_secrets(loaded)
            self.assertEqual(redacted["runninghub"]["api_key"], "***")
            self.assertEqual(redacted["volcengine"]["api_key"], "***")
            self.assertEqual(redacted["fal"]["api_key"], "***")
            self.assertEqual(redacted["tripo"]["api_key"], "***")
            self.assertEqual(redacted["cutout"]["koukoutu"]["api_key"], "***")
            self.assertEqual(redacted["cutout"]["picwish"]["api_key"], "***")

    def test_runninghub_image_25_and_26_gif_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["runninghub"]["api_key"] = "rh-key"

            # 1) Image 2.5 via use_case="frontend-2d"
            fake_img = FakeHttp()
            fake_img.json_queue.extend(
                [
                    {"code": 0, "taskId": "rh-task-1"},
                    {"code": 0, "status": "SUCCESS", "results": [{"url": "https://cdn.rh/out.png", "outputType": "png"}]},
                ]
            )
            fake_img.downloads["https://cdn.rh/out.png"] = b"RHPNG"
            target_img = Path(temp) / "ui.png"
            rec_img = art_assets.generate_image(
                prompt="Kiosk start button",
                target_path=target_img,
                config=config,
                http=fake_img,
                use_case="frontend-2d",
                step="image",
                size="2048x1152",
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_img["provider"], "runninghub")
            self.assertEqual(rec_img["model"], "rhart-image-g-2.5-official-token-flare-edit")
            self.assertEqual(target_img.read_bytes(), b"RHPNG")
            submit_url = fake_img.calls[0][2]
            submit_body = fake_img.calls[0][3]
            self.assertIn("/openapi/v2/rhart-image-g-2.5-official-token/flare/edit", submit_url)
            self.assertEqual(submit_body["aspectRatio"], "16:9")
            self.assertEqual(submit_body["resolution"], "2k")
            self.assertEqual(submit_body["outputFormat"], "png")

            # 2) Image 2.6 GIF
            fake_gif = FakeHttp()
            fake_gif.json_queue.extend(
                [
                    {"code": 0, "taskId": "rh-gif-1"},
                    {"code": 0, "status": "SUCCESS", "results": [{"url": "https://cdn.rh/anim.gif", "outputType": "gif"}]},
                ]
            )
            fake_gif.downloads["https://cdn.rh/anim.gif"] = b"GIF89aDATA"
            target_gif = Path(temp) / "rabbit.gif"
            rec_gif = art_assets.generate_gif(
                prompt="Bouncing rabbit sticker",
                target_path=target_gif,
                config=config,
                http=fake_gif,
                model="rhart-image-g-2.6-official-token-flare-edit",
                size="512x512",
                frame_count=9,
                frame_duration_ms=180,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_gif["provider"], "runninghub")
            self.assertEqual(target_gif.read_bytes(), b"GIF89aDATA")
            gif_body = fake_gif.calls[0][3]
            self.assertEqual(gif_body["outputFormat"], "gif")
            self.assertEqual(gif_body["size"], "512x512")
            self.assertEqual(gif_body["frameCount"], 9)
            self.assertEqual(gif_body["frameDurationMs"], 180)
            self.assertNotIn("aspectRatio", gif_body)
            self.assertNotIn("resolution", gif_body)

            # 3) Image 2.6 still image (same model, no gif frames)
            config["use_cases"]["frontend-2d"]["image"] = {
                "provider": "runninghub",
                "model": "rhart-image-g-2.6-official-token-flare-edit",
            }
            fake_still = FakeHttp()
            fake_still.json_queue.extend(
                [
                    {"code": 0, "taskId": "rh-26-still"},
                    {"code": 0, "status": "SUCCESS", "results": [{"url": "https://cdn.rh/still.png", "outputType": "png"}]},
                ]
            )
            fake_still.downloads["https://cdn.rh/still.png"] = b"RH26"
            target_still = Path(temp) / "still.png"
            rec_still = art_assets.generate_image(
                prompt="Kiosk poster",
                target_path=target_still,
                config=config,
                http=fake_still,
                use_case="frontend-2d",
                step="image",
                aspect_ratio="16:9",
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_still["model"], "rhart-image-g-2.6-official-token-flare-edit")
            still_body = fake_still.calls[0][3]
            self.assertIn("/openapi/v2/rhart-image-g-2.6-official-token/flare/edit", fake_still.calls[0][2])
            self.assertEqual(still_body["size"], "2048x1152")
            self.assertEqual(still_body["outputFormat"], "png")
            self.assertNotIn("aspectRatio", still_body)
            self.assertNotIn("resolution", still_body)
            self.assertNotIn("frameCount", still_body)

    def test_volcengine_seedream_generation_via_use_case(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["volcengine"]["api_key"] = "volc-key"
            config["use_cases"]["frontend-2d"]["image"] = {
                "provider": "volcengine",
                "model": "doubao-seedream-4-5-251128",
            }
            fake = FakeHttp()
            png_bytes = b"\x89PNG\r\n\x1a\nVOLC"
            fake.json_queue.append({"data": [{"b64_json": base64.b64encode(png_bytes).decode("ascii")}]})
            target = Path(temp) / "poster.png"
            rec = art_assets.generate_image(
                prompt="Festival poster",
                target_path=target,
                config=config,
                http=fake,
                use_case="frontend-2d",
                step="image",
                size="2K",
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec["provider"], "volcengine")
            self.assertEqual(rec["model"], "doubao-seedream-4-5-251128")
            self.assertEqual(target.read_bytes(), png_bytes)
            url = fake.calls[0][2]
            body = fake.calls[0][3]
            self.assertEqual(url, "https://ark.cn-beijing.volces.com/api/v3/images/generations")
            self.assertEqual(body["model"], "doubao-seedream-4-5-251128")
            self.assertEqual(body["response_format"], "b64_json")
            self.assertEqual(body["sequential_image_generation"], "disabled")
            self.assertFalse(body["watermark"])

    def test_fal_concept_image_and_image_to_3d(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"

            # Concept image via use_case="concept-art"
            fake_img = FakeHttp()
            fake_img.json_queue.extend(
                [
                    {
                        "request_id": "fal-req-1",
                        "status_url": "https://queue.fal.run/fal-ai/nano-banana-2/edit/requests/fal-req-1/status",
                        "response_url": "https://queue.fal.run/fal-ai/nano-banana-2/edit/requests/fal-req-1",
                    },
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/out/concept.png"}]},
                ]
            )
            fake_img.downloads["https://fal.media/out/concept.png"] = b"FALCONCEPT"
            target_img = Path(temp) / "concept.png"
            rec_img = art_assets.generate_image(
                prompt="Centered paper lantern on white background",
                target_path=target_img,
                config=config,
                http=fake_img,
                use_case="concept-art",
                aspect_ratio="1:1",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_img["provider"], "fal")
            self.assertEqual(rec_img["model"], "fal-ai/nano-banana-2/edit")
            self.assertEqual(target_img.read_bytes(), b"FALCONCEPT")
            self.assertEqual(fake_img.seen_headers[0]["Authorization"], "Key fal-key")

            # Image-to-3D via use_case="scene-3d"
            fake_3d = FakeHttp()
            fake_3d.json_queue.extend(
                [
                    {
                        "request_id": "fal-3d-1",
                        "status_url": "https://queue.fal.run/fal-ai/hunyuan3d-v3/image-to-3d/requests/fal-3d-1/status",
                        "response_url": "https://queue.fal.run/fal-ai/hunyuan3d-v3/image-to-3d/requests/fal-3d-1",
                    },
                    {"status": "COMPLETED"},
                    {"model_mesh": {"url": "https://fal.media/out/lantern.glb"}},
                ]
            )
            fake_3d.downloads["https://fal.media/out/lantern.glb"] = b"GLBMESH"
            entry = art_assets.load_config(Path(temp) / "nonexistent.json")
            entry["fal"]["api_key"] = "fal-key"
            target_3d = Path(temp) / "lantern.glb"
            rec_3d = art_assets.generate_3d(
                prompt="Paper lantern",
                target_path=target_3d,
                config=entry,
                http=fake_3d,
                provider="fal",
                model="fal-ai/hunyuan3d-v3/image-to-3d",
                image_file=str(target_img),
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_3d["provider"], "fal")
            self.assertEqual(target_3d.read_bytes(), b"GLBMESH")
            self.assertTrue(fake_3d.calls[0][3]["input_image_url"].startswith("data:image/png;base64,"))

    def test_tripo3d_text_and_image_to_model(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["tripo"]["api_key"] = "tripo-key"

            # Text-to-3D
            fake_txt = FakeHttp()
            fake_txt.json_queue.extend(
                [
                    {"code": 0, "data": {"task_id": "tripo-t1"}},
                    {"code": 0, "data": {"status": "success", "output": {"model_url": "https://cdn.tripo/rabbit.glb"}}},
                ]
            )
            fake_txt.downloads["https://cdn.tripo/rabbit.glb"] = b"TRIPOGLB"
            target_txt = Path(temp) / "rabbit.glb"
            rec_txt = art_assets.generate_3d(
                prompt="Cute jade rabbit",
                target_path=target_txt,
                config=config,
                http=fake_txt,
                provider="tripo",
                model="v3.1-20260211",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_txt["provider"], "tripo")
            self.assertEqual(target_txt.read_bytes(), b"TRIPOGLB")
            self.assertIn("/generation/text-to-model", fake_txt.calls[0][2])

            # Image-to-3D with local file upload
            src_img = Path(temp) / "ref.png"
            src_img.write_bytes(b"PNGDATA")
            fake_i2m = FakeHttp()
            fake_i2m.json_queue.extend(
                [
                    {"code": 0, "data": {"file_token": "file_tok_123"}},
                    {"code": 0, "data": {"task_id": "tripo-i1"}},
                    {"code": 0, "data": {"status": "success", "output": {"model_url": "https://cdn.tripo/prop.glb"}}},
                ]
            )
            fake_i2m.downloads["https://cdn.tripo/prop.glb"] = b"TRIPOPROP"
            target_i2m = Path(temp) / "prop.glb"
            rec_i2m = art_assets.generate_3d(
                prompt=None,
                target_path=target_i2m,
                config=config,
                http=fake_i2m,
                provider="tripo",
                model="v3.1-20260211",
                image_file=str(src_img),
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_i2m["provider"], "tripo")
            self.assertEqual(target_i2m.read_bytes(), b"TRIPOPROP")
            self.assertEqual(fake_i2m.calls[1][3]["input"], "file_tok_123")

            fake_post = FakeHttp()
            fake_post.json_queue.extend(
                [
                    {"code": 0, "data": {"task_id": "task_rig"}},
                    {"code": 0, "data": {"status": "success", "output": {"model_url": "https://cdn.tripo/rigged.glb"}}},
                    {"code": 0, "data": {"task_id": "task_anim"}},
                    {"code": 0, "data": {"status": "success", "output": {"model_url": "https://cdn.tripo/walk.glb"}}},
                    {"code": 0, "data": {"task_id": "task_conv"}},
                    {"code": 0, "data": {"status": "success", "output": {"model_url": "https://cdn.tripo/conv.fbx"}}},
                ]
            )
            fake_post.downloads["https://cdn.tripo/rigged.glb"] = b"RIG"
            fake_post.downloads["https://cdn.tripo/walk.glb"] = b"WALK"
            fake_post.downloads["https://cdn.tripo/conv.fbx"] = b"FBX"

            art_assets.rig(
                Path(temp) / "rigged.glb",
                config,
                http=fake_post,
                provider="tripo",
                model="v1.0-20240301",
                input_task_id="tripo-i1",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertIn("/animations/rig", fake_post.calls[0][2])
            self.assertEqual(fake_post.calls[0][3]["input"], "tripo-i1")
            self.assertEqual(fake_post.calls[0][3]["model"], "v1.0-20240301")

            art_assets.animate(
                Path(temp) / "walk.glb",
                config,
                http=fake_post,
                provider="tripo",
                rig_task_id="task_rig",
                prompt="walk",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertIn("/animations/retarget", fake_post.calls[3][2])
            self.assertEqual(fake_post.calls[3][3]["input"], "task_rig")
            self.assertEqual(fake_post.calls[3][3]["animation"], "preset:walk")

            art_assets.convert(
                Path(temp) / "conv.fbx",
                config,
                http=fake_post,
                provider="tripo",
                input_task_id="task_rig",
                target_formats=["fbx"],
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertIn("/models/convert", fake_post.calls[6][2])
            self.assertEqual(fake_post.calls[6][3]["format"], "FBX")

    def test_cutout_orchestrator_supports_runninghub_fal_and_picwish(self):
        with tempfile.TemporaryDirectory() as temp:
            src_img = Path(temp) / "in.png"
            src_img.write_bytes(b"INPUT")
            config = art_assets.default_config()
            config["runninghub"]["api_key"] = "rh-key"
            config["fal"]["api_key"] = "fal-key"
            config["cutout"]["picwish"]["api_key"] = "pw-key"

            # RunningHub cutout
            fake_rh = FakeHttp()
            fake_rh.json_queue.extend(
                [
                    {"code": 0, "data": {"fileName": "uploaded_in.png"}},
                    {"code": 0, "taskId": "rh-cut-1"},
                    {"code": 0, "status": "SUCCESS", "results": [{"url": "https://cdn.rh/cut.png", "outputType": "png"}]},
                ]
            )
            fake_rh.downloads["https://cdn.rh/cut.png"] = b"RHCUT"
            out_rh = Path(temp) / "cut_rh.png"
            rec_rh = art_assets.remove_background(
                out_rh,
                config,
                http=fake_rh,
                image_file=str(src_img),
                provider="runninghub",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_rh["provider"], "runninghub")
            self.assertEqual(out_rh.read_bytes(), b"RHCUT")

            # PicWish cutout
            fake_pw = FakeHttp()
            fake_pw.json_queue.append({"status": 200, "data": {"image": "https://cdn.pw/cut.png"}})
            fake_pw.downloads["https://cdn.pw/cut.png"] = b"PWCUT"
            out_pw = Path(temp) / "cut_pw.png"
            rec_pw = art_assets.remove_background(
                out_pw,
                config,
                http=fake_pw,
                image_file=str(src_img),
                provider="picwish",
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_pw["provider"], "picwish")
            self.assertEqual(out_pw.read_bytes(), b"PWCUT")

    def test_list_catalog_cli_and_manifest_use_case_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                art_assets.main(["list-catalog", "--category", "scene-3d"])
            listed = json.loads(buf.getvalue())
            self.assertEqual(len(listed["categories"]), 1)
            self.assertEqual(listed["categories"][0]["id"], "scene-3d")

            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "anim-sticker",
                                "type": "gif",
                                "use_case": "frontend-2d",
                                "step": "gif",
                                "prompt": "Dancing mascot loop",
                                "target_path": "UI/mascot.gif",
                                "size": "512x512",
                            },
                            {
                                "id": "scene-prop",
                                "type": "model-3d",
                                "use_case": "scene-3d",
                                "step": "image_to_3d",
                                "target_path": "Models/prop.glb",
                                "provider_options": {"image_url": "https://example.com/ref.png"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            self.assertEqual(preview["items"][0]["planned"]["provider"], "runninghub")
            self.assertEqual(preview["items"][0]["planned"]["protocol"], "runninghub-gif")
            self.assertEqual(preview["items"][1]["planned"]["provider"], "fal")
            self.assertEqual(preview["items"][1]["planned"]["model"], "fal-ai/hunyuan3d-v3/image-to-3d")

    def test_fal_text_to_3d_rig_and_skybox_use_case(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"
            config["use_cases"]["model-3d"]["text_to_3d"] = {
                "provider": "fal",
                "model": "fal-ai/meshy/v6/text-to-3d",
            }
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"request_id": "t3d", "status_url": "https://queue.fal.run/status", "response_url": "https://queue.fal.run/result"},
                    {"status": "COMPLETED"},
                    {"model_mesh": {"url": "https://fal.media/ship.glb"}},
                ]
            )
            fake.downloads["https://fal.media/ship.glb"] = b"SHIP"
            target = Path(temp) / "ship.glb"
            record = art_assets.generate_3d(
                prompt="A small wooden boat",
                target_path=target,
                config=config,
                http=fake,
                provider="fal",
                model="fal-ai/meshy/v6/text-to-3d",
                kind="text_to_3d",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(record["model"], "fal-ai/meshy/v6/text-to-3d")
            self.assertEqual(fake.calls[0][3]["prompt"], "A small wooden boat")
            self.assertEqual(fake.calls[0][3]["enable_pbr"], True)
            self.assertEqual(target.read_bytes(), b"SHIP")

            sky = FakeHttp()
            sky.json_queue.extend(
                [
                    {"request_id": "sky", "status_url": "https://queue.fal.run/sky-status", "response_url": "https://queue.fal.run/sky-result"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/sky.png"}]},
                ]
            )
            sky.downloads["https://fal.media/sky.png"] = b"SKY"
            sky_target = Path(temp) / "sky.png"
            sky_record = art_assets.generate_image(
                prompt="Seamless 360 dusk panorama, no text",
                target_path=sky_target,
                config=config,
                http=sky,
                use_case="skybox",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(sky_record["model"], "fal-ai/nano-banana-2")
            self.assertEqual(sky.calls[0][3]["aspect_ratio"], "21:9")
            self.assertNotIn("image_urls", sky.calls[0][3])
            self.assertEqual(sky_target.read_bytes(), b"SKY")

    def test_fal_hunyuan_v36_image_and_text_payloads(self):
        from art_assets_lib import catalog
        from art_assets_lib.falai import _model_input

        self.assertEqual(
            catalog.find_model("scene-3d", "image_to_3d", "fal", "hunyuan-3d/v3.6/image-to-3d")["label"],
            "fal.ai Hunyuan3D v3.6 (image-to-3D)",
        )
        self.assertEqual(
            catalog.find_model("model-3d", "text_to_3d", "fal", "hunyuan-3d/v3.6/text-to-3d")["kind"],
            "text_to_3d",
        )
        chosen = art_assets.default_config()
        chosen["use_cases"]["model-3d"]["image_to_3d"] = {
            "provider": "fal",
            "model": "hunyuan-3d/v3.6/image-to-3d",
        }
        self.assertEqual(
            catalog.resolve(chosen, "model-3d", "image_to_3d")["model"],
            "hunyuan-3d/v3.6/image-to-3d",
        )
        # v3 keeps the old field name.
        legacy = _model_input("fal-ai/hunyuan3d-v3/image-to-3d", "https://example.com/ref.png", {})
        self.assertEqual(legacy, {"input_image_url": "https://example.com/ref.png"})

        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"
            src = Path(temp) / "ref.png"
            src.write_bytes(b"PNGDATA")
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {
                        "request_id": "hy36",
                        "status_url": "https://queue.fal.run/hunyuan-3d/v3.6/image-to-3d/requests/hy36/status",
                        "response_url": "https://queue.fal.run/hunyuan-3d/v3.6/image-to-3d/requests/hy36",
                    },
                    {"status": "COMPLETED"},
                    {
                        "model_glb": {"url": "https://fal.media/chest.glb", "file_name": "chest.glb"},
                        "thumbnail": {"url": "https://fal.media/chest.png", "file_name": "chest.png"},
                    },
                ]
            )
            fake.downloads["https://fal.media/chest.glb"] = b"HY36GLB"
            fake.downloads["https://fal.media/chest.png"] = b"HY36PNG"
            target = Path(temp) / "chest.glb"
            record = art_assets.generate_3d(
                prompt="Wooden chest",
                target_path=target,
                config=config,
                http=fake,
                provider="fal",
                model="hunyuan-3d/v3.6/image-to-3d",
                kind="image_to_3d",
                image_file=str(src),
                provider_options={
                    "generate_type": "normal",
                    "face_count": 150000,
                    "enable_pbr": True,
                    "texture_resolution": "4K",
                    "view_images": [{"view": "back", "image_url": "https://example.com/back.png"}],
                    "ao_strength": 0.4,
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            body = fake.calls[0][3]
            self.assertIn("/hunyuan-3d/v3.6/image-to-3d", fake.calls[0][2])
            self.assertTrue(body["image_url"].startswith("data:image/png;base64,"))
            self.assertNotIn("input_image_url", body)
            self.assertEqual(body["generate_type"], "Normal")
            self.assertEqual(body["face_count"], 150000)
            self.assertEqual(body["texture_resolution"], "4k")
            self.assertEqual(body["view_images"], [{"view": "back", "image_url": "https://example.com/back.png"}])
            self.assertEqual(body["ao_strength"], 0.4)
            self.assertEqual(record["model"], "hunyuan-3d/v3.6/image-to-3d")
            self.assertEqual(target.read_bytes(), b"HY36GLB")

            text_fake = FakeHttp()
            text_fake.json_queue.extend(
                [
                    {"request_id": "hy36t", "status_url": "https://queue.fal.run/status", "response_url": "https://queue.fal.run/result"},
                    {"status": "COMPLETED"},
                    {"model_glb": {"url": "https://fal.media/vase.glb"}},
                ]
            )
            text_fake.downloads["https://fal.media/vase.glb"] = b"VASE"
            text_target = Path(temp) / "vase.glb"
            art_assets.generate_3d(
                prompt="A blue-and-white porcelain vase",
                target_path=text_target,
                config=config,
                http=text_fake,
                provider="fal",
                model="hunyuan-3d/v3.6/text-to-3d",
                kind="text_to_3d",
                provider_options={"style": "qinghuaci", "generate_type": "Geometry", "enable_pbr": False},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            text_body = text_fake.calls[0][3]
            self.assertEqual(text_body["prompt"], "A blue-and-white porcelain vase")
            self.assertEqual(text_body["style"], "qinghuaci")
            self.assertEqual(text_body["generate_type"], "Geometry")
            self.assertIs(text_body["enable_pbr"], False)
            self.assertNotIn("image_url", text_body)
            self.assertEqual(text_target.read_bytes(), b"VASE")

            with self.assertRaisesRegex(RuntimeError, "face_count"):
                art_assets.generate_3d(
                    prompt="Too many faces",
                    target_path=Path(temp) / "bad.glb",
                    config=config,
                    http=FakeHttp(),
                    provider="fal",
                    model="hunyuan-3d/v3.6/text-to-3d",
                    provider_options={"face_count": 50},
                    poll_interval=0,
                    metadata_dir=Path(temp),
                )

    def test_seedream_55_catalog_entries_and_defaults(self):
        from art_assets_lib import catalog

        config = art_assets.default_config()
        for cat_id, step_id in (
            ("frontend-2d", "image"),
            ("concept-art", "image"),
            ("scene-3d", "concept"),
            ("model-3d", "concept"),
        ):
            entry = catalog.find_model(cat_id, step_id, "volcengine", "doubao-seedream-5-5-261028")
            self.assertIsNotNone(entry, f"Missing seedream 5.5 in {cat_id}.{step_id}")
            self.assertEqual(entry["variant"], "seedream-5.5")

        for cat_id in ("concept-art", "frontend-2d"):
            resolved = catalog.resolve(config, cat_id, "layer_decomposition")
            self.assertEqual(resolved["provider"], "volcengine")
            self.assertEqual(resolved["model"], "doubao-seedream-5-5-261028")
            self.assertTrue(resolved.get("layer_decomposition"))

    def test_seedream_55_native_rgba_text_and_multi_ref_image_generation(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["volcengine"]["api_key"] = "volc-key"
            png_bytes = b"\x89PNG\r\n\x1a\nRGBA55"

            # 1) Text-to-image native RGBA
            fake_t2i = FakeHttp()
            fake_t2i.json_queue.append({"data": [{"b64_json": base64.b64encode(png_bytes).decode("ascii")}]})
            target_rgba = Path(temp) / "sticker.png"
            rec = art_assets.generate_image(
                prompt="Acrylic holiday standee, transparent background",
                target_path=target_rgba,
                config=config,
                http=fake_t2i,
                model="doubao-seedream-5-5-261028",
                size="2K",
                background="transparent",
                metadata_dir=Path(temp),
            )
            body = fake_t2i.calls[0][3]
            self.assertEqual(body["model"], "doubao-seedream-5-5-261028")
            self.assertEqual(body["background"], "transparent")
            self.assertEqual(body["output_format"], "png")
            self.assertEqual(body["size"], "2K")
            self.assertNotIn("sequential_image_generation", body)
            self.assertEqual(rec["background"], "transparent")
            self.assertEqual(target_rgba.read_bytes(), png_bytes)

            # 2) Multi-ref image-to-image RGBA + 4K UHD-1 (3840x2160)
            fake_i2i = FakeHttp()
            fake_i2i.json_queue.append({"data": [{"b64_json": base64.b64encode(png_bytes).decode("ascii")}]})
            target_multi = Path(temp) / "stickers.png"
            rec_multi = art_assets.generate_image(
                prompt="Extract all stickers onto one transparent canvas",
                target_path=target_multi,
                config=config,
                http=fake_i2i,
                model="doubao-seedream-5-5-261028",
                size="3840x2160",
                background="transparent",
                image_urls=["https://example.com/a.png", "https://example.com/b.png"],
                metadata_dir=Path(temp),
            )
            body_multi = fake_i2i.calls[0][3]
            self.assertEqual(body_multi["image"], ["https://example.com/a.png", "https://example.com/b.png"])
            self.assertEqual(body_multi["size"], "3840x2160")
            self.assertEqual(body_multi["background"], "transparent")
            self.assertEqual(rec_multi["reference_count"], 2)

            # 3) Multi-round consistent edit (single local image, opaque)
            src_png = Path(temp) / "round0.png"
            src_png.write_bytes(png_bytes)
            fake_edit = FakeHttp()
            fake_edit.json_queue.append({"data": [{"b64_json": base64.b64encode(png_bytes).decode("ascii")}]})
            art_assets.generate_image(
                prompt="Add sunglasses, keep face and background unchanged",
                target_path=Path(temp) / "round1.png",
                config=config,
                http=fake_edit,
                model="doubao-seedream-5-5-261028",
                background="opaque",
                image_file=str(src_png),
                metadata_dir=Path(temp),
            )
            body_edit = fake_edit.calls[0][3]
            self.assertTrue(body_edit["image"].startswith("data:image/png;base64,"))
            self.assertEqual(body_edit["background"], "opaque")

            # 4) Validation guards
            with self.assertRaisesRegex(ValueError, "output_format='png'"):
                art_assets.generate_image(
                    prompt="Transparent jpeg should fail",
                    target_path=Path(temp) / "bad.jpg",
                    config=config,
                    http=FakeHttp(),
                    model="doubao-seedream-5-5-261028",
                    background="transparent",
                    output_format="jpeg",
                    metadata_dir=Path(temp),
                )
            with self.assertRaisesRegex(ValueError, "at most 10"):
                art_assets.generate_image(
                    prompt="Too many refs",
                    target_path=Path(temp) / "too_many.png",
                    config=config,
                    http=FakeHttp(),
                    model="doubao-seedream-5-5-261028",
                    image_urls=[f"https://example.com/{i}.png" for i in range(11)],
                    metadata_dir=Path(temp),
                )
            with self.assertRaisesRegex(ValueError, "total pixels"):
                art_assets.generate_image(
                    prompt="Too big",
                    target_path=Path(temp) / "huge.png",
                    config=config,
                    http=FakeHttp(),
                    model="doubao-seedream-5-5-261028",
                    size="4096x4096",
                    metadata_dir=Path(temp),
                )
            with self.assertRaisesRegex(ValueError, "does not support background"):
                art_assets.generate_image(
                    prompt="4.5 transparent rejected",
                    target_path=Path(temp) / "old.png",
                    config=config,
                    http=FakeHttp(),
                    model="doubao-seedream-4-5-251128",
                    background="transparent",
                    metadata_dir=Path(temp),
                )

    def test_seedream_55_layer_decomposition_with_rich_text_ocr(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["volcengine"]["api_key"] = "volc-key"
            src_png = Path(temp) / "concept.png"
            src_png.write_bytes(b"\x89PNG\r\n\x1a\nCONCEPT")

            ocr_payload = {
                "text": "Presented By : \nAnna Katrina Marchesi",
                "lines": [
                    {
                        "bounding_box": {"absolute": [1196, 629, 1358, 658], "normalized": [673, 630, 765, 659]},
                        "runs": [
                            {
                                "text": "Presented By : ",
                                "style": {
                                    "similar_font_family": "Helvetica Neue",
                                    "foreground_color": "#193366",
                                    "bold": True,
                                    "italic": False,
                                    "underline": False,
                                    "strikethrough": False,
                                    "shadow": False,
                                    "translucent": False,
                                },
                            }
                        ],
                    }
                ],
            }
            fake = FakeHttp()
            fake.json_queue.append(
                {
                    "data": [
                        {
                            "url": "https://volc.cdn/base.png",
                            "size": "1776x1000",
                            "z_index": 0,
                            "background": "opaque",
                        },
                        {
                            "url": "https://volc.cdn/layer6.png",
                            "size": "1166x899",
                            "z_index": 6,
                            "bounding_box": {"absolute": [1142, 528, 1474, 784], "normalized": [643, 529, 830, 786]},
                            "text_recognition": ocr_payload,
                            "background": "transparent",
                        },
                        {
                            "url": "https://volc.cdn/layer1.png",
                            "size": "500x400",
                            "z_index": 1,
                            "bounding_box": {"absolute": [100, 50, 600, 450], "normalized": [56, 50, 338, 450]},
                            "background": "transparent",
                        },
                    ]
                }
            )
            fake.downloads["https://volc.cdn/base.png"] = b"\x89PNG\r\n\x1a\nBASE"
            fake.downloads["https://volc.cdn/layer1.png"] = b"\x89PNG\r\n\x1a\nL1"
            fake.downloads["https://volc.cdn/layer6.png"] = b"\x89PNG\r\n\x1a\nL6"

            out_dir = Path(temp) / "concept_layers"
            record = art_assets.decompose_layers(
                out_dir,
                config,
                http=fake,
                use_case="concept-art",
                prompt="将游戏概念图中的建筑、角色和标题文字拆分为独立图层",
                image_file=str(src_png),
                size="2K",
                max_images=40,
                text_recognition=True,
                metadata_dir=Path(temp),
            )

            body = fake.calls[0][3]
            self.assertEqual(body["model"], "doubao-seedream-5-5-261028")
            self.assertTrue(body["layer_decomposition"])
            self.assertEqual(body["layer_decomposition_options"], {"max_images": 40, "text_recognition": True})
            self.assertEqual(body["size"], "2K")
            self.assertEqual(body["output_format"], "png")
            self.assertEqual(body["response_format"], "url")
            self.assertNotIn("background", body)
            self.assertTrue(body["image"].startswith("data:image/png;base64,"))

            self.assertEqual((out_dir / "base.png").read_bytes(), b"\x89PNG\r\n\x1a\nBASE")
            self.assertEqual((out_dir / "layer_01.png").read_bytes(), b"\x89PNG\r\n\x1a\nL1")
            self.assertEqual((out_dir / "layer_06.png").read_bytes(), b"\x89PNG\r\n\x1a\nL6")
            self.assertTrue((out_dir / "layers.json").exists())
            self.assertTrue((out_dir / "preview.html").exists())

            layers_manifest = json.loads((out_dir / "layers.json").read_text(encoding="utf-8"))
            self.assertEqual(layers_manifest["total_images"], 3)
            self.assertEqual(layers_manifest["layer_count"], 2)
            self.assertEqual(layers_manifest["ocr_layer_count"], 1)
            self.assertEqual([l["z_index"] for l in layers_manifest["layers"]], [1, 6])
            self.assertEqual(layers_manifest["layers"][1]["text_recognition"]["text"], ocr_payload["text"])
            self.assertEqual(record["layer_count"], 2)
            self.assertEqual(record["ocr_layer_count"], 1)

            preview_html = (out_dir / "preview.html").read_text(encoding="utf-8")
            self.assertIn("layer_01.png", preview_html)
            self.assertIn("Presented By", preview_html)

    def test_seedream_55_layer_decomposition_validation_and_b64_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["volcengine"]["api_key"] = "volc-key"
            src_png = Path(temp) / "scene.png"
            src_png.write_bytes(b"\x89PNG\r\n\x1a\nSCENE")
            src_webp = Path(temp) / "scene.webp"
            src_webp.write_bytes(b"RIFFWEBP")

            with self.assertRaisesRegex(ValueError, "auto, 1K, 1.5K, 2K"):
                art_assets.decompose_layers(
                    Path(temp) / "out1",
                    config,
                    http=FakeHttp(),
                    image_file=str(src_png),
                    size="1920x1080",
                )
            with self.assertRaisesRegex(ValueError, r"\[2, 100\]"):
                art_assets.decompose_layers(
                    Path(temp) / "out2",
                    config,
                    http=FakeHttp(),
                    image_file=str(src_png),
                    max_images=101,
                )
            with self.assertRaisesRegex(ValueError, "only supported on doubao-seedream-5-5-261028"):
                art_assets.decompose_layers(
                    Path(temp) / "out3",
                    config,
                    http=FakeHttp(),
                    model="doubao-seedream-5-0-pro-260628",
                    image_file=str(src_png),
                    max_images=10,
                )
            with self.assertRaisesRegex(ValueError, "PNG and JPEG"):
                art_assets.decompose_layers(
                    Path(temp) / "out4",
                    config,
                    http=FakeHttp(),
                    image_file=str(src_webp),
                )

            # b64_json response + .png target_path creates <stem>_layers/
            fake = FakeHttp()
            fake.json_queue.append(
                {
                    "data": [
                        {"b64_json": base64.b64encode(b"\x89PNG\r\n\x1a\nB").decode("ascii"), "z_index": 0},
                        {"b64_json": base64.b64encode(b"\x89PNG\r\n\x1a\nL").decode("ascii"), "z_index": 1},
                    ]
                }
            )
            rec = art_assets.decompose_layers(
                Path(temp) / "plate.png",
                config,
                http=fake,
                image_file=str(src_png),
                response_format="b64_json",
                write_preview=False,
                metadata_dir=Path(temp),
            )
            self.assertEqual(Path(rec["output_dir"]), Path(temp) / "plate_layers")
            self.assertFalse((Path(temp) / "plate_layers" / "preview.html").exists())
            self.assertEqual((Path(temp) / "plate_layers" / "layer_01.png").read_bytes(), b"\x89PNG\r\n\x1a\nL")

    def test_layer_decomposition_manifest_preview_runner_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            # Missing image_url / image_file fails manifest validation
            with self.assertRaisesRegex(art_assets.ManifestError, "provider_options.image_url"):
                art_assets.validate_manifest_data(
                    {"items": [{"id": "bad-layers", "type": "layer-decomposition", "target_path": "layers"}]}
                )

            manifest = Path(temp) / "manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "concept-layers",
                                "type": "layer-decomposition",
                                "use_case": "concept-art",
                                "step": "layer_decomposition",
                                "prompt": "拆分前景、中景、远景与角色图层",
                                "target_path": "concept/layers",
                                "size": "2K",
                                "provider_options": {
                                    "image_file": "concept/plate.png",
                                    "max_images": 25,
                                    "text_recognition": True,
                                },
                            },
                            {
                                "id": "rgba-prop",
                                "type": "ui-sprite",
                                "use_case": "frontend-2d",
                                "prompt": "Glowing crystal icon, transparent background",
                                "target_path": "ui/crystal.png",
                                "size": "2K",
                                "background": "transparent",
                                "provider_options": {"provider": "volcengine", "model": "doubao-seedream-5-5-261028"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import format_preview_text, preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            self.assertEqual(preview["items"][0]["planned"]["provider"], "volcengine")
            self.assertEqual(preview["items"][0]["planned"]["model"], "doubao-seedream-5-5-261028")
            self.assertEqual(preview["items"][0]["planned"]["protocol"], "volcengine-layer-decomposition")
            self.assertEqual(preview["items"][0]["planned"]["max_images"], 25)
            self.assertTrue(preview["items"][0]["planned"]["text_recognition"])
            self.assertEqual(preview["items"][1]["planned"]["background"], "transparent")
            text = format_preview_text(preview)
            self.assertIn("volcengine-layer-decomposition", text)
            self.assertIn("max_images: 25", text)
            self.assertIn("background: transparent", text)

            # Runner dispatches both items
            captured = []
            orig_layers = art_runner.decompose_layers
            orig_img = art_runner.generate_image

            def fake_layers(target, config, **kwargs):
                captured.append(("layers", Path(target), kwargs))
                return {"output_paths": [str(target)]}

            def fake_img(prompt, target, config, **kwargs):
                captured.append(("image", Path(target), kwargs))
                return {"output_paths": [str(target)]}

            art_runner.decompose_layers = fake_layers
            art_runner.generate_image = fake_img
            try:
                art_assets.run_manifest(manifest, art_assets.default_config(), temp, max_workers=1)
            finally:
                art_runner.decompose_layers = orig_layers
                art_runner.generate_image = orig_img

            self.assertEqual(captured[0][0], "layers")
            self.assertEqual(captured[0][2]["provider_options"]["max_images"], 25)
            self.assertEqual(captured[1][0], "image")
            self.assertEqual(captured[1][2]["background"], "transparent")

            # CLI decompose-layers and generate-image --background + multi --image-url
            cli_captured = []
            orig_cli_layers = art_cli.decompose_layers
            orig_cli_img = art_cli.generate_image

            def fake_cli_layers(target, config, **kwargs):
                cli_captured.append(("cli-layers", target, kwargs))
                return {"ok": True}

            def fake_cli_img(prompt, target, config, **kwargs):
                cli_captured.append(("cli-img", target, kwargs))
                return {"ok": True}

            art_cli.decompose_layers = fake_cli_layers
            art_cli.generate_image = fake_cli_img
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    art_assets.main(
                        [
                            "decompose-layers",
                            "--image-url",
                            "https://example.com/plate.png",
                            "--target",
                            str(Path(temp) / "cli_layers"),
                            "--max-images",
                            "35",
                            "--text-recognition",
                            "--size",
                            "2K",
                        ]
                    )
                    art_assets.main(
                        [
                            "generate-image",
                            "--prompt",
                            "Transparent stickers",
                            "--target",
                            str(Path(temp) / "cli_rgba.png"),
                            "--model",
                            "doubao-seedream-5-5-261028",
                            "--background",
                            "transparent",
                            "--image-url",
                            "https://example.com/1.png",
                            "--image-url",
                            "https://example.com/2.png",
                        ]
                    )
            finally:
                art_cli.decompose_layers = orig_cli_layers
                art_cli.generate_image = orig_cli_img

            self.assertEqual(cli_captured[0][0], "cli-layers")
            self.assertEqual(cli_captured[0][2]["max_images"], 35)
            self.assertTrue(cli_captured[0][2]["text_recognition"])
            self.assertEqual(cli_captured[1][0], "cli-img")
            self.assertEqual(cli_captured[1][2]["background"], "transparent")
            self.assertEqual(
                cli_captured[1][2]["image_urls"],
                ["https://example.com/1.png", "https://example.com/2.png"],
            )

    def test_seedance_catalog_contains_video_category_and_all_five_models(self):
        from art_assets_lib import catalog

        step = catalog.step("video", "generate")
        self.assertIsNotNone(step)
        volc_models = [m["model"] for m in step["models"] if m["provider"] == "volcengine"]
        self.assertEqual(
            volc_models,
            [
                "doubao-seedance-2-5-260628",
                "doubao-seedance-2-5-flash-261115",
                "doubao-seedance-2-0-260128",
                "doubao-seedance-2-0-fast-260128",
                "doubao-seedance-2-0-mini-260615",
            ],
        )
        default_entry = catalog.resolve(art_assets.default_config(), "video", "generate")
        self.assertEqual(default_entry["provider"], "volcengine")
        self.assertEqual(default_entry["model"], "doubao-seedance-2-5-260628")

    def test_seedance_text_to_video_poll_download_and_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["volcengine"]["api_key"] = "ark-video-key"
            fake = FakeHttp()
            fake.json_queue.append({"id": "cgt-vid-001"})
            fake.json_queue.append({"id": "cgt-vid-001", "status": "running"})
            fake.json_queue.append(
                {
                    "id": "cgt-vid-001",
                    "model": "doubao-seedance-2-5-260628",
                    "status": "succeeded",
                    "resolution": "4k",
                    "ratio": "16:9",
                    "duration": 10,
                    "content": {
                        "video_url": "https://cdn.example.com/out.mov",
                        "last_frame_url": "https://cdn.example.com/last.png",
                    },
                    "usage": {"total_tokens": 12345},
                }
            )
            fake.downloads["https://cdn.example.com/out.mov"] = b"MOVDATA"
            fake.downloads["https://cdn.example.com/last.png"] = b"\x89PNGDATA"

            target = Path(temp) / "trailer.mp4"
            result = art_assets.generate_video(
                "海边灯塔暴雨夜，镜头缓缓推进",
                target,
                cfg,
                http=fake,
                resolution="4k",
                ratio="16:9",
                duration=10,
                output_format="mov",
                return_last_frame=True,
                web_search=True,
                poll_interval=0,
            )

            self.assertEqual(fake.calls[0][1], "POST")
            self.assertTrue(fake.calls[0][2].endswith("/api/v3/contents/generations/tasks"))
            post_body = fake.calls[0][3]
            self.assertEqual(post_body["model"], "doubao-seedance-2-5-260628")
            self.assertEqual(post_body["resolution"], "4k")
            self.assertEqual(post_body["ratio"], "16:9")
            self.assertEqual(post_body["duration"], 10)
            self.assertEqual(post_body["output_format"], "mov")
            self.assertTrue(post_body["return_last_frame"])
            self.assertEqual(post_body["tools"], [{"type": "web_search"}])
            self.assertEqual(fake.seen_headers[0]["Authorization"], "Bearer ark-video-key")

            mov_path = Path(temp) / "trailer.mov"
            lf_path = Path(temp) / "trailer_last_frame.png"
            self.assertTrue(mov_path.exists())
            self.assertEqual(mov_path.read_bytes(), b"MOVDATA")
            self.assertTrue(lf_path.exists())
            self.assertEqual(lf_path.read_bytes(), b"\x89PNGDATA")
            self.assertEqual(result["task_id"], "cgt-vid-001")
            self.assertEqual(result["last_frame_path"], str(lf_path))
            self.assertEqual(result["output_format"], "mov")

    def test_seedance_first_last_frame_omni_edit_extend_and_draft_two_step(self):
        from art_assets_lib.volcengine_video import build_video_request

        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            img_file = Path(temp) / "frame.png"
            img_file.write_bytes(b"\x89PNG\r\n\x1a\n")
            aud_file = Path(temp) / "voice.mp3"
            aud_file.write_bytes(b"ID3AUDIO")

            # 1. First + Last frame locks ratio=adaptive on 2.5
            body, summary = build_video_request(
                prompt="镜头平滑推进",
                config=cfg,
                first_frame=str(img_file),
                last_frame="https://example.com/end.png",
                duration=8,
            )
            self.assertEqual(body["ratio"], "adaptive")
            self.assertEqual(body["content"][1]["role"], "first_frame")
            self.assertTrue(body["content"][1]["image_url"]["url"].startswith("data:image/png;base64,"))
            self.assertEqual(body["content"][2]["role"], "last_frame")
            self.assertEqual(summary["mode"], "first_last_frame")

            # 2. Omni-reference with local image, local audio, and remote video
            body, summary = build_video_request(
                prompt="@图片1 主角按 @视频1 运镜行走，配音 @音频1",
                config=cfg,
                task_type="reference",
                reference_images=[str(img_file)],
                reference_videos=["https://example.com/cam.mp4"],
                reference_audios=[str(aud_file)],
                ratio="16:9",
                duration=12,
            )
            self.assertEqual(body["omni_reference_task_type"], "reference")
            roles = [c.get("role") for c in body["content"] if "role" in c]
            self.assertEqual(roles, ["reference_image", "reference_video", "reference_audio"])

            # 3. Video edit locks ratio=adaptive and duration=-1
            body, _ = build_video_request(
                prompt="把 @视频1 改成水墨风格",
                config=cfg,
                task_type="edit",
                reference_videos=["asset://vid-123"],
            )
            self.assertEqual(body["omni_reference_task_type"], "edit")
            self.assertEqual(body["ratio"], "adaptive")
            self.assertEqual(body["duration"], -1)

            # 4. Video extend locks ratio=adaptive and allows duration
            body, _ = build_video_request(
                prompt="承接 @视频1 结尾继续向上拉镜",
                config=cfg,
                task_type="extend",
                reference_videos=["https://example.com/part1.mp4"],
                duration=6,
            )
            self.assertEqual(body["omni_reference_task_type"], "extend")
            self.assertEqual(body["ratio"], "adaptive")
            self.assertEqual(body["duration"], 6)

            # 5. Seedance 2.0 omits 2.5-only omni_reference_task_type & output_format
            body, _ = build_video_request(
                prompt="水墨剑客",
                config=cfg,
                model="seedance-2.0",
                reference_images=["https://example.com/hero.png"],
                task_type="reference",
                duration=15,
            )
            self.assertEqual(body["model"], "doubao-seedance-2-0-260128")
            self.assertNotIn("omni_reference_task_type", body)
            self.assertNotIn("output_format", body)

            # 6. Draft Step 1 forces 480p and sets draft=True
            body, summary = build_video_request(
                prompt="海边灯塔样片测试",
                config=cfg,
                draft=True,
                ratio="16:9",
                duration=8,
            )
            self.assertTrue(body["draft"])
            self.assertEqual(body["resolution"], "480p")
            self.assertEqual(summary["mode"], "draft")

            # 7. Draft Step 2 sends only draft_task + allowed fields
            body, summary = build_video_request(
                prompt=None,
                config=cfg,
                draft_task_id="cgt-draft-99",
                resolution="1080p",
                output_format="mov",
                return_last_frame=True,
            )
            self.assertEqual(
                body["content"],
                [{"type": "draft_task", "draft_task": {"id": "cgt-draft-99"}}],
            )
            self.assertEqual(body["resolution"], "1080p")
            self.assertEqual(body["output_format"], "mov")
            self.assertTrue(body["return_last_frame"])
            self.assertNotIn("ratio", body)
            self.assertNotIn("duration", body)
            self.assertNotIn("generate_audio", body)
            self.assertEqual(summary["mode"], "draft_promote")

    def test_seedance_validation_errors_for_25_and_20_constraints(self):
        from art_assets_lib.volcengine_video import build_video_request

        cfg = art_assets.default_config()

        # Local video file rejected
        with self.assertRaises(ValueError):
            build_video_request(prompt="test", config=cfg, reference_videos=["C:/local/clip.mp4"])

        # Mixing first_frame and reference_images rejected
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="test",
                config=cfg,
                first_frame="https://example.com/a.png",
                reference_images=["https://example.com/b.png"],
            )

        # 2.5 first_frame rejects non-adaptive ratio
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="test",
                config=cfg,
                first_frame="https://example.com/a.png",
                ratio="16:9",
            )

        # 2.5 edit requires reference_video and duration=-1
        with self.assertRaises(ValueError):
            build_video_request(prompt="edit", config=cfg, task_type="edit")
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="edit",
                config=cfg,
                task_type="edit",
                reference_videos=["https://example.com/v.mp4"],
                duration=8,
            )

        # 2.0 rejects >15s, mov, draft, pure audio, and >9 images
        with self.assertRaises(ValueError):
            build_video_request(prompt="long", config=cfg, model="doubao-seedance-2-0-260128", duration=20)
        with self.assertRaises(ValueError):
            build_video_request(prompt="mov", config=cfg, model="doubao-seedance-2-0-260128", output_format="mov")
        with self.assertRaises(ValueError):
            build_video_request(prompt="draft", config=cfg, model="doubao-seedance-2-0-260128", draft=True)
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="audio only",
                config=cfg,
                model="doubao-seedance-2-0-260128",
                reference_audios=["https://example.com/a.mp3"],
            )
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="too many",
                config=cfg,
                model="doubao-seedance-2-0-260128",
                reference_images=[f"https://example.com/{i}.png" for i in range(10)],
            )

        # 2.5 Flash rejects 1080p and draft
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="hd",
                config=cfg,
                model="doubao-seedance-2-5-flash-261115",
                resolution="1080p",
            )
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="draft",
                config=cfg,
                model="doubao-seedance-2-5-flash-261115",
                draft=True,
            )

        # web_search rejected with media inputs
        with self.assertRaises(ValueError):
            build_video_request(
                prompt="search",
                config=cfg,
                reference_images=["https://example.com/a.png"],
                web_search=True,
            )

        # Draft Step 1 rejects non-480p and return_last_frame
        with self.assertRaises(ValueError):
            build_video_request(prompt="draft", config=cfg, draft=True, resolution="720p")
        with self.assertRaises(ValueError):
            build_video_request(prompt="draft", config=cfg, draft=True, return_last_frame=True)

        # Draft Step 2 rejects reused params & invalid resolution
        with self.assertRaises(ValueError):
            build_video_request(prompt="forbidden", config=cfg, draft_task_id="cgt-1", resolution="1080p")
        with self.assertRaises(ValueError):
            build_video_request(prompt=None, config=cfg, draft_task_id="cgt-1", resolution="720p")

    def test_seedance_video_task_management_crud(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["volcengine"]["api_key"] = "ark-key"
            fake = FakeHttp()
            fake.json_queue.append({"items": [{"id": "cgt-1", "status": "succeeded"}], "total": 1})
            fake.json_queue.append({"id": "cgt-1", "status": "succeeded"})
            fake.json_queue.append({})
            fake.json_queue.append(
                {
                    "id": "cgt-1",
                    "model": "doubao-seedance-2-5-260628",
                    "status": "succeeded",
                    "content": {"video_url": "https://cdn.example.com/clip.mp4"},
                }
            )
            fake.downloads["https://cdn.example.com/clip.mp4"] = b"MP4BYTES"

            listed = art_assets.list_video_tasks(
                cfg, page_num=1, page_size=20, status="succeeded", model="seedance-2.5", http=fake
            )
            self.assertEqual(listed["total"], 1)
            self.assertIn("filter.status=succeeded", fake.calls[0][2])
            self.assertIn("filter.model=doubao-seedance-2-5-260628", fake.calls[0][2])

            got = art_assets.get_video_task("cgt-1", cfg, http=fake)
            self.assertEqual(got["id"], "cgt-1")

            deleted = art_assets.delete_video_task("cgt-1", cfg, http=fake)
            self.assertTrue(deleted["deleted"])
            self.assertEqual(fake.calls[2][1], "DELETE")

            out_path = Path(temp) / "redownload.mp4"
            dl = art_assets.download_video_task("cgt-1", out_path, cfg, http=fake)
            self.assertEqual(out_path.read_bytes(), b"MP4BYTES")
            self.assertEqual(dl["task_id"], "cgt-1")

    def test_video_manifest_preview_runner_and_cli_parsing(self):
        with tempfile.TemporaryDirectory() as temp:
            manifest = Path(temp) / "video-manifest.json"
            manifest.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "intro-video",
                                "type": "video",
                                "use_case": "video",
                                "step": "generate",
                                "prompt": "古风剑客竹林跃起",
                                "target_path": "videos/intro.mp4",
                                "format": "mp4",
                                "provider_options": {
                                    "resolution": "1080p",
                                    "ratio": "16:9",
                                    "duration": 8,
                                },
                            },
                            {
                                "id": "promote-draft",
                                "type": "video",
                                "use_case": "video",
                                "target_path": "videos/final.mov",
                                "format": "mov",
                                "provider_options": {
                                    "draft_task_id": "cgt-draft-1",
                                    "resolution": "4k",
                                },
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            from art_assets_lib.preview import format_preview_text, preview_manifest

            preview = preview_manifest(manifest, art_assets.default_config(), temp)
            self.assertEqual(preview["items"][0]["planned"]["provider"], "volcengine")
            self.assertEqual(preview["items"][0]["planned"]["model"], "doubao-seedance-2-5-260628")
            self.assertEqual(preview["items"][0]["planned"]["resolution"], "1080p")
            self.assertEqual(preview["items"][1]["planned"]["draft_task_id"], "cgt-draft-1")
            self.assertEqual(preview["items"][1]["planned"]["output_format"], "mov")
            text = format_preview_text(preview)
            self.assertIn("volcengine-video", text)
            self.assertIn("draft_task_id: cgt-draft-1", text)

            # Runner dispatch
            captured = []
            orig_vid = art_runner.generate_video

            def fake_vid(prompt, target, config, **kwargs):
                captured.append((prompt, Path(target), kwargs))
                return {"output_paths": [str(target)]}

            art_runner.generate_video = fake_vid
            try:
                art_assets.run_manifest(manifest, art_assets.default_config(), temp, max_workers=1)
            finally:
                art_runner.generate_video = orig_vid

            self.assertEqual(len(captured), 2)
            self.assertEqual(captured[0][0], "古风剑客竹林跃起")
            self.assertIsNone(captured[1][0])
            self.assertEqual(captured[1][2]["provider_options"]["draft_task_id"], "cgt-draft-1")

            # CLI generate-video & video-task
            cli_captured = []
            orig_cli_vid = art_cli.generate_video
            orig_cli_list = art_cli.list_video_tasks
            orig_cli_del = art_cli.delete_video_task

            def fake_cli_vid(prompt, target, config, **kwargs):
                cli_captured.append(("gen", prompt, target, kwargs))
                return {"ok": True}

            def fake_cli_list(config, **kwargs):
                cli_captured.append(("list", kwargs))
                return {"items": []}

            def fake_cli_del(task_id, config, **kwargs):
                cli_captured.append(("delete", task_id, kwargs))
                return {"deleted": True}

            art_cli.generate_video = fake_cli_vid
            art_cli.list_video_tasks = fake_cli_list
            art_cli.delete_video_task = fake_cli_del
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    art_assets.main(
                        [
                            "generate-video",
                            "--prompt",
                            "赛博霓虹雨夜",
                            "--target",
                            str(Path(temp) / "cli.mov"),
                            "--model",
                            "doubao-seedance-2-5-260628",
                            "--resolution",
                            "1080p",
                            "--ratio",
                            "16:9",
                            "--duration",
                            "6",
                            "--output-format",
                            "mov",
                            "--ref-image",
                            "https://example.com/1.png",
                            "--ref-video",
                            "https://example.com/v.mp4",
                            "--no-audio",
                            "--no-watermark",
                            "--return-last-frame",
                        ]
                    )
                    art_assets.main(["video-task", "--action", "list", "--status", "running", "--page-size", "5"])
                    art_assets.main(["video-task", "--action", "delete", "--task-id", "cgt-999"])
            finally:
                art_cli.generate_video = orig_cli_vid
                art_cli.list_video_tasks = orig_cli_list
                art_cli.delete_video_task = orig_cli_del

            self.assertEqual(cli_captured[0][0], "gen")
            self.assertEqual(cli_captured[0][3]["resolution"], "1080p")
            self.assertEqual(cli_captured[0][3]["output_format"], "mov")
            self.assertFalse(cli_captured[0][3]["generate_audio"])
            self.assertFalse(cli_captured[0][3]["watermark"])
            self.assertTrue(cli_captured[0][3]["return_last_frame"])
            self.assertEqual(cli_captured[0][3]["reference_images"], ["https://example.com/1.png"])
            self.assertEqual(cli_captured[0][3]["reference_videos"], ["https://example.com/v.mp4"])
            self.assertEqual(cli_captured[1], ("list", {"provider": "volcengine", "page_num": 1, "page_size": 5, "status": "running", "model": None}))
            self.assertEqual(cli_captured[2], ("delete", "cgt-999", {"provider": "volcengine"}))

    def test_nano_banana_3_catalog_entries_and_provider_inference(self):
        from art_assets_lib import catalog
        from art_assets_lib.images import infer_provider

        data = catalog.load_catalog()
        config = art_assets.default_config()

        self.assertEqual(infer_provider("google/nano-banana-3"), "fal")
        self.assertEqual(infer_provider("google/nano-banana-3/edit"), "fal")
        self.assertEqual(infer_provider("google/nano-banana-3/svg-layering"), "fal")

        svg_entry = catalog.resolve(config, "frontend-2d", "svg", data)
        self.assertEqual(svg_entry["provider"], "fal")
        self.assertEqual(svg_entry["model"], "google/nano-banana-3/svg-layering")
        self.assertTrue(svg_entry.get("svg"))

        self.assertEqual(catalog.resolve(config, "concept-art", "svg", data)["model"], "google/nano-banana-3/svg-layering")
        self.assertEqual(catalog.resolve(config, "frontend-2d", "upsample", data)["model"], "google/nano-banana-3/upsample")
        self.assertEqual(catalog.resolve(config, "concept-art", "upsample", data)["model"], "google/nano-banana-3/upsample")
        self.assertEqual(
            catalog.resolve(config, "concept-art", "dense_perception", data)["model"],
            "google/nano-banana-3/dense-perception",
        )
        self.assertEqual(
            catalog.resolve(config, "video", "video_to_image", data)["model"],
            "google/nano-banana-3/video-to-image",
        )

        # Candidate lists include NB3 without altering legacy defaults
        self.assertIn("google/nano-banana-3", [m["model"] for m in catalog.models_for("frontend-2d", "image", data)])
        self.assertIn("google/nano-banana-3/edit", [m["model"] for m in catalog.models_for("concept-art", "image", data)])
        self.assertIn("google/nano-banana-3/segment", [m["model"] for m in catalog.models_for("frontend-2d", "cutout", data)])
        self.assertIn(
            "google/nano-banana-3/layer-decomposition",
            [m["model"] for m in catalog.models_for("concept-art", "layer_decomposition", data)],
        )
        self.assertIn("google/nano-banana-3", [m["model"] for m in catalog.models_for("skybox", "image", data)])

    def test_nano_banana_3_svg_layering_and_data_uri_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"

            ref_img = Path(temp) / "brand.png"
            ref_img.write_bytes(b"BRANDPNG")

            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {
                        "request_id": "svg-req-1",
                        "status_url": "https://queue.fal.run/google/nano-banana-3/svg-layering/requests/svg-req-1/status",
                        "response_url": "https://queue.fal.run/google/nano-banana-3/svg-layering/requests/svg-req-1",
                    },
                    {"status": "COMPLETED"},
                    {
                        "svg": {
                            "url": "https://fal.media/out/poster.svg",
                            "content_type": "image/svg+xml",
                            "file_name": "poster.svg",
                        },
                        "preview_image": {
                            "url": "https://fal.media/out/poster.png",
                            "content_type": "image/png",
                            "file_name": "poster.png",
                        },
                        "description": "Layered jazz poster with editable title",
                    },
                ]
            )
            fake.downloads["https://fal.media/out/poster.svg"] = b"<svg><g id='title'><text>JAZZ</text></g></svg>"
            fake.downloads["https://fal.media/out/poster.png"] = b"PREVIEWPNG"

            target_svg = Path(temp) / "jazz-poster.svg"
            rec = art_assets.generate_svg(
                prompt="Minimalist jazz festival poster, title 'PARIS JAZZ 2026'",
                target_path=target_svg,
                config=config,
                http=fake,
                use_case="frontend-2d",
                aspect_ratio="3:4",
                resolution="2K",
                thinking_level="high",
                system_prompt="Clean flat vector geometry with named groups",
                seed=42,
                image_file=str(ref_img),
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec["provider"], "fal")
            self.assertEqual(rec["model"], "google/nano-banana-3/svg-layering")
            self.assertEqual(target_svg.read_bytes(), b"<svg><g id='title'><text>JAZZ</text></g></svg>")
            preview_png = Path(temp) / "jazz-poster.preview.png"
            self.assertEqual(preview_png.read_bytes(), b"PREVIEWPNG")
            self.assertEqual(rec["svg_path"], str(target_svg))
            self.assertEqual(rec["preview_path"], str(preview_png))
            self.assertEqual(rec["description"], "Layered jazz poster with editable title")

            submit_url = fake.calls[0][2]
            submit_body = fake.calls[0][3]
            self.assertTrue(submit_url.endswith("/google/nano-banana-3/svg-layering"))
            self.assertEqual(submit_body["aspect_ratio"], "3:4")
            self.assertEqual(submit_body["resolution"], "2K")
            self.assertEqual(submit_body["thinking_level"], "high")
            self.assertEqual(submit_body["system_prompt"], "Clean flat vector geometry with named groups")
            self.assertEqual(submit_body["seed"], 42)
            self.assertEqual(len(submit_body["image_urls"]), 1)
            self.assertNotIn("output_format", submit_body)
            self.assertNotIn("background", submit_body)

            # Data URI sync_mode + save_preview=False
            svg_raw = b"<svg xmlns='http://www.w3.org/2000/svg'><circle r='10'/></svg>"
            svg_data_uri = "data:image/svg+xml;base64," + base64.b64encode(svg_raw).decode("ascii")
            fake_sync = FakeHttp()
            fake_sync.json_queue.extend(
                [
                    {"request_id": "svg-req-2"},
                    {"status": "COMPLETED"},
                    {"svg": {"url": svg_data_uri, "content_type": "image/svg+xml"}},
                ]
            )
            sync_target = Path(temp) / "icon.svg"
            rec_sync = art_assets.generate_svg(
                prompt="Simple circle icon",
                target_path=sync_target,
                config=config,
                http=fake_sync,
                sync_mode=True,
                save_preview=False,
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(sync_target.read_bytes(), svg_raw)
            self.assertNotIn("preview_path", rec_sync)
            self.assertTrue(fake_sync.calls[0][3]["sync_mode"])

    def test_nano_banana_3_text_edit_and_video_to_image(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"

            # 1) Text-to-image with transparent RGBA + 8K + web/image search
            fake_t2i = FakeHttp()
            fake_t2i.json_queue.extend(
                [
                    {"request_id": "nb3-t2i"},
                    {"status": "COMPLETED"},
                    {
                        "images": [{"url": "https://fal.media/out/logo.png"}],
                        "description": "Transparent logo",
                    },
                ]
            )
            fake_t2i.downloads["https://fal.media/out/logo.png"] = b"NB3RGBA"
            out_t2i = Path(temp) / "logo.png"
            rec_t2i = art_assets.generate_image(
                prompt="Coffee shop logo, brand color #D94E34",
                target_path=out_t2i,
                config=config,
                http=fake_t2i,
                model="google/nano-banana-3",
                background="transparent",
                size="4K",
                aspect_ratio="4:1",
                provider_options={
                    "thinking_level": "high",
                    "enable_web_search": True,
                    "enable_image_search": True,
                    "system_prompt": "Strict brand palette",
                    "seed": 7,
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_t2i["provider"], "fal")
            self.assertEqual(rec_t2i["model"], "google/nano-banana-3")
            self.assertEqual(out_t2i.read_bytes(), b"NB3RGBA")
            t2i_body = fake_t2i.calls[0][3]
            self.assertEqual(t2i_body["background"], "transparent")
            self.assertEqual(t2i_body["output_format"], "png")
            self.assertEqual(t2i_body["resolution"], "4K")
            self.assertEqual(t2i_body["aspect_ratio"], "4:1")
            self.assertEqual(t2i_body["thinking_level"], "high")
            self.assertTrue(t2i_body["enable_web_search"])
            self.assertTrue(t2i_body["enable_image_search"])
            self.assertEqual(t2i_body["system_prompt"], "Strict brand palette")
            self.assertEqual(t2i_body["seed"], 7)

            # Validation: transparent + jpeg rejected
            with self.assertRaisesRegex(ValueError, "requires output_format='png'"):
                art_assets.generate_image(
                    prompt="Logo",
                    target_path=Path(temp) / "bad.jpg",
                    config=config,
                    http=FakeHttp(),
                    model="google/nano-banana-3",
                    background="transparent",
                    output_format="jpeg",
                    poll_interval=0,
                )

            # Validation: reference image on t2i endpoint rejected
            with self.assertRaisesRegex(ValueError, "text-to-image only"):
                art_assets.generate_image(
                    prompt="Edit this",
                    target_path=Path(temp) / "bad2.png",
                    config=config,
                    http=FakeHttp(),
                    model="google/nano-banana-3",
                    image_url="https://example.com/a.png",
                    poll_interval=0,
                )

            # 2) Edit with multi-ref + mask_file + pdf_url
            img1 = Path(temp) / "base.png"
            img2 = Path(temp) / "style.png"
            mask_f = Path(temp) / "mask.png"
            img1.write_bytes(b"BASE")
            img2.write_bytes(b"STYLE")
            mask_f.write_bytes(b"MASK")
            fake_edit = FakeHttp()
            fake_edit.json_queue.extend(
                [
                    {"request_id": "nb3-edit"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/out/edited.png"}]},
                ]
            )
            fake_edit.downloads["https://fal.media/out/edited.png"] = b"EDITED"
            out_edit = Path(temp) / "edited.png"
            art_assets.generate_image(
                prompt="Recolor jacket to #1E40AF inside masked region",
                target_path=out_edit,
                config=config,
                http=fake_edit,
                model="google/nano-banana-3/edit",
                image_files=[str(img1), str(img2)],
                provider_options={
                    "mask_file": str(mask_f),
                    "pdf_url": "https://example.com/brand-guide.pdf",
                    "resolution": "8K",
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            edit_body = fake_edit.calls[0][3]
            self.assertEqual(len(edit_body["image_urls"]), 2)
            self.assertTrue(edit_body["mask_url"].startswith("data:image/png;base64,"))
            self.assertEqual(edit_body["pdf_url"], "https://example.com/brand-guide.pdf")
            self.assertEqual(edit_body["resolution"], "8K")

            # Validation: mask_url without image_urls rejected
            with self.assertRaisesRegex(ValueError, "mask_url requires at least one image"):
                art_assets.generate_image(
                    prompt="Mask only",
                    target_path=Path(temp) / "bad3.png",
                    config=config,
                    http=FakeHttp(),
                    model="google/nano-banana-3/edit",
                    provider_options={"mask_url": "https://example.com/m.png"},
                    poll_interval=0,
                )

            # 3) Video-to-image
            fake_v2i = FakeHttp()
            fake_v2i.json_queue.extend(
                [
                    {"request_id": "nb3-v2i"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/out/poster.png"}]},
                ]
            )
            fake_v2i.downloads["https://fal.media/out/poster.png"] = b"POSTER"
            out_v2i = Path(temp) / "v2i.png"
            art_assets.generate_image(
                prompt="Generate a cinematic movie poster from this trailer",
                target_path=out_v2i,
                config=config,
                http=fake_v2i,
                use_case="video",
                step="video_to_image",
                provider_options={"video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "resolution": "2K"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_v2i.read_bytes(), b"POSTER")
            v2i_body = fake_v2i.calls[0][3]
            self.assertEqual(v2i_body["video_url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            self.assertNotIn("background", v2i_body)

    def test_nano_banana_3_layer_decomposition_upsample_segment_and_dense_perception(self):
        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"

            src = Path(temp) / "scene.png"
            src.write_bytes(b"SCENEPNG")

            # 1) Layer decomposition (fal NB3, inferred from model id)
            fake_layers = FakeHttp()
            fake_layers.json_queue.extend(
                [
                    {"request_id": "nb3-layers"},
                    {"status": "COMPLETED"},
                    {
                        "layers": [
                            {"url": "https://fal.media/l/0.png", "content_type": "image/png"},
                            {"url": "https://fal.media/l/1.png", "content_type": "image/png"},
                            {"url": "https://fal.media/l/2.png", "content_type": "image/png"},
                        ],
                        "description": "3 registered layers",
                    },
                ]
            )
            fake_layers.downloads["https://fal.media/l/0.png"] = b"BG"
            fake_layers.downloads["https://fal.media/l/1.png"] = b"MID"
            fake_layers.downloads["https://fal.media/l/2.png"] = b"FG"

            layer_dir = Path(temp) / "nb3_layers"
            rec_layers = art_assets.decompose_layers(
                target_path=layer_dir,
                config=config,
                http=fake_layers,
                model="google/nano-banana-3/layer-decomposition",
                image_file=str(src),
                provider_options={
                    "layers": ["Clean sky background", "Midground temple", "Foreground hero"],
                    "resolution": "4K",
                    "thinking_level": "high",
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_layers["provider"], "fal")
            self.assertEqual(rec_layers["layer_count"], 2)
            self.assertEqual((layer_dir / "base.png").read_bytes(), b"BG")
            self.assertEqual((layer_dir / "layer_01.png").read_bytes(), b"MID")
            self.assertEqual((layer_dir / "layer_02.png").read_bytes(), b"FG")
            self.assertTrue((layer_dir / "layers.json").exists())
            self.assertTrue((layer_dir / "preview.html").exists())
            layer_body = fake_layers.calls[0][3]
            self.assertEqual(layer_body["layers"], ["Clean sky background", "Midground temple", "Foreground hero"])
            self.assertNotIn("num_layers", layer_body)

            with self.assertRaisesRegex(ValueError, "within \\[3, 6\\]"):
                art_assets.decompose_layers(
                    target_path=Path(temp) / "bad_layers",
                    config=config,
                    http=FakeHttp(),
                    model="google/nano-banana-3/layer-decomposition",
                    image_file=str(src),
                    provider_options={"num_layers": 2},
                    poll_interval=0,
                )

            # 2) Upsample (multi-image 8K webp)
            src2 = Path(temp) / "scene2.png"
            src2.write_bytes(b"SCENE2PNG")
            fake_up = FakeHttp()
            fake_up.json_queue.extend(
                [
                    {"request_id": "nb3-up"},
                    {"status": "COMPLETED"},
                    {
                        "images": [
                            {"url": "https://fal.media/up/1.webp"},
                            {"url": "https://fal.media/up/2.webp"},
                        ]
                    },
                ]
            )
            fake_up.downloads["https://fal.media/up/1.webp"] = b"UP1"
            fake_up.downloads["https://fal.media/up/2.webp"] = b"UP2"
            up_target = Path(temp) / "upscaled.webp"
            rec_up = art_assets.upsample_image(
                target_path=up_target,
                config=config,
                http=fake_up,
                image_files=[str(src), str(src2)],
                resolution="8K",
                output_format="webp",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_up["resolution"], "8K")
            self.assertEqual(up_target.read_bytes(), b"UP1")
            self.assertEqual((Path(temp) / "upscaled_2.webp").read_bytes(), b"UP2")

            with self.assertRaisesRegex(ValueError, "resolution must be one of"):
                art_assets.upsample_image(
                    target_path=Path(temp) / "bad_up.png",
                    config=config,
                    http=FakeHttp(),
                    image_file=str(src),
                    resolution="1K",
                    poll_interval=0,
                )

            # 3) Segment via remove_background (multi-object + marked image + centered)
            marked = Path(temp) / "marked.png"
            marked.write_bytes(b"MARKED")
            fake_seg = FakeHttp()
            fake_seg.json_queue.extend(
                [
                    {"request_id": "nb3-seg"},
                    {"status": "COMPLETED"},
                    {
                        "images": [
                            {"url": "https://fal.media/seg/cat.png"},
                            {"url": "https://fal.media/seg/hat.png"},
                        ],
                        "description": "Extracted 2 objects",
                    },
                ]
            )
            fake_seg.downloads["https://fal.media/seg/cat.png"] = b"CATRGBA"
            fake_seg.downloads["https://fal.media/seg/hat.png"] = b"HATRGBA"
            seg_target = Path(temp) / "cutout.png"
            rec_seg = art_assets.remove_background(
                target_path=seg_target,
                config=config,
                http=fake_seg,
                model="google/nano-banana-3/segment",
                image_file=str(src),
                provider_options={
                    "objects": ["orange cat", "straw hat"],
                    "marked_image_file": str(marked),
                    "placement": "centered",
                    "resolution": "4K",
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_seg["model"], "google/nano-banana-3/segment")
            self.assertEqual(seg_target.read_bytes(), b"CATRGBA")
            self.assertEqual((Path(temp) / "cutout_2.png").read_bytes(), b"HATRGBA")
            seg_body = fake_seg.calls[0][3]
            self.assertEqual(seg_body["objects"], ["orange cat", "straw hat"])
            self.assertEqual(seg_body["placement"], "centered")
            self.assertTrue(seg_body["marked_image_url"].startswith("data:image/png;base64,"))

            # 4) Dense perception (surface_normals & instance_segmentation)
            fake_dp = FakeHttp()
            fake_dp.json_queue.extend(
                [
                    {"request_id": "nb3-dp"},
                    {"status": "COMPLETED"},
                    {
                        "image": {"url": "https://fal.media/dp/normals.png", "content_type": "image/png"},
                        "task": "surface_normals",
                        "description": "Camera-space normals",
                    },
                ]
            )
            fake_dp.downloads["https://fal.media/dp/normals.png"] = b"NORMALMAP"
            dp_target = Path(temp) / "normals.png"
            rec_dp = art_assets.dense_perception(
                target_path=dp_target,
                config=config,
                http=fake_dp,
                image_file=str(src),
                task="surface_normals",
                prompt="Ignore minor paper creases",
                resolution="2K",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_dp["task"], "surface_normals")
            self.assertEqual(dp_target.read_bytes(), b"NORMALMAP")
            self.assertEqual(fake_dp.calls[0][3]["task"], "surface_normals")

            with self.assertRaisesRegex(ValueError, "task must be one of"):
                art_assets.dense_perception(
                    target_path=Path(temp) / "bad_dp.png",
                    config=config,
                    http=FakeHttp(),
                    image_file=str(src),
                    task="albedo",
                    poll_interval=0,
                )

    def test_nano_banana_3_manifest_preview_runner_and_cli(self):
        from art_assets_lib import cli as art_cli
        from art_assets_lib import preview as art_preview
        from art_assets_lib import runner as art_runner

        with tempfile.TemporaryDirectory() as temp:
            config = art_assets.default_config()
            config["fal"]["api_key"] = "fal-key"
            manifest_path = Path(temp) / "nb3-manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "logo-svg",
                                "type": "svg",
                                "use_case": "frontend-2d",
                                "step": "svg",
                                "prompt": "Minimalist geometric fox logo",
                                "target_path": "vectors/fox.svg",
                                "size": "2K",
                                "provider_options": {"aspect_ratio": "1:1", "thinking_level": "high"},
                            },
                            {
                                "id": "poster-up",
                                "type": "upsample",
                                "use_case": "frontend-2d",
                                "step": "upsample",
                                "target_path": "posters/poster-8k.png",
                                "size": "8K",
                                "format": "png",
                                "provider_options": {"image_url": "https://example.com/poster-2k.png"},
                            },
                            {
                                "id": "scene-depth",
                                "type": "dense-perception",
                                "use_case": "concept-art",
                                "step": "dense_perception",
                                "target_path": "maps/depth.png",
                                "provider_options": {
                                    "image_url": "https://example.com/scene.png",
                                    "task": "metric_depth",
                                    "resolution": "2K",
                                },
                            },
                            {
                                "id": "nb3-layers",
                                "type": "layer-decomposition",
                                "use_case": "concept-art",
                                "step": "layer_decomposition",
                                "target_path": "layers/out",
                                "provider_options": {
                                    "model": "google/nano-banana-3/layer-decomposition",
                                    "image_url": "https://example.com/scene.png",
                                    "num_layers": 5,
                                },
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            preview = art_preview.preview_manifest(manifest_path, config, output_root=temp)
            self.assertEqual(preview["count"], 4)
            by_id = {item["id"]: item["planned"] for item in preview["items"]}
            self.assertEqual(by_id["logo-svg"]["protocol"], "fal-svg")
            self.assertEqual(by_id["logo-svg"]["model"], "google/nano-banana-3/svg-layering")
            self.assertEqual(by_id["logo-svg"]["resolution"], "2K")
            self.assertEqual(by_id["poster-up"]["protocol"], "fal-upsample")
            self.assertEqual(by_id["poster-up"]["resolution"], "8K")
            self.assertEqual(by_id["scene-depth"]["protocol"], "fal-dense-perception")
            self.assertEqual(by_id["scene-depth"]["task_type"], "metric_depth")
            self.assertEqual(by_id["nb3-layers"]["provider"], "fal")
            self.assertEqual(by_id["nb3-layers"]["protocol"], "fal-layer-decomposition")

            text = art_preview.format_preview_text(preview)
            self.assertIn("google/nano-banana-3/svg-layering", text)
            self.assertIn("metric_depth", text)

            # Runner dispatch check
            calls = []
            orig_svg = art_runner.falai.generate_svg
            orig_up = art_runner.falai.upsample_image
            orig_dp = art_runner.falai.dense_perception
            orig_layers = art_runner.decompose_layers

            art_runner.falai.generate_svg = lambda prompt, target, cfg, **kw: calls.append(("svg", prompt, str(target), kw)) or {"ok": "svg"}
            art_runner.falai.upsample_image = lambda target, cfg, **kw: calls.append(("up", str(target), kw)) or {"ok": "up"}
            art_runner.falai.dense_perception = lambda target, cfg, **kw: calls.append(("dp", str(target), kw)) or {"ok": "dp"}
            art_runner.decompose_layers = lambda target, cfg, **kw: calls.append(("layers", str(target), kw)) or {"ok": "layers"}
            try:
                art_runner.run_manifest(manifest_path, config, output_root=temp, max_workers=1)
            finally:
                art_runner.falai.generate_svg = orig_svg
                art_runner.falai.upsample_image = orig_up
                art_runner.falai.dense_perception = orig_dp
                art_runner.decompose_layers = orig_layers

            self.assertEqual([c[0] for c in calls], ["svg", "up", "dp", "layers"])

            # CLI parsing check for new commands and flags
            cli_calls = []
            orig_cli_svg = art_cli.generate_svg
            orig_cli_up = art_cli.upsample_image
            orig_cli_dp = art_cli.dense_perception
            art_cli.generate_svg = lambda prompt, target, cfg, **kw: cli_calls.append(("svg", prompt, target, kw)) or {"ok": True}
            art_cli.upsample_image = lambda target, cfg, **kw: cli_calls.append(("up", target, kw)) or {"ok": True}
            art_cli.dense_perception = lambda target, cfg, **kw: cli_calls.append(("dp", target, kw)) or {"ok": True}
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    art_assets.main(
                        [
                            "generate-svg",
                            "--prompt",
                            "Vector badge",
                            "--target",
                            str(Path(temp) / "badge.svg"),
                            "--aspect-ratio",
                            "1:1",
                            "--resolution",
                            "2K",
                            "--thinking-level",
                            "high",
                            "--no-preview",
                        ]
                    )
                    art_assets.main(
                        [
                            "upsample-image",
                            "--target",
                            str(Path(temp) / "big.png"),
                            "--image-url",
                            "https://example.com/a.png",
                            "--resolution",
                            "8K",
                        ]
                    )
                    art_assets.main(
                        [
                            "dense-perception",
                            "--target",
                            str(Path(temp) / "seg.png"),
                            "--task",
                            "instance_segmentation",
                            "--target-object",
                            "car",
                            "--image-url",
                            "https://example.com/street.png",
                        ]
                    )
            finally:
                art_cli.generate_svg = orig_cli_svg
                art_cli.upsample_image = orig_cli_up
                art_cli.dense_perception = orig_cli_dp

            self.assertEqual(cli_calls[0][0], "svg")
            self.assertEqual(cli_calls[0][3]["resolution"], "2K")
            self.assertFalse(cli_calls[0][3]["save_preview"])
            self.assertEqual(cli_calls[1][0], "up")
            self.assertEqual(cli_calls[1][2]["resolution"], "8K")
            self.assertEqual(cli_calls[2][0], "dp")
            self.assertEqual(cli_calls[2][2]["task"], "instance_segmentation")
            self.assertEqual(cli_calls[2][2]["target_object"], "car")

    def test_new_fal_models_catalog_parity_and_defaults_preserved(self):
        from art_assets_lib import catalog

        repo_root = Path(__file__).resolve().parents[3]
        skill_cat = json.loads((repo_root / "skills/generate-art-assets/catalog.json").read_text(encoding="utf-8"))
        desktop_cat = json.loads((repo_root / "desktop/src/shared/catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(skill_cat, desktop_cat)

        def step_models(cat_id, step_id):
            return {m["model"] for m in catalog.step(cat_id, step_id)["models"]}

        # GPT Image 2.6 selectable across 2D, SVG, GIF, concept, skybox
        self.assertTrue(
            {
                "openai/gpt-image-2.6/flare/text-to-image",
                "openai/gpt-image-2.6/flare/edit",
                "openai/gpt-image-2.6/sunburst/text-to-image",
                "openai/gpt-image-2.6/sunburst/edit",
            }.issubset(step_models("frontend-2d", "image"))
        )
        self.assertIn("openai/gpt-image-2.6/flare/text-to-image", step_models("frontend-2d", "svg"))
        self.assertIn("openai/gpt-image-2.6/flare/text-to-image", step_models("frontend-2d", "gif"))
        self.assertIn("openai/gpt-image-2.6/flare/edit", step_models("frontend-2d", "gif"))
        self.assertIn("openai/gpt-image-2.6/flare/text-to-image", step_models("skybox", "image"))
        self.assertIn("bria/rmbg-3", step_models("frontend-2d", "cutout"))

        # 3D models & rigging
        expected_i23d = {
            "meshy/v7.5/image-to-3d",
            "meshy/v7.5/multi-image-to-3d",
            "tripo3d/h3.5/image-to-3d",
            "tripo3d/h3.5/multiview-to-3d",
            "hitem3d/hi3d/v3.0/image-to-3d",
            "hitem3d/hi3d/v3.0/multi-view-to-3d",
        }
        self.assertTrue(expected_i23d.issubset(step_models("scene-3d", "image_to_3d")))
        self.assertTrue(expected_i23d.issubset(step_models("model-3d", "image_to_3d")))
        self.assertTrue({"meshy/v7.5/text-to-3d", "tripo3d/h3.5/text-to-3d"}.issubset(step_models("model-3d", "text_to_3d")))
        self.assertIn("hyper3d/rigging", step_models("model-3d", "rig"))
        self.assertIn("hyper3d/rigging", step_models("model-3d", "rig_creature"))
        self.assertIn("hyper3d/rigging", step_models("model-3d", "animate"))

        # fal video models
        self.assertTrue(
            {
                "kling/v4/text-to-video",
                "kling/v4/image-to-video",
                "kling/v4/reference-to-video",
                "kling/v4/video-to-video/edit",
                "alibaba/happy-wan/prime/text-to-video",
                "alibaba/happy-wan/prime/image-to-video",
                "alibaba/happy-wan/prime/reference-to-video",
                "alibaba/happy-wan/prime/edit-video",
                "alibaba/happy-wan/prime/extend-video",
            }.issubset(step_models("video", "generate"))
        )

        # Existing defaults must stay untouched
        cfg = art_assets.default_config()
        self.assertEqual(catalog.resolve(cfg, "frontend-2d", "image")["model"], "rhart-image-g-2.5-official-token-flare-edit")
        self.assertEqual(catalog.resolve(cfg, "frontend-2d", "svg")["model"], "google/nano-banana-3/svg-layering")
        self.assertEqual(catalog.resolve(cfg, "frontend-2d", "gif")["model"], "rhart-image-g-2.6-official-token-flare-edit")
        self.assertEqual(catalog.resolve(cfg, "frontend-2d", "cutout")["model"], "background-removal")
        self.assertEqual(catalog.resolve(cfg, "scene-3d", "image_to_3d")["model"], "fal-ai/hunyuan3d-v3/image-to-3d")
        self.assertEqual(catalog.resolve(cfg, "model-3d", "rig_creature")["model"], "v2.5-20260210")
        self.assertEqual(catalog.resolve(cfg, "video", "generate")["model"], "doubao-seedance-2-5-260628")

    def test_gpt_image_26_text_edit_gif_and_svg(self):
        from art_assets_lib import falai

        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["fal"]["api_key"] = "fal-key"

            # 1) Text-to-image with custom WxH, quality=max, transparent bg
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"request_id": "gpt26-1"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/gpt26.png"}]},
                ]
            )
            fake.downloads["https://fal.media/gpt26.png"] = b"GPT26PNG"
            out = Path(temp) / "hero.png"
            rec = art_assets.generate_image(
                "Neon arcade cabinet icon",
                out,
                cfg,
                http=fake,
                model="openai/gpt-image-2.6/flare/text-to-image",
                size="1024x1536",
                quality="max",
                background="transparent",
                provider_options={"reasoning_effort": "high"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec["provider"], "fal")
            self.assertEqual(out.read_bytes(), b"GPT26PNG")
            body = fake.calls[0][3]
            self.assertEqual(body["image_size"], {"width": 1024, "height": 1536})
            self.assertEqual(body["quality"], "max")
            self.assertEqual(body["background"], "transparent")
            self.assertEqual(body["reasoning_effort"], "high")

            # 2) Edit with markup_image_url; combining mask_url + markup_image_url rejected
            fake_edit = FakeHttp()
            fake_edit.json_queue.extend(
                [
                    {"request_id": "gpt26-edit"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/gpt26_edit.png"}]},
                ]
            )
            fake_edit.downloads["https://fal.media/gpt26_edit.png"] = b"EDITED26"
            art_assets.generate_image(
                "Turn circled roof red",
                Path(temp) / "edited.png",
                cfg,
                http=fake_edit,
                model="openai/gpt-image-2.6/sunburst/edit",
                image_url="https://example.com/house.png",
                provider_options={"markup_image_url": "https://example.com/markup.png"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(fake_edit.calls[0][3]["markup_image_url"], "https://example.com/markup.png")
            self.assertEqual(fake_edit.calls[0][3]["image_urls"], ["https://example.com/house.png"])

            with self.assertRaisesRegex(ValueError, "cannot combine mask_url and markup_image_url"):
                art_assets.generate_image(
                    "Conflict",
                    Path(temp) / "bad.png",
                    cfg,
                    http=FakeHttp(),
                    model="openai/gpt-image-2.6/flare/edit",
                    image_url="https://example.com/a.png",
                    provider_options={
                        "mask_url": "https://example.com/m.png",
                        "markup_image_url": "https://example.com/k.png",
                    },
                    poll_interval=0,
                )

            # 3) GIF via fal.ai GPT Image 2.6
            fake_gif = FakeHttp()
            fake_gif.json_queue.extend(
                [
                    {"request_id": "gpt26-gif"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/spin.gif", "content_type": "image/gif"}]},
                ]
            )
            fake_gif.downloads["https://fal.media/spin.gif"] = b"GIF89aDATA"
            gif_out = Path(temp) / "spin.gif"
            gif_rec = falai.generate_gif(
                "Spinning gold coin",
                gif_out,
                cfg,
                http=fake_gif,
                endpoint="openai/gpt-image-2.6/flare/text-to-image",
                size="512x512",
                frame_count=12,
                frame_duration_ms=120,
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(gif_out.read_bytes(), b"GIF89aDATA")
            self.assertEqual(gif_rec["output_format"], "gif")
            gif_body = fake_gif.calls[0][3]
            self.assertEqual(gif_body["output_format"], "gif")
            self.assertEqual(gif_body["frame_count"], 12)
            self.assertEqual(gif_body["frame_duration_ms"], 120)

            # 4) SVG via fal.ai GPT Image 2.6
            fake_svg = FakeHttp()
            fake_svg.json_queue.extend(
                [
                    {"request_id": "gpt26-svg"},
                    {"status": "COMPLETED"},
                    {"images": [{"url": "https://fal.media/logo.svg", "content_type": "image/svg+xml"}]},
                ]
            )
            fake_svg.downloads["https://fal.media/logo.svg"] = b"<svg></svg>"
            svg_out = Path(temp) / "logo.svg"
            svg_rec = art_assets.generate_svg(
                "Flat geometric wolf crest",
                svg_out,
                cfg,
                http=fake_svg,
                model="openai/gpt-image-2.6/flare/text-to-image",
                provider_options={"svg_model": "gpt-6-astra"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(svg_out.read_bytes(), b"<svg></svg>")
            self.assertEqual(svg_rec["model"], "openai/gpt-image-2.6/flare/text-to-image")
            self.assertEqual(fake_svg.calls[0][3]["output_format"], "svg")
            self.assertEqual(fake_svg.calls[0][3]["svg_model"], "gpt-6-astra")

    def test_bria_rmbg_3_cutout_with_prompt_and_inference(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["fal"]["api_key"] = "fal-key"
            fake = FakeHttp()
            fake.json_queue.extend(
                [
                    {"request_id": "rmbg3-1"},
                    {"status": "COMPLETED"},
                    {"image": {"url": "https://fal.media/cutout.png", "content_type": "image/png"}},
                ]
            )
            fake.downloads["https://fal.media/cutout.png"] = b"RMBG3PNG"
            out = Path(temp) / "hero_cutout.png"
            rec = art_assets.remove_background(
                out,
                cfg,
                http=fake,
                model="bria/rmbg-3",
                image_url="https://example.com/hero.png",
                provider_options={"prompt": "keep only the main knight"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec["provider"], "fal")
            self.assertEqual(rec["model"], "bria/rmbg-3")
            self.assertEqual(out.read_bytes(), b"RMBG3PNG")
            self.assertTrue(fake.calls[0][2].endswith("/bria/rmbg-3"))
            self.assertEqual(fake.calls[0][3]["prompt"], "keep only the main knight")

    def test_meshy_v75_tripo_h35_and_hi3d_v30_3d_endpoints(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["fal"]["api_key"] = "fal-key"

            # 1) Meshy v7.5 multi-image-to-3d
            fake_m = FakeHttp()
            fake_m.json_queue.extend(
                [
                    {"request_id": "m75-1"},
                    {"status": "COMPLETED"},
                    {"model_glb": {"url": "https://fal.media/m75.glb"}},
                ]
            )
            fake_m.downloads["https://fal.media/m75.glb"] = b"MESHY75GLB"
            out_m = Path(temp) / "m75.glb"
            art_assets.generate_3d(
                "Cyber samurai",
                out_m,
                cfg,
                http=fake_m,
                model="meshy/v7.5/multi-image-to-3d",
                image_urls=["https://example.com/f.png", "https://example.com/b.png"],
                provider_options={"model_type": "standard", "geometry_resolution": "high", "enable_pbr": True, "target_polycount": 50000},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_m.read_bytes(), b"MESHY75GLB")
            self.assertTrue(fake_m.calls[0][2].endswith("/meshy/v7.5/multi-image-to-3d"))
            self.assertEqual(fake_m.calls[0][3]["image_urls"], ["https://example.com/f.png", "https://example.com/b.png"])
            self.assertEqual(fake_m.calls[0][3]["geometry_resolution"], "high")
            self.assertEqual(fake_m.calls[0][3]["model_type"], "standard")

            # 2) Tripo H3.5 multiview + text-to-3d (uses model_mesh output)
            fake_t = FakeHttp()
            fake_t.json_queue.extend(
                [
                    {"request_id": "t35-1"},
                    {"status": "COMPLETED"},
                    {"model_mesh": {"url": "https://fal.media/t35.glb"}},
                ]
            )
            fake_t.downloads["https://fal.media/t35.glb"] = b"TRIPO35GLB"
            out_t = Path(temp) / "t35.glb"
            art_assets.generate_3d(
                "Mech",
                out_t,
                cfg,
                http=fake_t,
                model="tripo3d/h3.5/multiview-to-3d",
                image_urls=["https://example.com/front.png", "https://example.com/left.png"],
                provider_options={"geometry_quality": "detailed", "texture_quality": "detailed", "pbr": True},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_t.read_bytes(), b"TRIPO35GLB")
            self.assertEqual(fake_t.calls[0][3]["geometry_quality"], "detailed")
            self.assertTrue(fake_t.calls[0][3]["pbr"])

            with self.assertRaisesRegex(ValueError, "requires 2 to 4 view images"):
                art_assets.generate_3d(
                    "Mech",
                    Path(temp) / "bad.glb",
                    cfg,
                    http=FakeHttp(),
                    model="tripo3d/h3.5/multiview-to-3d",
                    image_urls=["https://example.com/only_one.png"],
                    poll_interval=0,
                )

            # 3) Hi3D v3.0 multi-view-to-3d (positional image_urls mapped to front/left/back/right)
            fake_h = FakeHttp()
            fake_h.json_queue.extend(
                [
                    {"request_id": "hi3d-1"},
                    {"status": "COMPLETED"},
                    {"model_mesh": {"url": "https://fal.media/hi3d.glb"}},
                ]
            )
            fake_h.downloads["https://fal.media/hi3d.glb"] = b"HI3DV30GLB"
            out_h = Path(temp) / "hi3d.glb"
            art_assets.generate_3d(
                "Dragon statue",
                out_h,
                cfg,
                http=fake_h,
                model="hitem3d/hi3d/v3.0/multi-view-to-3d",
                image_urls=[
                    "https://example.com/front.png",
                    "https://example.com/left.png",
                    "https://example.com/back.png",
                    "https://example.com/right.png",
                ],
                provider_options={"resolution": "2048master", "enable_pbr": True},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_h.read_bytes(), b"HI3DV30GLB")
            h_body = fake_h.calls[0][3]
            self.assertEqual(h_body["front_image_url"], "https://example.com/front.png")
            self.assertEqual(h_body["left_image_url"], "https://example.com/left.png")
            self.assertEqual(h_body["back_image_url"], "https://example.com/back.png")
            self.assertEqual(h_body["right_image_url"], "https://example.com/right.png")
            self.assertEqual(h_body["resolution"], "2048master")

    def test_meshy_rigging_templates_and_hyper3d_rigging(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["fal"]["api_key"] = "fal-key"

            # 1) Meshy Rigging with include_fingers + skeleton_template
            fake_m = FakeHttp()
            fake_m.json_queue.extend(
                [
                    {"request_id": "rig-m"},
                    {"status": "COMPLETED"},
                    {"rigged_character_glb": {"url": "https://fal.media/rigged_ue5.glb"}},
                ]
            )
            fake_m.downloads["https://fal.media/rigged_ue5.glb"] = b"UE5RIG"
            out_m = Path(temp) / "ue5.glb"
            art_assets.rig(
                out_m,
                cfg,
                http=fake_m,
                model="fal-ai/meshy/rigging",
                model_url="https://example.com/char.glb",
                provider_options={"include_fingers": True, "skeleton_template": "ue5_mannequin"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_m.read_bytes(), b"UE5RIG")
            self.assertTrue(fake_m.calls[0][3]["include_fingers"])
            self.assertEqual(fake_m.calls[0][3]["skeleton_template"], "ue5_mannequin")

            # 2) Hyper3D Rigging for creature + animation_presets
            fake_h = FakeHttp()
            fake_h.json_queue.extend(
                [
                    {"request_id": "rig-h"},
                    {"status": "COMPLETED"},
                    {"model_mesh": {"url": "https://fal.media/wolf_rig.glb"}},
                ]
            )
            fake_h.downloads["https://fal.media/wolf_rig.glb"] = b"WOLFRIG"
            out_h = Path(temp) / "wolf.glb"
            art_assets.rig(
                out_h,
                cfg,
                http=fake_h,
                model="hyper3d/rigging",
                model_url="https://example.com/wolf.glb",
                bone_template="quadruped",
                provider_options={"skinning_method": "shell", "animation_presets": ["walk", "run"]},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_h.read_bytes(), b"WOLFRIG")
            self.assertTrue(fake_h.calls[0][2].endswith("/hyper3d/rigging"))
            self.assertEqual(fake_h.calls[0][3]["bone_template"], "quadruped")
            self.assertEqual(fake_h.calls[0][3]["animation_presets"], ["walk", "run"])

    def test_fal_video_kling_v4_and_happy_wan_prime(self):
        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["fal"]["api_key"] = "fal-key"

            # 1) Kling 4.0 text-to-video + HDR 4K
            fake_k = FakeHttp()
            fake_k.json_queue.extend(
                [
                    {"request_id": "kling-1"},
                    {"status": "COMPLETED"},
                    {"video": {"url": "https://fal.media/kling4.mp4", "content_type": "video/mp4"}},
                ]
            )
            fake_k.downloads["https://fal.media/kling4.mp4"] = b"KLING4MP4"
            out_k = Path(temp) / "kling.mp4"
            rec_k = art_assets.generate_video(
                "Drone flies through neon canyon at night",
                out_k,
                cfg,
                http=fake_k,
                model="kling/v4/text-to-video",
                resolution="4k",
                ratio="16:9",
                duration=12,
                provider_options={"hdr": True},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_k["provider"], "fal")
            self.assertEqual(rec_k["model"], "kling/v4/text-to-video")
            self.assertEqual(out_k.read_bytes(), b"KLING4MP4")
            self.assertEqual(fake_k.calls[0][3]["resolution"], "4k")
            self.assertTrue(fake_k.calls[0][3]["hdr"])

            # Kling 4.0 auto-routes base text-to-video -> image-to-video when first_frame is given
            fake_ki2v = FakeHttp()
            fake_ki2v.json_queue.extend(
                [
                    {"request_id": "kling-2"},
                    {"status": "COMPLETED"},
                    {"video": {"url": "https://fal.media/kling4_i2v.mp4"}},
                ]
            )
            fake_ki2v.downloads["https://fal.media/kling4_i2v.mp4"] = b"KI2V"
            art_assets.generate_video(
                "Camera dollies forward slowly",
                Path(temp) / "ki2v.mp4",
                cfg,
                http=fake_ki2v,
                model="kling/v4/text-to-video",
                first_frame="https://example.com/start.png",
                last_frame="https://example.com/end.png",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertTrue(fake_ki2v.calls[0][2].endswith("/kling/v4/image-to-video"))
            self.assertEqual(fake_ki2v.calls[0][3]["start_image_url"], "https://example.com/start.png")
            self.assertEqual(fake_ki2v.calls[0][3]["end_image_url"], "https://example.com/end.png")

            # Kling 4.0 rejects HDR on 720p
            with self.assertRaisesRegex(ValueError, "hdr=true requires resolution 1080p or 4k"):
                art_assets.generate_video(
                    "Bad HDR",
                    Path(temp) / "bad.mp4",
                    cfg,
                    http=FakeHttp(),
                    model="kling/v4/text-to-video",
                    resolution="720p",
                    provider_options={"hdr": True},
                    poll_interval=0,
                )

            # 2) HappyWan Prime auto-routing to extend-video + manifest preview
            fake_hw = FakeHttp()
            fake_hw.json_queue.extend(
                [
                    {"request_id": "hw-1"},
                    {"status": "COMPLETED"},
                    {"video": {"url": "https://fal.media/hw_ext.mp4"}, "duration": 10.0},
                ]
            )
            fake_hw.downloads["https://fal.media/hw_ext.mp4"] = b"HWEXT"
            out_hw = Path(temp) / "hw.mp4"
            rec_hw = art_assets.generate_video(
                "Continue camera orbit around the temple",
                out_hw,
                cfg,
                http=fake_hw,
                model="alibaba/happy-wan/prime/text-to-video",
                task_type="extend",
                reference_videos=["https://example.com/clip1.mp4"],
                resolution="1080p",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(out_hw.read_bytes(), b"HWEXT")
            self.assertTrue(fake_hw.calls[0][2].endswith("/alibaba/happy-wan/prime/extend-video"))
            self.assertEqual(fake_hw.calls[0][3]["video_url"], "https://example.com/clip1.mp4")
            self.assertEqual(rec_hw["duration"], 10.0)

            # Manifest preview when user switches video.generate to Kling 4.0
            from art_assets_lib.preview import preview_manifest

            cfg["use_cases"]["video"]["generate"] = {"provider": "fal", "model": "kling/v4/text-to-video"}
            manifest_path = Path(temp) / "manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "vid1",
                                "type": "video",
                                "use_case": "video",
                                "step": "generate",
                                "prompt": "Hero steps onto neon rooftop",
                                "target_path": "vid1.mp4",
                                "provider_options": {"resolution": "1080p", "duration": 8},
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            prev = preview_manifest(manifest_path, cfg, temp)
            planned = prev["items"][0]["planned"]
            self.assertEqual(planned["provider"], "fal")
            self.assertEqual(planned["model"], "kling/v4/text-to-video")
            self.assertEqual(planned["protocol"], "fal-video")
            self.assertEqual(planned["resolution"], "1080p")
            self.assertEqual(planned["duration"], 8)

    def test_runninghub_nb21_skybox_catalog_generation_and_preview(self):
        from art_assets_lib import catalog
        from art_assets_lib.preview import preview_manifest

        data = catalog.load_catalog()
        sky_models = catalog.models_for("skybox", "image", data)
        nb21 = catalog.find_model("skybox", "image", "runninghub", "rhart-image-n-nb21-official-text-to-image", data)
        self.assertIsNotNone(nb21)
        self.assertEqual(nb21["path"], "rhart-image-n-nb21-official/text-to-image")
        self.assertTrue(nb21.get("skybox"))
        self.assertEqual(catalog.default_model("skybox", "image", data)["model"], "fal-ai/nano-banana-2")

        # Verify desktop/src/shared/catalog.json is in sync with skill catalog.json when running from the monorepo
        desktop_catalog = Path(__file__).resolve().parents[3] / "desktop" / "src" / "shared" / "catalog.json"
        skill_catalog = Path(__file__).resolve().parents[1] / "catalog.json"
        if desktop_catalog.exists():
            self.assertEqual(desktop_catalog.read_text(encoding="utf-8"), skill_catalog.read_text(encoding="utf-8"))

        with tempfile.TemporaryDirectory() as temp:
            cfg = art_assets.default_config()
            cfg["runninghub"]["api_key"] = "rh-sky-key"
            cfg["use_cases"]["skybox"]["image"] = {
                "provider": "runninghub",
                "model": "rhart-image-n-nb21-official-text-to-image",
            }

            # 1) Skybox use-case defaults aspectRatio to 21:9 and resolution to 2k; omits edit-only fields
            fake_sky = FakeHttp()
            fake_sky.json_queue.extend(
                [
                    {
                        "taskId": "2013508786110730241",
                        "status": "RUNNING",
                        "errorCode": "",
                        "errorMessage": "",
                        "results": None,
                        "clientId": "c-1",
                        "promptTips": "{}",
                    },
                    {
                        "taskId": "2013508786110730241",
                        "status": "SUCCESS",
                        "errorCode": "",
                        "errorMessage": "",
                        "failedReason": {},
                        "results": [
                            {
                                "url": "https://rh-images.example/sky.png",
                                "nodeId": "2",
                                "outputType": "png",
                                "text": None,
                            }
                        ],
                    },
                ]
            )
            fake_sky.downloads["https://rh-images.example/sky.png"] = b"RHSKY"
            sky_target = Path(temp) / "sky.png"
            rec = art_assets.generate_image(
                prompt="Seamless 360 equirectangular twilight desert skybox panorama",
                target_path=sky_target,
                config=cfg,
                http=fake_sky,
                use_case="skybox",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec["provider"], "runninghub")
            self.assertEqual(rec["model"], "rhart-image-n-nb21-official-text-to-image")
            self.assertEqual(rec["resolution"], "2k")
            self.assertEqual(rec["aspect_ratio"], "21:9")
            self.assertEqual(sky_target.read_bytes(), b"RHSKY")

            submit_url = fake_sky.calls[0][2]
            submit_body = fake_sky.calls[0][3]
            self.assertEqual(
                submit_url,
                "https://www.runninghub.ai/openapi/v2/rhart-image-n-nb21-official/text-to-image",
            )
            self.assertEqual(
                submit_body,
                {
                    "prompt": "Seamless 360 equirectangular twilight desert skybox panorama",
                    "resolution": "2k",
                    "aspectRatio": "21:9",
                },
            )
            self.assertEqual(fake_sky.calls[1][2], "https://www.runninghub.ai/openapi/v2/query")
            self.assertEqual(fake_sky.calls[1][3], {"taskId": "2013508786110730241"})

            # 2) Explicit 4K (case-normalized), 4:1 ratio, thinking_level, and webhook_url
            fake_4k = FakeHttp()
            fake_4k.json_queue.extend(
                [
                    {"taskId": "rh-nb21-4k", "status": "QUEUED", "errorCode": ""},
                    {
                        "taskId": "rh-nb21-4k",
                        "status": "SUCCESS",
                        "errorCode": "",
                        "results": [{"url": "https://rh-images.example/sky4k.png", "outputType": "png"}],
                    },
                ]
            )
            fake_4k.downloads["https://rh-images.example/sky4k.png"] = b"RHSKY4K"
            sky_4k = Path(temp) / "sky4k.png"
            rec_4k = art_assets.generate_image(
                prompt="Neon cyberpunk city night skybox, ultra crisp",
                target_path=sky_4k,
                config=cfg,
                http=fake_4k,
                use_case="skybox",
                aspect_ratio="4:1",
                provider_options={
                    "resolution": "4K",
                    "thinking_level": "high",
                    "webhook_url": "https://example.com/webhook",
                },
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(rec_4k["resolution"], "4k")
            self.assertEqual(rec_4k["aspect_ratio"], "4:1")
            self.assertEqual(rec_4k["thinking_level"], "high")
            self.assertEqual(
                fake_4k.calls[0][3],
                {
                    "prompt": "Neon cyberpunk city night skybox, ultra crisp",
                    "resolution": "4k",
                    "aspectRatio": "4:1",
                    "thinkingLevel": "high",
                    "webhookUrl": "https://example.com/webhook",
                },
            )

            # 3) size="1k" with use_case="skybox" sets resolution="1k" while keeping 21:9 default
            fake_1k = FakeHttp()
            fake_1k.json_queue.extend(
                [
                    {"taskId": "rh-nb21-1k", "status": "RUNNING"},
                    {
                        "taskId": "rh-nb21-1k",
                        "status": "SUCCESS",
                        "results": [{"url": "https://rh-images.example/sky1k.png", "outputType": "png"}],
                    },
                ]
            )
            fake_1k.downloads["https://rh-images.example/sky1k.png"] = b"RHSKY1K"
            art_assets.generate_image(
                prompt="Sunny clouds panorama",
                target_path=Path(temp) / "sky1k.png",
                config=cfg,
                http=fake_1k,
                use_case="skybox",
                size="1k",
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(
                fake_1k.calls[0][3],
                {"prompt": "Sunny clouds panorama", "resolution": "1k", "aspectRatio": "21:9"},
            )

            # 4) Direct call by raw path without use_case omits aspectRatio when unset
            fake_direct = FakeHttp()
            fake_direct.json_queue.extend(
                [
                    {"taskId": "rh-nb21-direct", "status": "RUNNING"},
                    {
                        "taskId": "rh-nb21-direct",
                        "status": "SUCCESS",
                        "results": [{"url": "https://rh-images.example/direct.png", "outputType": "png"}],
                    },
                ]
            )
            fake_direct.downloads["https://rh-images.example/direct.png"] = b"RHDIRECT"
            art_assets.generate_image(
                prompt="Retro neon sign",
                target_path=Path(temp) / "direct.png",
                config=cfg,
                http=fake_direct,
                model="rhart-image-n-nb21-official/text-to-image",
                provider_options={"resolution": "1k", "thinking_level": "medium"},
                poll_interval=0,
                metadata_dir=Path(temp),
            )
            self.assertEqual(
                fake_direct.calls[0][3],
                {"prompt": "Retro neon sign", "resolution": "1k", "thinkingLevel": "medium"},
            )

            # 5) Validation errors & RunningHub v2 errorCode handling
            with self.assertRaises(ValueError):
                art_assets.generate_image(
                    prompt="Bad ratio skybox",
                    target_path=Path(temp) / "bad1.png",
                    config=cfg,
                    http=FakeHttp(),
                    use_case="skybox",
                    aspect_ratio="2:1",
                )
            with self.assertRaises(ValueError):
                art_assets.generate_image(
                    prompt="Bad resolution skybox",
                    target_path=Path(temp) / "bad2.png",
                    config=cfg,
                    http=FakeHttp(),
                    use_case="skybox",
                    provider_options={"resolution": "8k"},
                )
            with self.assertRaises(ValueError):
                art_assets.generate_image(
                    prompt="Bad thinking level",
                    target_path=Path(temp) / "bad3.png",
                    config=cfg,
                    http=FakeHttp(),
                    use_case="skybox",
                    provider_options={"thinking_level": "ultra"},
                )
            fake_err = FakeHttp()
            fake_err.json_queue.append(
                {"taskId": "", "status": "FAILED", "errorCode": "401", "errorMessage": "Invalid API Key"}
            )
            with self.assertRaises(RuntimeError):
                art_assets.generate_image(
                    prompt="Unauthorized request",
                    target_path=Path(temp) / "err.png",
                    config=cfg,
                    http=fake_err,
                    use_case="skybox",
                    poll_interval=0,
                )

            # 6) Manifest preview with RunningHub NB2.1 skybox (valid + invalid)
            manifest_path = Path(temp) / "sky_manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "sky_ok",
                                "type": "image",
                                "use_case": "skybox",
                                "size": "4k",
                                "prompt": "Equirectangular sunset sky",
                                "target_path": "sky_ok.png",
                                "provider_options": {"thinking_level": "medium"},
                            },
                            {
                                "id": "sky_bad",
                                "type": "image",
                                "use_case": "skybox",
                                "prompt": "Invalid ratio sky",
                                "target_path": "sky_bad.png",
                                "provider_options": {"aspect_ratio": "2:1"},
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )
            prev = preview_manifest(manifest_path, cfg, temp)
            ok_plan = prev["items"][0]["planned"]
            self.assertEqual(ok_plan["provider"], "runninghub")
            self.assertEqual(ok_plan["model"], "rhart-image-n-nb21-official-text-to-image")
            self.assertEqual(ok_plan["protocol"], "runninghub-image")
            self.assertEqual(ok_plan["resolution"], "4k")
            self.assertEqual(ok_plan["aspect_ratio"], "21:9")
            self.assertEqual(ok_plan["thinking_level"], "medium")
            self.assertNotIn("validation_error", ok_plan)

            bad_plan = prev["items"][1]["planned"]
            self.assertIn("validation_error", bad_plan)


def _queue_png(content):
    fake = FakeHttp()
    fake.json_queue.append({"data": [{"b64_json": base64.b64encode(content).decode("ascii")}]})
    return fake


def _http_error(status, message):
    body = json.dumps({"error": {"message": message}}).encode("utf-8")
    return urllib.error.HTTPError(
        "https://api.apiyi.com/v1/images/generations",
        status,
        "error",
        {},
        io.BytesIO(body),
    )


if __name__ == "__main__":
    unittest.main()
