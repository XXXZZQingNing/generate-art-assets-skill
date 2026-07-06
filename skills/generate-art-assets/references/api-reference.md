# API Reference

## Config

Plaintext config lives at `%USERPROFILE%/.generate-art-assets/config.json`. The user has already saved API keys when this skill is configured. Treat model and format values in this file as fallback defaults; agents should override them per business need.

```json
{
  "apiyi": {
    "api_key": "",
    "base_url": "https://api.apiyi.com",
    "image_model": "gemini-3-pro-image-preview"
  },
  "koukoutu": {
    "api_key": "",
    "background_model": "background-removal"
  },
  "meshy": {
    "api_key": "",
    "base_url": "https://api.meshy.ai",
    "ai_model": "latest",
    "target_formats": ["fbx", "glb"]
  },
  "output": {
    "default_dir": "%USERPROFILE%/.generate-art-assets/outputs"
  }
}
```

## APIYI image models

Routing rules, supported Nano ratios, and fallback behavior: [image-routing.md](image-routing.md).

`generate_image` auto-selects protocol from model id (`gemini-*` → Gemini; else → OpenAI Images). Both share `apiyi.api_key` and `apiyi.base_url`.

### OpenAI Images protocol

- Endpoint: `POST https://api.apiyi.com/v1/images/generations`
- Auth: `Authorization: Bearer <apiyi.api_key>`
- Required: `model`, `prompt`
- Useful options: `size`, `quality`, `output_format`
- `quality` is only sent when explicitly provided, so models that reject it (gpt-image-2-vip, seedream, flux) do not 400.
- Per-call override: `--model`, `--size`, `--quality`, `--output-format`, or manifest `provider_options`
- Response: `data[0].b64_json` or `data[0].url`
- Default timeout should be long: medium quality can take minutes.
- Do not request transparent background; use Koukoutu after generation.

### Gemini native image protocol (Nano Banana)

- Default model: `gemini-3-pro-image-preview`
- Endpoint: `POST https://api.apiyi.com/v1beta/models/{model}:generateContent`
- Auth: `Authorization: Bearer <apiyi.api_key>`
- Request: `contents[].parts[].text` + `generationConfig.responseModalities = ["TEXT","IMAGE"]`
- Response: `candidates[0].content.parts[].inlineData.data` (Base64)
- Sizing, ratios, fallback: [image-routing.md](image-routing.md)
- Stop on `finishReason` `PROHIBITED_CONTENT` or `SAFETY`; do not retry unchanged

## Koukoutu background-removal

- Create: `POST https://async.koukoutu.com/v1/create`
- Query: `POST https://async.koukoutu.com/v1/query`
- Auth: `X-API-Key: <koukoutu.api_key>`
- Required: `model_key=background-removal` plus one input: `image_url`, `image_file`, or `image_base64`
- Use `output_format=png` for game/UI cutouts.
- Stop on negative task state; do not poll forever.

## Meshy

- Base URL: `https://api.meshy.ai`
- Auth: `Authorization: Bearer <meshy.api_key>`
- Text to 3D: `/openapi/v2/text-to-3d`
- Image to 3D: `/openapi/v1/image-to-3d`
- Rigging: `/openapi/v1/rigging`
- Animation: `/openapi/v1/animations`
- Convert: `/openapi/v1/convert`
- Per-call override: `--ai-model`, `--target-formats`, or manifest `provider_options.ai_model` and `provider_options.target_formats`
- Always download generated URLs immediately; Meshy asset URLs are temporary.

## Retry Rules

- Retry 429 and transient 5xx with bounded exponential backoff.
- Do not retry unchanged 400, 401, content-policy failures, or invalid media URLs.
- For async tasks, stop on success, failure, cancellation, or a hard timeout.
