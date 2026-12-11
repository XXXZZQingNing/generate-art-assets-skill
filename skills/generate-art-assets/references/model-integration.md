# 图像模型接入规格

这份文档给**其他软件直接调用这些图像模型**时用。它记录每个模型真正能发的字段、比例枚举、档位和自定义分辨率，不记录拍照亭的界面。

参数来自万鑫拍照亭已经落地的模型配置和请求组装：

- `src/shared/volcengine-models.ts`
- `src/shared/runninghub-models.ts`
- `src/shared/defaults.ts`（APIYI）
- `src/shared/cutout-providers.ts`
- 对应的 `src/main/services/*.ts`

Skill 的 CLI 只调用其中一部分。接入新软件时以本文的字段表为准，不要把 A 模型的 `quality`、`aspectRatio`、`resolution` 原样带到 B 模型。

## 组请求时的共同规则

1. 模型没声明的字段不要发。空字符串、`0`、`null` 表示“不发送”，不要把它们写进 JSON。
2. 枚举值必须落在该模型自己的列表里。非法值不要原样提交。
3. 参考图数量超过上限时截断，不要指望接口自己丢掉多余的图。
4. 返回的图片 URL 都是临时链接（RunningHub 结果约 24 小时失效，上传链接约 1 天失效）。拿到后立刻下载保存。
5. 鉴权失败不一定是 HTTP 401。RunningHub 常以 HTTP 200 返回 `APIKEY_USER_NOT_FOUND` / `HEADER_API_KEY_NOT_FOUND`，而且这些图像接口要求**企业级共享 API Key**。

---

## 1. 火山方舟 Seedream

### 1.1 公共协议

| 项 | 值 |
| --- | --- |
| Base URL | `https://ark.cn-beijing.volces.com/api/v3` |
| 生图 | `POST /images/generations` |
| 鉴权探测 | `GET /models` |
| 鉴权 | `Authorization: Bearer <ARK_API_KEY>` |
| Content-Type | `application/json` |
| 调用方式 | 同步。超时按模型：4.0 / 4.5 / 5.0 Flash 为 180 秒，5.0 Lite / 5.0 Pro 为 240 秒 |

请求体公共字段：

| 字段 | 何时发送 | 说明 |
| --- | --- | --- |
| `model` | 始终 | 用下面的正式 Model ID，不要用别名 |
| `prompt` | 始终 | 文生图或编辑指令 |
| `size` | 始终 | 档位字符串（`1K` / `1.5K` / `2K` / `3K` / `4K`）或像素 `宽x高`。大小写按本文，`2K` 不是 `2k` |
| `response_format` | 始终 | 建议 `b64_json`。也可以用默认的 `url`，但 URL 是临时的 |
| `watermark` | 始终 | 布尔值。去掉水印发 `false` |
| `image` | 有参考图时 | 1 张发字符串，多张发字符串数组。值为 HTTPS URL 或 `data:image/...;base64,...` |
| `output_format` | 仅 5.0 Lite / Pro / Flash / 5.5 | `png` 或 `jpeg`（5.5 默认 `png`）。4.0 和 4.5 **不要发**。图层拆分时仅控制底图格式，图层恒为 `png` |
| `background` | 仅图片生成场景（5.5 / 5.0 Pro / 5.0 Flash） | 5.5：`auto`（默认）/ `transparent`（原生 RGBA）/ `opaque`（多轮编辑推荐）。`transparent` 时 `output_format` 必须为 `png`。**图层拆分场景不要发，传了会报错** |
| `layer_decomposition` | 仅图层拆分场景（5.5 / 5.0 Pro / 5.0 Flash） | 设为 `true` 开启图层拆分；仅支持单张 PNG/JPEG 输入图，`size` 仅支持 `auto` / `1K` / `1.5K` / `2K` |
| `layer_decomposition_options` | 仅 5.5 图层拆分场景 | `{ "max_images": 2..100, "text_recognition": true\|false }`；`max_images` 默认 30（1 底图 + 最多 99 图层），`text_recognition` 为规整文字图层返回富文本 OCR |
| `sequential_image_generation` | 仅 4.0 / 4.5 / 5.0 Lite，且只要一张图时 | 固定 `"disabled"`。5.0 Pro、5.0 Flash 和 5.5 **不要发**，会拒 |
| `tools` | 仅 5.0 Lite 且需要联网时 | `[{ "type": "web_search" }]`。其他型号不要发 |
| `stream` | 不要发 | Pro / Flash 不支持流式出图 |

成功时读 `data[].b64_json` 或 `data[].url`。业务错误可能在顶层 `error.message`，也可能在 `data[0].error.message`。

### 1.2 六个型号差在哪

