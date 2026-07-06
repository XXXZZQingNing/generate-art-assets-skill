import base64
import importlib.util
import json
import tempfile
import unittest
import urllib.parse
import urllib.request
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "art_assets.py"
SPEC = importlib.util.spec_from_file_location("art_assets", SCRIPT_PATH)
art_assets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(art_assets)
from art_assets_lib import runner as art_runner


class FakeHttp:
    def __init__(self):
        self.calls = []
        self.json_queue = []
        self.downloads = {}

    def request_json(self, method, url, headers=None, payload=None, timeout=120):
        self.calls.append(("json", method, url, payload))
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
            config["output"]["default_dir"] = str(Path(temp) / "generated")

            art_assets.save_config(config, config_path)
            loaded = art_assets.load_config(config_path)

            self.assertEqual(loaded["apiyi"]["image_model"], "gemini-3-pro-image-preview")
            self.assertEqual(loaded["meshy"]["target_formats"], ["fbx", "glb"])
            self.assertEqual(loaded["apiyi"]["api_key"], "apiyi-secret")

            redacted = art_assets.redact_secrets(loaded)
            self.assertEqual(redacted["apiyi"]["api_key"], "***")
            self.assertEqual(redacted["koukoutu"]["api_key"], "***")
            self.assertEqual(redacted["meshy"]["api_key"], "***")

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
            self.assertEqual(payload["size"], "1920x1080")
            self.assertEqual(payload["output_format"], "webp")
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
            self.assertEqual(payload["generationConfig"]["imageConfig"]["imageSize"], "4K")
            self.assertEqual(payload["generationConfig"]["imageConfig"]["aspectRatio"], "1:1")

    def test_generate_image_falls_back_to_gpt_image_for_irregular_ratio(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "banner.png"
            fake = FakeHttp()
            fake.json_queue.append(
                {"data": [{"b64_json": base64.b64encode(b"WIDE").decode("ascii")}]}
            )
            config = art_assets.default_config()
            config["apiyi"]["api_key"] = "secret"

            record = art_assets.generate_image(
                prompt="Ultra wide skinny banner",
                target_path=target,
                config=config,
                http=fake,
                size="1024x512",
                metadata_dir=Path(temp),
            )

            kind, method, url, payload = fake.calls[0]
            self.assertIn("/v1/images/generations", url)
            self.assertEqual(payload["model"], "gpt-image-2")
            self.assertEqual(payload["size"], "1024x512")
            self.assertEqual(target.read_bytes(), b"WIDE")
            self.assertEqual(record["model"], "gpt-image-2")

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
                self.assertIn("gemini-3-pro-image-preview", page)

                form = urllib.parse.urlencode(
                    {
                        "apiyi.api_key": "apiyi-secret",
                        "apiyi.base_url": "https://api.apiyi.com",
                        "apiyi.image_model": "gpt-image-2",
                        "koukoutu.api_key": "koukoutu-secret",
                        "koukoutu.background_model": "background-removal",
                        "meshy.api_key": "meshy-secret",
                        "meshy.base_url": "https://api.meshy.ai",
                        "meshy.ai_model": "latest",
                        "meshy.target_formats": "fbx,glb",
                        "output.default_dir": str(Path(temp) / "generated"),
                    }
                ).encode("utf-8")
                request = urllib.request.Request(url, data=form, method="POST")
                response = urllib.request.urlopen(request, timeout=5)
                self.assertEqual(response.status, 200)

                loaded = json.loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual(loaded["apiyi"]["api_key"], "apiyi-secret")
                self.assertEqual(loaded["meshy"]["target_formats"], ["fbx", "glb"])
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
            self.assertEqual(preview["items"][0]["planned"]["model"], "gpt-image-2")
            self.assertEqual(preview["items"][0]["planned"]["protocol"], "openai-images")
            self.assertEqual(preview["items"][1]["planned"]["model"], "gpt-image-2")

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


if __name__ == "__main__":
    unittest.main()
