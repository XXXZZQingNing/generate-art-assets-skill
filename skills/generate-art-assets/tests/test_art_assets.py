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
        self.assertEqual(cat_ids, ["frontend-2d", "concept-art", "scene-3d", "model-3d", "skybox"])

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