| 变体 | 发给接口的 `model` | 档位 `size` | 自定义总像素 | 参考图上限 | `output_format` | 原生 RGBA (`background`) | 图层拆分 / 富文本 OCR | 组图字段 | 联网搜索 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seedream 4.0 | `doubao-seedream-4-0-250828` | `1K` `2K` `4K` | 921,600 – 16,777,216 | 14 | 不支持 | 不支持 | 不支持 | 可发 `disabled` | 不支持 |
| Seedream 4.5 | `doubao-seedream-4-5-251128` | `2K` `4K` | 3,686,400 – 16,777,216 | 14 | 不支持 | 不支持 | 不支持 | 可发 `disabled` | 不支持 |
| Seedream 5.0 Lite | `doubao-seedream-5-0-lite-260128` | `2K` `3K` `4K` | 3,686,400 – 16,777,216 | 14 | `png` / `jpeg` | 不支持 | 不支持 | 可发 `disabled` | 可发 `tools` |
| Seedream 5.0 Pro | `doubao-seedream-5-0-pro-260628` | `1K` `1.5K` `2K` | 921,600 – 4,624,220 | 10 | `png` / `jpeg` | 仅单张带透明通道 PNG 图生图 | 1 底图 + 最多 16 图层 | **不要发** | **不要发** |
| Seedream 5.0 Flash | `doubao-seedream-5-0-flash-260915` | `1K` `1.5K` `2K` | 921,600 – 4,624,220 | 10 | `png` / `jpeg` | 仅单张带透明通道 PNG 图生图 | 1 底图 + 最多 16 图层 | **不要发** | **不要发** |
| Seedream 5.5 | `doubao-seedream-5-5-261028` | `1K` `1.5K` `2K` | 921,600 – 8,294,400（16:9 最高 `3840x2160`） | 10 | `png`（默认） / `jpeg` | 文生图 + 最多 10 张参考图（无需透明通道），`auto` / `transparent` / `opaque` | 1 底图 + 最多 99 图层，`max_images` 2–100 + `text_recognition` 富文本 OCR | **不要发** | **不要发** |

可识别的别名（解析用，请求里仍发正式 ID）：

- 4.0：`doubao-seedream-4.0`、`doubao-seedream-4-0`、`seedream-4.0`
- 4.5：`doubao-seedream-4.5`、`doubao-seedream-4-5`、`seedream-4.5`
- Lite：`doubao-seedream-5.0-lite`、`doubao-seedream-5-0-lite`、`doubao-seedream-5-0-260128`、`seedream-5.0-lite`
- Pro：`doubao-seedream-5.0-pro`、`doubao-seedream-5-0-pro`、`seedream-5.0-pro`
- Flash：`doubao-seedream-5.0-flash`、`doubao-seedream-5-0-flash`、`seedream-5.0-flash`
- 5.5：`doubao-seedream-5.5`、`doubao-seedream-5-5`、`seedream-5.5`（也支持推理接入点 `ep-...`）

默认像素：4.0 / 4.5 / Lite 用 `1728x2304`；Pro / Flash 用 `1776x2368`。这两张都是竖版 3:4，但属于两套不同的像素表，不能混用。

**Seedream 5.0 Pro 和 Flash 最高只到 2K。** 不要发 `3K`、`4K`，也不要发总像素超过 4,624,220 的 `宽x高`（大约就是 2K 这一档的上限）。`1.5K` 与 `1K` 同价，画质更好；用档位而不是像素时，比例要写进提示词，具体像素由模型决定。

### 1.3 推荐像素表

自定义像素只要落在该型号的总像素区间、且长短边不超过 16:1，就可以发。下面这些是文档推荐值，优先用它们。

**Pro / Flash 的 1K**（16:9 是 `1424x800`，不是 4.0 的 `1280x720`）：

| 比例 | 像素 |
| --- | --- |
| 1:1 | `1024x1024` |
| 4:3 | `1152x864` |
| 3:4 | `864x1152` |
| 16:9 | `1424x800` |
| 9:16 | `800x1424` |
| 3:2 | `1248x832` |
| 2:3 | `832x1248` |
| 21:9 | `1568x672` |

**Pro / Flash 的 1.5K：**

| 比例 | 像素 |
| --- | --- |
| 1:1 | `1536x1536` |
| 4:3 | `1792x1344` |
| 3:4 | `1344x1792` |
| 16:9 | `2048x1152` |
| 9:16 | `1152x2048` |
| 3:2 | `1872x1248` |
| 2:3 | `1248x1872` |
| 21:9 | `2352x1008` |

**Pro / Flash 的 2K**（3:4 是 `1776x2368`，不是 4.5 / Lite 的 `1728x2304`）：

| 比例 | 像素 |
| --- | --- |
| 1:1 | `2048x2048` |
| 4:3 | `2368x1776` |
| 3:4 | `1776x2368` |
| 16:9 | `2816x1584` |
| 9:16 | `1584x2816` |
| 3:2 | `2496x1664` |
| 2:3 | `1664x2496` |
| 21:9 | `3136x1344` |

**4.0 的 1K**（只给 4.0 用）：

| 比例 | 像素 |
| --- | --- |
| 1:1 | `1024x1024` |
| 4:3 | `1152x864` |
| 3:4 | `864x1152` |
| 16:9 | `1280x720` |
| 9:16 | `720x1280` |
| 3:2 | `1248x832` |
| 2:3 | `832x1248` |
| 21:9 | `1512x648` |

**4.0 / 4.5 / Lite 共用的 2K**（4:3 是 `2304x1728`，不要拿去给 Pro / Flash）：

| 比例 | 像素 |
| --- | --- |
| 1:1 | `2048x2048` |
| 4:3 | `2304x1728` |
| 3:4 | `1728x2304` |
| 16:9 | `2848x1600` |
| 9:16 | `1600x2848` |
| 3:2 | `2496x1664` |
| 2:3 | `1664x2496` |
| 21:9 | `3136x1344` |

**仅 Lite 的 3K：**

| 比例 | 像素 |
| --- | --- |
| 1:1 | `3072x3072` |
| 4:3 | `3456x2592` |
| 3:4 | `2592x3456` |
| 16:9 | `4096x2304` |
| 9:16 | `2304x4096` |
| 3:2 | `3744x2496` |
| 2:3 | `2496x3744` |
| 21:9 | `4704x2016` |

**4.0 / 4.5 / Lite 共用的 4K。Pro / Flash 不能用：**

| 比例 | 像素 |
| --- | --- |
| 1:1 | `4096x4096` |
| 4:3 | `4704x3520` |
| 3:4 | `3520x4704` |
| 16:9 | `5504x3040` |
| 9:16 | `3040x5504` |
| 3:2 | `4992x3328` |
| 2:3 | `3328x4992` |
| 21:9 | `6240x2656` |

### 1.4 自定义分辨率

`size` 写成 `宽x高`，宽和高都是正整数。Seedream **不要求** 16 的倍数（那是 GPT Image / Image 2.6 的规则）。

合法条件，任一不满足就不要提交：

- 总像素 `宽 * 高` 落在该型号的 `customPixelMin`–`customPixelMax`（见 1.2）
- `max(宽, 高) / min(宽, 高) <= 16`
- 4.5 和 Lite 的下限 3,686,400 就是 `2560x1440` 的像素量，小于这个的自定义尺寸会被拒
- Pro / Flash 的上限 4,624,220，超过就超出 2K

档位和像素二选一。`size: "2K"` 是档位；`size: "1776x2368"` 是精确像素。

### 1.5 请求示例

Pro，竖版 3:4，精确到 2K 像素，只要一张、不要水印：

```json
{
  "model": "doubao-seedream-5-0-pro-260628",
  "prompt": "棚拍人像，浅灰背景",
  "size": "1776x2368",
  "response_format": "b64_json",
  "watermark": false,
  "output_format": "png",
  "image": "data:image/jpeg;base64,..."
}
```

这段请求里没有 `sequential_image_generation`，也没有 `tools`。

4.5 用共用 2K 的 3:4，并显式关掉组图：

```json
{
  "model": "doubao-seedream-4-5-251128",
  "prompt": "棚拍人像，浅灰背景",
  "size": "1728x2304",
  "response_format": "b64_json",
  "watermark": false,
  "sequential_image_generation": "disabled",
  "image": "data:image/jpeg;base64,..."
}
```

4.5 不要加 `output_format`。

Lite 开联网搜索：

```json
{
  "model": "doubao-seedream-5-0-lite-260128",
  "prompt": "根据今天的天气画一张街拍",
  "size": "2K",
  "response_format": "b64_json",
  "watermark": false,
  "output_format": "jpeg",
  "sequential_image_generation": "disabled",
  "tools": [{ "type": "web_search" }]
}
```

---

## 2. RunningHub 图像模型

### 2.1 公共协议

| 项 | 值 |
| --- | --- |
| Base URL | `https://www.runninghub.ai/openapi/v2` |
| 提交 | `POST /openapi/v2/{path}`，`path` 见各模型 |
| 轮询 | `POST /openapi/v2/query`，body `{ "taskId": "<id>" }`，每 3 秒一次 |
| 上传参考图 | `POST /openapi/v2/media/upload/binary`，multipart 字段名 `file` |
| 鉴权 | `Authorization: Bearer <企业级共享 API Key>` |
| 生成超时 | 调用方自己限制。拍照亭默认 90 秒，允许范围 15–600 秒。模型定义里的 `timeoutMs` 是 600 秒上限 |

任务状态：`QUEUED`、`RUNNING`、`SUCCESS`、`FAILED`。成功后取 `results[].url`，按 `outputType` 判断 `png` / `jpeg` / `webp` / `gif`。`errorMessage` 或非 0 的 `code` 都是失败；鉴权类文案即使 HTTP 200 也要当失败。

参考图两种传法，由调用方选择，不要两种混在一个字段里：

- `base64`：`data:{mime};base64,...`
- `upload`：先上传，把返回的 `data.download_url` 放进参考图字段。这个链接大约 1 天有效

参考图字段默认叫 `imageUrls`，值始终是数组。Grok Imagine 例外，字段名是 `imageUrl`，值仍然是数组。不要改成附录里的 `images`。

### 2.2 Image 2.6（`rhart-image-g-2.6-official-token/flare/edit`）

模型 ID：`rhart-image-g-2.6-official-token-flare-edit`。

**这个接口没有 `aspectRatio`，也没有 `resolution`。** 比例和清晰度都写进 `size`：`auto`，或 `宽x高`。不要发送 `resolution`、`aspectRatio`、`maskUrl`、`markupUrl`。

| 项 | 值 |
| --- | --- |
| 参考图 | 1–16 张，每张 50 MB |
| 提示词 | 2–32000 字 |
| `quality` | `auto` `low` `medium` `high` `xhigh` `max` |
| `complexity` | `low` `medium` `high`。留空则**整个字段不发** |
| `background` | `auto` `transparent` `opaque` |
| `outputFormat` | `png` `jpeg` `webp` `gif` |
| `transparent` | 只允许 `png` / `webp`。`jpeg` 或 `gif` 时把背景改回 `auto` |
| `outputCompression` | 仅 `jpeg` / `webp`，整数 0–100。`0` 合法。未设置则不发。`png` / `gif` 不发 |

静图预设（可直接作为 `size`）：

| `size` | 用途 |
| --- | --- |
| `auto` | 不指定，由接口决定 |
| `1024x1024` | 方形 1:1 |
| `1024x1536` | 竖版 2:3 |
| `1536x1024` | 横版 3:2 |
| `1152x2048` | 竖版 9:16 |
| `2048x1152` | 横版 16:9 |
| `1536x2048` | 竖版 3:4 |
| `2048x1536` | 横版 4:3 |
| `2048x2048` | 方形 1:1 |
| `960x960` | 方形；按 9 帧 GIF 刚好顶到像素上限 |
| `512x512` | 只适合 GIF。静图总像素不够，会被拒 |
| `3840x2160` | 横版 16:9，实验尺寸 |
| `2160x3840` | 竖版 9:16，实验尺寸 |

总像素高于 `2560 * 1440` 的尺寸官方标为实验，仍然可以提交。

自定义 `宽x高`（静图）必须同时满足：

- 宽和高都是正整数，且都是 **16 的倍数**
- 单边不超过 **3840**
- 长短边比例在 **1:3 到 3:1**（`max / min <= 3`）
- 总像素 **655,360 – 8,294,400**（约 0.65MP–8.3MP）

GIF（`outputFormat: "gif"`）用另一套像素预算：

- 不设单帧下限
- `1024x1024`、`1536x1024`、`1024x1536` **不能用于 GIF**
- `宽 * 高 * 帧数 <= 8,294,400`
- `frameCount`：2–16 的整数。不发时上游默认 **9** 帧，校验像素时按实际会发出去的帧数（缺省按 9）
- `frameDurationMs`：20–2000，按 10 毫秒取整。不发时上游默认 **200**
- `512x512` 可以做 GIF；`960x960` 在默认 9 帧时刚好用满 8,294,400

静图示例（16:9，不要带 `aspectRatio`）：

```json
{
  "prompt": "横版海报，夜景霓虹",
  "imageUrls": ["data:image/jpeg;base64,..."],
  "size": "2048x1152",
  "quality": "high",
  "background": "auto",
  "outputFormat": "png"
}
```

GIF 示例：

```json
{
  "prompt": "角色眨眼，循环动画",
  "imageUrls": ["data:image/png;base64,..."],
  "size": "512x512",
  "outputFormat": "gif",
  "background": "auto",
  "quality": "high",
  "frameCount": 9,
  "frameDurationMs": 200
}
```

如果产品侧只有比例、没有像素，先在本地映射成 `size` 再请求。一组可用的 2K 映射：

| 比例 | 建议 `size` |
| --- | --- |
| 1:1 | `2048x2048` |
| 2:3 | `1360x2048` |
| 3:2 | `2048x1360` |
| 3:4 | `1536x2048` |
| 4:3 | `2048x1536` |
| 4:5 | `1632x2048` |
| 5:4 | `2048x1632` |
| 9:16 | `1152x2048` |
| 16:9 | `2048x1152` |
| 21:9 | `2048x864` |

映射结果仍要过上面的自定义尺寸校验。

### 2.3 其他 RunningHub 图像模型

下面每个模型只列出**会发送**的字段。没写的字段不要出现在 body 里。

比例枚举：

| 名称 | 取值 |
| --- | --- |
| 官转全量 | `1:1` `1:2` `2:1` `1:3` `3:1` `2:3` `3:2` `3:4` `4:3` `4:5` `5:4` `9:16` `16:9` `21:9` `9:21` |
| Flare 低价图生图 | `1:1` `2:3` `3:2` `4:5` `5:4` `4:3` `3:4` `16:9` `9:16` `21:9`（没有 `1:2` `2:1` `1:3` `3:1` `9:21`） |
| Nano Banana 2 | `1:1` `16:9` `9:16` `4:3` `3:4` `3:2` `2:3` `5:4` `4:5` `21:9` `1:4` `4:1` `1:8` `8:1` |
| Nano Banana 2 Lite | 上面那组再加上 `auto` |
| Nano Banana Pro Ultra | `1:1` `3:2` `2:3` `3:4` `4:3` `4:5` `5:4` `9:16` `16:9` `21:9` |
| Grok Imagine | `auto` `1:1` `16:9` `9:16` `4:3` `3:4` `3:2` `2:3`（没有 `21:9` `4:5` `5:4`） |

| 模型 ID | `path` | 参考图 | 会发送的字段 |
| --- | --- | --- | --- |
| `rhart-image-g-2.5-official-token-flare-edit` | `rhart-image-g-2.5-official-token/flare/edit` | 最多 16 张 | `resolution`：`1k` `2k` `4k`。`aspectRatio`：官转全量，空值不发（跟随输入图）。`quality`：`auto` `low` `medium` `high` `xhigh` `max`。`background`：`auto` `transparent` `opaque`。`outputFormat`：`png` `jpeg` `webp` |
| `rhart-image-g-2.5-official-token-sunburst-edit` | `rhart-image-g-2.5-official-token/sunburst/edit` | 1–16 张，每张 50 MB。提示词 2–32000 字 | 字段与 Flare 官转编辑相同。没有遮罩时不发 `maskUrl` |
| `rhart-image-g-2.5-flare-image-to-image` | `rhart-image-g-2.5/flare/image-to-image` | 最多 10 张，每张 50 MB。提示词 1–20000 字 | **只发** `imageUrls`、`prompt`、`resolution`（`1k` `2k` `4k`）、`aspectRatio`（Flare 低价枚举，空值不发）。不发 quality / background / outputFormat |
| `rhart-image-g-2-official-image-to-image` | `rhart-image-g-2-official/image-to-image` | 1–10 张，每张 50 MB。提示词 1–20000 字 | `resolution`：`1k` `2k` `4k`。`aspectRatio`：官转全量，空值不发。`quality` 只有 `low` `medium` `high`。不发 background，不发 outputFormat |
| `rhart-image-n-g31-flash-image-to-image` | `rhart-image-n-g31-flash/image-to-image` | 最多 10 张 JPG/PNG，每张 30 MB。提示词 1–20000 字 | 只发 `resolution`（`1k` `2k` `4k`）和 `aspectRatio`（Nano Banana 2 枚举）。空比例不发，接口默认 `9:16`。低价渠道 |
| `rhart-image-n-g31-flash-official-image-to-image` | `rhart-image-n-g31-flash-official/image-to-image` | 最多 14 张 JPG/PNG，每张 10 MB | 字段与上一行相同，只是张数和单张大小不同 |
| `rhart-image-n-g31-flash-lite-official-image-to-image` | `rhart-image-n-g31-flash-lite-official/image-to-image` | 最多 4 张，每张 10 MB | **只发 `aspectRatio`**，枚举含 `auto`。不发 `resolution`。空值或非法值回退为 `auto` |
| `rhart-image-n-pro-official-edit-ultra` | `rhart-image-n-pro-official/edit-ultra` | 最多 10 张，每张 10 MB | `resolution` 只有 `4k` `8k`。`aspectRatio` 用 Pro Ultra 那一组，空值不发 |
| `rhart-imagine-image-quality-edit` | `rhart-imagine-image-quality/edit` | 最多 3 张，每张 10 MB。字段名是 `imageUrl` | `aspectRatio`：Grok 枚举。`resolution`：`1k` `2k`。`outputFormat`：`jpeg` `png` `webp`。`numImages` 固定 `"1"` |
| `alibaba-wan-2.7-image-edit` | `alibaba/wan-2.7/image-edit` | 1–9 张，每张 10 MB | 可选 `width`、`height`，整数，各自 512–4096。留空则不发，接口默认 1024。没有 `aspectRatio` |
| `dola-seedream-5.0-flash-image-to-image` | `dola-Seedream-5.0-flash/image-to-image`（注意路径里的大小写） | 1–10 张，每张 30 MB。提示词 5–5000 字 | 默认发 `resolution`：`1k` `1.5k` `2k`，以及 `outputFormat`：`jpeg` `png`。宽和高**都填了**时改为只发整数 `width`、`height`（240–8192），**不再发 `resolution`**。只填一边则仍走 resolution |
| `rhart-image-n-nb21-official-text-to-image` | `rhart-image-n-nb21-official/text-to-image` | 无（纯文生图）。提示词 1–20000 字 | **只发** `prompt`、`resolution`（必填：`1k` `2k` `4k`）、可选 `aspectRatio`（Nano Banana 2 枚举，含 `21:9` `4:1` `8:1`；天空盒场景未指定时默认 `21:9`）、可选 `thinkingLevel`（`minimal` `medium` `high`）。不发 `imageUrls` / `outputFormat` / `quality` / `background` |

`resolution` 非法时优先回退 `2k`（Pro Ultra 没有 `2k`，回退到它自己的第一项 `4k`）。`quality` 非法时：枚举里有 `auto` 用 `auto`，否则用 `medium`，再否则用第一项。

RunningHub 上的 Seedream 5.0 Flash 最高也是 `2k`。要 3K/4K 必须走火山方舟的 4.0 / 4.5 / Lite，不能走这条 path。

### 2.4 抠图工作流

与生图共用 RunningHub Key，只换提交地址。

1. `POST /openapi/v2/media/upload/binary`，取 `data.fileName`（没有 fileName 时才退回 `download_url`）。工作流节点要的是文件名，不是图片地址。
2. `POST /openapi/v2/run/ai-app/1873566699474571266`
3. 用同一个 `/query` 轮询，然后立刻下载结果。

```json
{
  "nodeInfoList": [
    { "nodeId": "3", "fieldName": "image", "fieldValue": "<fileName>", "description": "Upload image" }
  ],
  "instanceType": "default",
  "usePersonalQueue": "false"
}
```

---

## 3. APIYI

| 项 | 值 |
| --- | --- |
| Base URL | `https://api.apiyi.com` |
| GPT Image | `POST /v1/images/edits`，`multipart/form-data` |
| Nano Banana（Gemini） | `POST /v1beta/models/{model}:generateContent`，JSON |
| 鉴权 | `Authorization: Bearer <API_KEY>`。Gemini 再加 `x-goog-api-key` |

GPT Image 的 `image` 字段重复多次，一张图一个 part。不要收成数组。

### 3.1 四条 GPT Image 渠道

渠道由模型 ID 后缀决定：`-all` 是 ChatGPT 逆向，`-vip` 是 Firefly 逆向，`gpt-image-1` / `gpt-image-1.5` 是旧版，其余官转。

| 渠道 | 代表模型 | 能发的表单字段 | 张数 / 超时 |
| --- | --- | --- | --- |
| 官转 | `gpt-image-2.5-flare`、`gpt-image-2.5-sunburst`、带日期的快照、`gpt-image-2`、`gpt-image-2-2026-04-21` | `model`、`prompt`、可选 `size`、可选 `quality`、`output_format`（`png` / `jpeg` / `webp`）。2.5 的 quality 含 `xhigh` `max`；Image 2 只有 `auto` `low` `medium` `high` | 16 张，600 秒 |
| 旧版 | `gpt-image-1.5`、`gpt-image-1` | 同上，但 `size` 只有旧版三档，quality 没有 `xhigh` / `max` | 16 张，300 秒 |
| ChatGPT 逆向 | `gpt-image-2.5-all`、`gpt-image-2-all` | `model`、`prompt`、`response_format=b64_json`。**没有 size、没有 quality**。比例写进提示词前缀 | 10 张，300 秒 |
| Firefly 逆向 | `gpt-image-2-vip`、`gpt-image-2.5-sunburst-vip`、`gpt-image-2.5-flare-vip` | `model`、`prompt`、`response_format=b64_json`、可选 `size`（必须是下面 30 档之一）、可选 `quality`。不在 30 档内的尺寸直接丢掉，不要改写成自定义像素 | 10 张，360 秒 |

`gpt-image-2.5-vip` 发送前改写成 `gpt-image-2.5-sunburst-vip`。2.5 的两个 VIP 上游不可用时，可以改打同价的 `gpt-image-2-vip`。

`quality=auto` 不发送该字段。

**官转 `size` 预设：** `auto`、`1024x1024`、`1536x1024`、`1024x1536`、`2048x2048`、`2048x1152`、`3840x2160`、`2160x3840`。`auto` 不发送 `size`。

**官转自定义尺寸**（只有官转允许，规则和 Image 2.6 静图相同）：

- 两边都是 16 的倍数
- 单边不超过 3840
- 长短边不超过 3:1
- 总像素 655,360 – 8,294,400
- 总像素高于 `2560 * 1440` 为实验尺寸，仍可提交

**旧版 `size`：** `auto`、`1024x1024`、`1024x1536`、`1536x1024`。没有自定义。

**VIP 的 30 档 `size`（含 `auto`）：**

| 档 | 像素 |
| --- | --- |
| 1K Fast | `1280x1280` `848x1280` `1280x848` `960x1280` `1280x960` `1024x1280` `1280x1024` `720x1280` `1280x720` `1280x544` |
| 2K | `2048x2048` `1360x2048` `2048x1360` `1536x2048` `2048x1536` `1632x2048` `2048x1632` `1152x2048` `2048x1152` `2048x864` |
| 4K | `2880x2880` `2336x3520` `3520x2336` `2480x3312` `3312x2480` `2560x3216` `3216x2560` `2160x3840` `3840x2160` `3840x1632` |

**`-all` 的比例不走 `size`。** 把前缀拼在提示词最前面，空前缀表示跟随输入图：

| 前缀 | 大约像素 |
| --- | --- |
| `横版 16:9` | 1672×941 |
| `竖屏 9:16` | 941×1672 |
| `4:3` | 1448×1086 |
| `3:4` | 1086×1448 |
| `3:2 尺寸` | 1536×1024 |
| `2:3 尺寸` | 1024×1536 |
| `2:5 竖屏` | 793×1983 |
| `5:2 横屏` | 1983×793 |
| `1:1` | 方形 |
| `4:5` / `5:4` / `21:9` | 按文字比例 |

拼法：`{前缀}，{原提示词}`。

### 3.2 Nano Banana（Gemini 原生）

| 模型 ID | `imageSize` | 参考图 | 超时 |
| --- | --- | --- | --- |
| `gemini-3-pro-image-preview` | `1K` `2K` `4K` | 14 | 600 秒 |
| `gemini-3.1-flash-image-preview` | `1K` `2K` `4K` | 14 | 600 秒 |
| `gemini-3.1-flash-lite-image` | 不支持，不要发 | 14 | 300 秒 |
| `gemini-2.5-flash-image` | 不支持，不要发 | 14 | 300 秒 |

`aspectRatio`：`1:1` `2:3` `3:2` `3:4` `4:3` `4:5` `5:4` `9:16` `16:9` `21:9`。

```json
{
  "contents": [
    {
      "parts": [
        { "text": "把人物改成粘土风格" },
        { "inlineData": { "mimeType": "image/jpeg", "data": "<base64>" } }
      ]
    }
  ],
  "generationConfig": {
    "responseModalities": ["IMAGE"],
    "imageConfig": { "aspectRatio": "3:4", "imageSize": "2K" }
  }
}
```

Lite 和第一代不要带 `imageSize`。图片在 `candidates[0].content.parts[].inlineData`。`finishReason` 为 `IMAGE_SAFETY` 或 `SAFETY` 时可以再试一次，其他原因不要空转。

---

## 4. 抠图

四条路互不通用，按所选服务商组 body。

### 4.1 抠抠图 Koukoutu

`POST https://sync.koukoutu.com/v1/create`

Header：`X-API-Key`。Body 为 multipart：

| 字段 | 值 |
| --- | --- |
| `model_key` | `background-removal` 或 `stamp-background-removal` |
| `image_file` | 图片文件。上传前压到 8 MB 以内更稳 |
| `output_format` | `png` 或 `webp` |
| `crop` | `1` 或 `0` |
| `border` | 整数边距 |
| `stamp_crop` | 仅 `background-removal` 发送，`1` 或 `0` |
| `response` | `bytes` 时直接回图片二进制。Content-Type 可能是 `application/octet-stream`，先看文件头是不是 PNG/JPEG/WEBP，再回退解析 JSON 里的 `data.result_file` / `data.image_base64` |

超时建议 120 秒。

### 4.2 fal.ai

队列域名 `https://queue.fal.run`。鉴权 `Authorization: Key <FAL_KEY>`。

| endpoint id | path | body |
| --- | --- | --- |
| `birefnet-v2` | `fal-ai/birefnet/v2` | `image_url`、`model`、`operating_resolution`、`refine_foreground`、`output_format`（`png` / `webp`） |
| `bria-rmbg` | `fal-ai/bria/background/remove` | 只发 `image_url` |

`model`：`General Use (Light)`、`General Use (Light 2K)`、`General Use (Heavy)`、`Portrait`、`Matting`、`General Use (Dynamic)`。

`operating_resolution`：`1024x1024`、`2048x2048`、`2304x2304`。`2304x2304` 只对 `General Use (Dynamic)` 有效，其他模型改发 `2048x2048`。

先 `POST https://queue.fal.run/{path}`。轮询返回的 `status_url`，状态只有 `IN_QUEUE` / `IN_PROGRESS` 继续等，`COMPLETED` 再 GET `response_url`。其他状态当失败。结果图在 `image.url`。

### 4.3 佐糖 PicWish

`POST https://techsz.aoscdn.com/api/tasks/visual/segmentation`

Header：`X-API-KEY`。表单：

| 字段 | 值 |
| --- | --- |
| `sync` | `1` |
| `return_type` | `1` |
| `output_type` | `2` |
| `format` | `png` |
| `crop` | `1` 或 `0` |
| `type` | 可选。空 = 自动；`person` / `object` / `stamp` |

HTTP 200 且 `status == 200` 时读 `data.image`。`data.state < 0` 为失败。没图但有任务 ID 则改为轮询，不要把同步失败当成成功。

---

## 5. 和本 skill 的关系

本仓库的 `catalog.json` 当前给美术生成流程选用的是上面的一个子集，例如 Image 2.5 / 2.6、火山方舟五个 Seedream、APIYI 的 `gpt-image-2.5-flare`，以及四条抠图。RunningHub 上的 Nano Banana、Grok、万相、GPT Image 2 官转，以及 APIYI 的 VIP / `-all` 渠道，本文都写了，方便别的软件接入；skill CLI 不一定暴露每一个 ID。

写调用代码时：

- Image 2.6 用 `size`，不要用 `aspectRatio` / `resolution`
- 火山 Pro / Flash 的 `size` 停在 `2K` 或 4,624,220 像素以内，并用 Pro/Flash 自己的像素表
- 4.5 没有 `1K`，Lite 没有 `1K`，4.0 没有 `1.5K` 和 `3K`
- 一个模型的可选字段不要抄到另一个模型的请求体里

---

## 6. 火山方舟 Seedance 视频模型（2.0 / 2.5）

与 Seedream 共用 `https://ark.cn-beijing.volces.com/api/v3` 和 `Authorization: Bearer <ARK_API_KEY>`，采用异步任务接口：

- 提交任务：`POST /contents/generations/tasks`
- 查询任务：`GET /contents/generations/tasks/{task_id}`（`status` 为 `queued` / `running` / `succeeded` / `failed` / `expired` / `cancelled`）
- 列表查询：`GET /contents/generations/tasks?page_num=1&page_size=10&filter.status=...&filter.model=...`
- 删除/取消：`DELETE /contents/generations/tasks/{task_id}`

五个型号差异（详细提示词、2.5 锁定规则与两步样片协议见 [video-generation.md](video-generation.md)）：

| 变体 | 正式 `model` | `resolution` | `duration` | `output_format` | 多模态上限（图/视/音） | 纯音频参考 | `draft` 样片模式 | `omni_reference_task_type` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Seedance 2.5 | `doubao-seedance-2-5-260628` | `480p` `720p` `1080p` `4k` | `4–30` / `-1` | `mp4` / `mov` | 30 / 10 / 10 | 支持 | 支持（480p → 1080p/4k） | 支持（`reference` / `edit` / `extend`） |
| Seedance 2.5 Flash | `doubao-seedance-2-5-flash-261115` | `480p` `720p` | `4–30` / `-1` | `mp4` / `mov` | 10 / 5 / 5 | 支持 | 不支持 | 支持 |
| Seedance 2.0 | `doubao-seedance-2-0-260128` | `480p` `720p` `1080p` `4k` | `4–15` / `-1` | `mp4` | 9 / 3 / 3 | 不支持 | 不支持 | **不要发** |
| Seedance 2.0 Fast | `doubao-seedance-2-0-fast-260128` | `480p` `720p` | `4–15` / `-1` | `mp4` | 9 / 3 / 3 | 不支持 | 不支持 | **不要发** |
| Seedance 2.0 Mini | `doubao-seedance-2-0-mini-260615` | `480p` `720p` | `4–15` / `-1` | `mp4` | 9 / 3 / 3 | 不支持 | 不支持 | **不要发** |

关键请求约束：
- 首帧/首尾帧、`edit`、`extend` 下 `ratio` 必须为 `adaptive`；`edit` 下 `duration` 必须为 `-1`。
- `tools: [{"type": "web_search"}]` 仅限纯文生视频。
- 视频素材仅支持公网 HTTPS URL 或 `asset://...`，不支持 Base64。
- 样片 Step 2（`draft_task`）严禁重复传 `prompt`、`ratio`、`duration`、`generate_audio`、`omni_reference_task_type`、`tools` 或参考素材。

---

## 7. fal.ai Google Nano Banana 3 全套端点（8 个）

统一走 fal.ai 队列协议：`POST https://queue.fal.run/{endpoint}`，鉴权 `Authorization: Key <FAL_KEY>`，轮询 `status_url?logs=1` 直到 `COMPLETED` 再 `GET response_url`。

共用枚举：
- `aspect_ratio`：`auto`、`21:9`、`16:9`、`3:2`、`4:3`、`5:4`、`1:1`、`4:5`、`3:4`、`2:3`、`9:16`、`4:1`、`1:4`、`8:1`、`1:8`
- `resolution`：`1K`、`2K`、`4K`、`8K`（8K 在 16:9 下约 `10880x6120`，PNG 约 100MB；4K/8K + `thinking_level: "high"` 可能耗时数分钟）
- `output_format`：`png`、`jpeg`、`webp`
- `background`：`auto`、`transparent`、`opaque`（`transparent` 要求 `output_format: "png"`，生成真 RGBA PNG）
- `thinking_level`：`minimal`、`medium`、`high`
- `safety_tolerance`：`"1"`–`"6"`（默认 `"4"`，仅 API 生效）

| Endpoint | 用途 | 必填字段 | 核心可选字段 | 输出字段 |
| --- | --- | --- | --- | --- |
| `google/nano-banana-3` | 文生图（支持十六进制色值、字体指定、透明 PNG、8K） | `prompt` | `num_images`, `seed`, `aspect_ratio`, `output_format`, `resolution` (`1K`–`8K`), `background`, `thinking_level` (`medium`), `system_prompt`, `limit_generations`, `enable_web_search`, `enable_image_search`, `sync_mode`, `safety_tolerance` | `images[]`, `description` |
| `google/nano-banana-3/edit` | 图生图 / 多轮一致编辑 / 遮罩局部编辑 / PDF·视频上下文 | `prompt` | 同文生图 + `image_urls`（最多 14 张）, `mask_url`（与 `image_urls[0]` 同尺寸二值 PNG，白>127 可改、黑<=127 保留）, `video_url`（<=15MB 或 YouTube URL）, `pdf_url`（<=15MB） | `images[]`, `description` |
| `google/nano-banana-3/svg-layering` | **直出可编辑分层 SVG**（含命名 `<g>` 分组与实时可编辑文字） | `prompt` | `system_prompt`, `image_urls`（最多 14 张）, `aspect_ratio`, `resolution` (`1K`–`8K`), `thinking_level` (`medium`), `seed`, `sync_mode`, `safety_tolerance`（**不要发 `output_format` / `background`**） | `svg` (`image/svg+xml`), `preview_image` (PNG), `description` |
| `google/nano-banana-3/layer-decomposition` | 3–6 层全画布对齐透明图层拆分 | `image_url` | `layers`（3–6 条有序图层描述，优先于 `num_layers`）, `num_layers`（3–6，默认 4）, `prompt`, `aspect_ratio`, `resolution`（默认 `2K`）, `thinking_level`（默认 `high`）, `seed`, `sync_mode`, `safety_tolerance` | `layers[]`（index 0 为补全底图，1..N 为透明前景）, `description` |
| `google/nano-banana-3/upsample` | 批量超分放大（1–14 张，保持构图与比例） | `image_urls` | `resolution`（`2K` / `4K` / `8K`，默认 `2K`；`8K` 要求输入至少 `2K`）, `output_format`, `sync_mode`, `safety_tolerance` | `images[]`（与输入一一对应） |
| `google/nano-banana-3/segment` | 文本或视觉标注多目标抠图 | `image_url` | `objects[]`, `marked_image_url`（红框/箭头标注解歧图）, `prompt`（若 `objects` 与 `marked_image_url` 均省略则必填）, `placement`（`original` / `centered`）, `aspect_ratio`, `resolution`（默认 `2K`）, `thinking_level`, `seed`, `sync_mode`, `safety_tolerance` | `images[]`（透明 RGBA PNG）, `description` |
| `google/nano-banana-3/dense-perception` | 像素对齐深度图 / 3D 法线 / 实例分割图 | `image_url`, `task` | `task`: `instance_segmentation` / `metric_depth` / `surface_normals`; `target`（实例分割类别）, `prompt`（引导说明）, `aspect_ratio`, `resolution`（默认 `2K`）, `thinking_level`（默认 `high`）, `seed`, `sync_mode`, `safety_tolerance` | `image` (无损 PNG), `task`, `description` |
| `google/nano-banana-3/video-to-image` | 视频 / YouTube 时序上下文生图 | `prompt`, `video_url` | `image_urls`（最多 14 张）, `num_images`, `seed`, `aspect_ratio`, `output_format`, `resolution`, `system_prompt`, `limit_generations`, `enable_web_search`, `thinking_level`, `sync_mode`, `safety_tolerance`（**不要发 `background`**） | `images[]`, `description` |
