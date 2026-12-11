# Seedance 2.0 / 2.5 视频生成接入与提示词指南

本指南用于 `generate-art-assets` 的 `video` 用途分类（`use_case: "video"`, `step: "generate"`），基于火山方舟 **Doubao-Seedance 2.0 / 2.5** 异步任务接口（`/api/v3/contents/generations/tasks`），复用已配置的 `volcengine.api_key` 与 `volcengine.base_url`。

---

## 1. 五个型号能力矩阵

| 变体 | 正式 Model ID | 别名 | 分辨率 | 时长（秒） | 输出格式 | 多模态输入上限（图 / 视频 / 音频） | 纯音频参考 | 样片模式 (`draft`) | 推荐定位 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Seedance 2.5**（默认） | `doubao-seedance-2-5-260628` | `seedance-2.5` | `480p` / `720p` / `1080p` (10bit) / `4k` (10bit) | `4–30` 或 `-1`（智能） | `mp4` / `mov` | 30 图 + 10 视频 + 10 音频 | 支持 | 支持（480p 样片 → 1080p/4k） | 最高画质、长片、复杂多模态、视频编辑/延长、4K/MOV 后期交付 |
| **Seedance 2.5 Flash** | `doubao-seedance-2-5-flash-261115` | `seedance-2.5-flash` | `480p` / `720p` | `4–30` 或 `-1` | `mp4` / `mov` | 10 图 + 5 视频 + 5 音频 | 支持 | 不支持 | 2.5 性价比高并发版，长片快速出片 |
| **Seedance 2.0** | `doubao-seedance-2-0-260128` | `seedance-2.0` | `480p` / `720p` / `1080p` / `4k` | `4–15` 或 `-1` | `mp4` | 9 图 + 3 视频 + 3 音频 | 不支持（必须搭配图或视频） | 不支持 | 2.0 高画质 1080p/4K 稳定版 |
| **Seedance 2.0 Fast** | `doubao-seedance-2-0-fast-260128` | `seedance-2.0-fast` | `480p` / `720p` | `4–15` 或 `-1` | `mp4` | 9 图 + 3 视频 + 3 音频 | 不支持 | 不支持 | 2.0 均衡提速版 |
| **Seedance 2.0 Mini** | `doubao-seedance-2-0-mini-260615` | `seedance-2.0-mini` | `480p` / `720p` | `4–15` 或 `-1` | `mp4` | 9 图 + 3 视频 + 3 音频 | 不支持 | 不支持 | 2.0 极速低价抽卡版 |

> **4K / 1080p 10bit 与 MOV 提示：**
> - Seedance 2.5 的 `1080p` 与 `4k` 为 10bit 色彩深度，支持 `output_format: "mov"`（Apple ProRes / 后期剪辑友好）。
> - `resolution` 为 `4k` 时建议先在 `480p`（或样片模式）确认构图与运动，再正式出 4K。
> - `2.0` 系列不支持 `output_format: "mov"`、不支持 `draft`、不支持纯音频参考、不支持 `omni_reference_task_type`，代码会自动校验并规避不兼容字段。

---

## 2. API 协议与参数硬约束

### 2.1 接口端点
- 提交任务：`POST /api/v3/contents/generations/tasks`
- 查询单任务：`GET /api/v3/contents/generations/tasks/{task_id}`
- 查询任务列表：`GET /api/v3/contents/generations/tasks?page_num=1&page_size=10&filter.status=...&filter.model=...`
- 取消 / 删除任务：`DELETE /api/v3/contents/generations/tasks/{task_id}`
- 鉴权：`Authorization: Bearer <volcengine.api_key>`

### 2.2 公共参数规则
- `ratio`：`16:9` / `4:3` / `1:1` / `3:4` / `9:16` / `21:9` / `adaptive`（默认 `adaptive`）。
- `duration`：整数（2.5 为 `4..30`，2.0 为 `4..15`）或 `-1`（由模型根据脚本自动决定时长）。
- `generate_audio`：默认 `true`（音画同步）；如需静音视频，CLI 传 `--no-audio` 或 `provider_options.generate_audio: false`。
- `watermark`：布尔值，CLI 支持 `--watermark` / `--no-watermark`，默认遵循 `volcengine.params.watermark`（false）。
- `return_last_frame`：设为 `true` 时，任务完成后除了 `content.video_url` 还会返回 `content.last_frame_url`，CLI 会自动下载尾帧图到 `<stem>_last_frame.<ext>`，用于下一段视频的 `--first-frame` 连续拼接。
- `tools: [{"type": "web_search"}]`：联网搜索（`--web-search`），**仅纯文生视频可用**，传入任意图片/视频/音频或样片模式时均不可开启。

### 2.3 Seedance 2.5 专属锁定规则（CLI 自动前置校验）

| 任务模式 | 触发条件 | 锁定规则 |
| --- | --- | --- |
| **首帧 / 首尾帧生视频** | 传入 `--first-frame`（可选 `--last-frame`） | `ratio` 必须为 `adaptive`（不传时默认 `adaptive`，显式传固定比例会前置报错）；不能与 `reference_image` / `reference_video` / `reference_audio` 混用 |
| **全模态参考 (`reference`)** | 传入 `--ref-image` / `--ref-video` / `--ref-audio` | 2.5 系列可选发 `omni_reference_task_type: "reference"`；2.0 系列不允许纯音频（必须配图或视频） |
| **视频编辑 (`edit`)** | `--task-type edit` | 必须至少传入 1 个 `--ref-video`；**`ratio` 强制 `adaptive`**、**`duration` 强制 `-1`**；2.5 发送 `omni_reference_task_type: "edit"` |
| **视频延长 (`extend`)** | `--task-type extend` | 必须至少传入 1 个 `--ref-video`；**`ratio` 强制 `adaptive`**；2.5 发送 `omni_reference_task_type: "extend"` |

### 2.4 样片模式两步法（仅 Seedance 2.5）

适用于先低成本 480p 抽卡确认运动和分镜，满意后再一键升分辨率到 `1080p` / `4k`：

1. **Step 1：生成 480p 样片**
   ```bash
   python scripts/art_assets.py generate-video \
     --model doubao-seedance-2-5-260628 \
     --prompt "镜头缓慢推进，海边灯塔在暴雨黄昏中点亮暖黄色光束" \
     --ratio 16:9 --duration 8 --draft \
     --target out/lighthouse_draft.mp4
   ```
   - `draft: true` 强制 `resolution: "480p"`，不能同时开启 `return_last_frame` 或 `web_search`。
   - 生成成功后，记录输出 JSON 或 `metadata.jsonl` 中的 `task_id`（例如 `cgt-2026xxxx`）。

2. **Step 2：基于样片任务升分正式出片**
   ```bash
   python scripts/art_assets.py generate-video \
     --model doubao-seedance-2-5-260628 \
     --draft-task-id cgt-2026xxxx \
     --resolution 1080p --output-format mov \
     --target out/lighthouse_final.mov
   ```
   - Step 2 请求体**仅发送** `content: [{"type": "draft_task", "draft_task": {"id": "<draft_task_id>"}}]`、`resolution`（`1080p` 或 `4k`）及允许重新指定的参数（`output_format` / `watermark` / `return_last_frame` / `service_tier` / `callback_url`）。
   - **严禁发送** `prompt`、`ratio`、`duration`、`generate_audio`、`omni_reference_task_type`、`tools` 或任意参考素材——这些会自动复用 Step 1 的原配置，CLI 会在发请求前严格拦截。

### 2.5 输入素材格式要求
- **图片**（首帧 / 尾帧 / 参考图）：支持公网 URL、`asset://...` 素材库 ID，或本地图片路径（CLI 自动编码为 `data:image/...;base64,...`）。建议 JPEG/PNG/WEBP，避免极端长宽比。
- **音频**（参考音频）：支持公网 URL、`asset://...`，或本地音频路径（`.mp3` / `.wav` / `.m4a` / `.aac` / `.ogg` / `.flac`，自动 Base64 Data URI）。
- **视频**（参考视频 / 待编辑 / 待延长视频）：**仅支持公网 HTTPS URL 或方舟素材库 `asset://...`**，不支持 Base64；传入本地视频路径时 CLI 会立即给出错误提示。
- **临时链接时效**：返回的视频与尾帧 URL 为临时链接，CLI 轮询成功后会立即下载落盘，并把 `task_id`、`output_paths`、`last_frame_path` 写入 `metadata.jsonl`。

---

## 3. 结构化提示词写作公式

### 3.1 基础骨架（单镜 / 多镜通用）
推荐按「**主体与外观 + 动作与物理交互 + 场景与光影 + 镜头运动与景别 + 声音设计 + 负向/风格约束**」组织：

- **写清具体动作与时间推进**：用动词和物理因果替代空泛形容词（例如用“角色俯身推开生锈铁门，灰尘从门框簌簌落下”替代“非常有电影感的动作”）。
- **单镜建议控制在 4–8 秒**；多镜长片（10–30 秒）务必按时间段或分镜序号拆写。

### 3.2 多模态素材精准指代：`@图片N` / `@视频N` / `@音频N`
当传入多张参考图、参考视频或参考音频时，按传入顺序从 `1` 开始编号，在提示词中明确每个素材的职责：
- **指定角色 / 服装 / 道具 / 场景**：
  > `@图片1 中的红衣少女作为主角，身穿 @图片2 的刺绣披风，站在 @图片3 的古镇雨巷中转身回头。`
- **指定动作 / 运镜 / 节奏参考**：
  > `参考 @视频1 的手持跟拍运镜与节奏，主角为 @图片1 的机甲战士，在霓虹雨夜屋顶冲刺起跳。`
- **视频编辑（`--task-type edit`）**：
  > `保留 @视频1 的主体动作与镜头轨迹，将画面整体风格替换为水墨国画，把背景街道改为盛唐夜市，并把人物手中折扇替换为 @图片1 的青铜油灯。`
- **视频延长（`--task-type extend`）**：
  > `承接 @视频1 的结尾画面与运动趋势，镜头继续向上拉升穿过云层，露出悬浮在星空中的巨型青铜神殿。`
- **指定音色 / 配乐 / 音效**：
  > `人物说话音色参考 @音频1，背景配乐节奏参考 @音频2，鼓点落下的瞬间画面切到特写。`

### 3.3 原生音画同步与声音符号约定
Seedance 2.0 / 2.5 支持原生声画联合生成，可在提示词中用清晰标记区分对白、情绪、音效与配乐：
- **人物对白**：用双引号标清说话人与台词，并注明语速/情绪/方言，例如：
  `红衣少女停下脚步，低声说：“别回头，往前跑。”`
- **声音与情绪辅助记号**：
  - `()`：补充人物说话时的语气、停顿或微动作，如 `（轻笑，略带喘息）`
  - `<>`：标注环境音 / 动作拟音（SFX），如 `<远处闷雷滚过，雨滴密集敲打铁皮屋顶>`
  - `{}`：标注背景音乐（BGM）风格与起伏，如 `{低沉大提琴铺底，第 5 秒加入重低音鼓点推进}`
  - `【】`：标注景别、镜头切换或段落标题，如 `【特写】【硬切】`
- **不需要音乐或人声时明确限制**：
  - 无配乐：`无背景音乐，无 BGM，仅保留真实环境音与脚步声`
  - 无旁白/字幕：`无字幕，无屏幕文字，无水印，无旁白`

### 3.4 多镜头长片结构：时间戳 vs 分镜序号
- **精确卡点 / 配乐同步（推荐用时间戳）**：
  ```text
  0-3秒：【远景】晨雾笼罩的竹林，一柄长剑斜插在青石上，镜头缓慢推进。<风吹竹叶沙沙作响>
  3-7秒：【中景】@图片1 的白衣剑客跃入画面拔剑出鞘，露珠四溅，慢动作拉近。<剑刃出鞘清脆金属鸣响>
  7-12秒：【特写】剑客抬眼直视镜头，低声说：“久等了。”随后转身冲向雾海。{古筝与战鼓渐起}
  ```
- **智能时长（`--duration -1`）或自由节奏（推荐用分镜序号）**：
  ```text
  镜头1（特写）：机械表齿轮咬合加速转动，微距景深。
  镜头2（中景摇镜）：蒸汽实验室全景展开，主角 @图片1 拉下铜制电闸，弧光亮起。
  镜头3（俯拍拉远）：整座浮空工坊灯光逐层点亮，缓缓升入云端。
  ```

### 3.5 高阶工业控制参考法
- **白模 / 灰模 / 动捕预览图参考**：用 Blender / UE 导出的低模运镜视频作为 `@视频1`，配合最终美术设定图 `@图片1`、`@图片2`，提示词写明“严格遵循 @视频1 的机位、透视与角色走位，将白模角色与场景渲染为 @图片1 与 @图片2 的写实材质与灯光”。
- **多宫格分镜参考图**：上传 2x2 / 3x3 分镜图作为 `@图片1`，写明“按 @图片1 从左到右、从上到下的分镜顺序依次演绎各格画面，不要在视频中保留分镜黑框与格子边框”。
- **首尾帧 / 尾帧连续拼接**：先生成第一段并开启 `--return-last-frame`，再把落盘的 `*_last_frame.png` 作为第二段的 `--first-frame`，实现超过 30 秒的无缝长镜头拼接。

---

## 4. 常见问题与避坑指南

| 问题现象 | 常见原因 | 解决办法 |
| --- | --- | --- |
| **人脸漂移 / 多角色撞脸（双胞胎效应）** | 参考图不清晰，或提示词未区分多角色外貌特征与对应 `@图片N` | 优先给正面清晰特写参考图；多角色时各自单独绑定 `@图片1` / `@图片2`，并在提示词里写出差异化服装/发型/站位（左/右） |
| **人物眼睛异常发光 / 科幻光晕污染** | 写了“眼神坚定发光 / 目光如炬 / 璀璨眼神”等字面词汇 | 改为具体客观描述：“目光专注直视前方，眼神自然克制，不要眼睛发光或出现科幻光效” |
| **画面莫名出现字幕 / 乱码文字 / 水印** | 含台词或电影感描述时模型默认加电影字幕，或输入参考图自带文字 | 显式追加“画面干净，无字幕、无标题文字、无台词条、无 Logo 水印”；参考图提前裁掉黑边与字幕 |
| **自动配了不想要的 BGM** | `generate_audio` 默认开启且未限制配乐 | 完全静音直接传 `--no-audio`；需要拟音但不要音乐时，明确写“仅保留真实环境音与拟音，无背景音乐、无 BGM” |
| **画面中文字拼写错误 / 招牌变形** | 文本过长、笔画复杂或镜头剧烈运动 | 仅保留简短核心词，并用英文引号写清字面内容、字体风格与载体位置（如 `木质牌匾上工整楷书刻着“平安”二字`），同时保持该镜头稳定 |
| **视频编辑时节奏/帧数衔接生硬** | 源视频过长或镜头切太碎，编辑时总帧数未对齐 | 编辑输入视频优先控制在合理片段长度（常用 24fps 下对应 `8n+1` 帧步进、4–15 秒片段），编辑模式下不要强行指定 `duration`（保持 `-1` 自动匹配） |
| **单条 30 秒提示词塞太多事件导致崩坏** | 一次塞进过多场景切换、复杂物理碰撞和多人对话 | **拆解为 2–3 段短镜**，利用 `--return-last-frame` + 下一段 `--first-frame` 接力，或先用 2.5 `--draft` 480p 抽卡验证再升 1080p/4K |
| **本地视频路径报参数校验错误** | 方舟视频接口不支持视频 Base64 | 先将参考/源视频上传至公网对象存储（HTTPS URL）或火山方舟素材库（`asset://...`）后再传入 `--ref-video` |

---

## 5. 常用 CLI 命令速查

```bash
# 1. 文生视频（默认走 catalog 中 video.generate 选定模型，默认 Seedance 2.5）
python scripts/art_assets.py generate-video \
  --prompt "雨夜赛博街巷，霓虹倒映在湿滑路面，镜头低角度缓慢向前推进，无字幕，仅保留雨声与远处车流声" \
  --ratio 16:9 --duration 8 --resolution 1080p \
  --target out/cyber_rain.mp4

# 2. 首尾帧生视频 + 保存尾帧用于续接
python scripts/art_assets.py generate-video \
  --first-frame art/shot1_start.png --last-frame art/shot1_end.png \
  --prompt "镜头从石桥缓推至主角特写，微风吹动衣袂" \
  --duration 6 --return-last-frame \
  --target out/shot1.mp4

# 3. 全模态多素材参考（图片 + 视频运镜 + 音频）
python scripts/art_assets.py generate-video \
  --ref-image art/hero.png --ref-image art/temple.png \
  --ref-video https://example.com/camera_ref.mp4 \
  --ref-audio art/voice.mp3 \
  --prompt "参考 @视频1 的推进运镜，@图片1 的主角走进 @图片2 的古殿，音色参考 @音频1，低声说：“终于到了。”" \
  --ratio 16:9 --duration 10 --target out/omni.mp4

# 4. 视频编辑（ratio 自动 adaptive、duration 自动 -1）
python scripts/art_assets.py generate-video \
  --task-type edit --ref-video https://example.com/source.mp4 \
  --ref-image art/new_armor.png \
  --prompt "保持 @视频1 的动作与镜头，将主角铠甲替换为 @图片1 的鎏金甲胄，背景改为黄昏沙场" \
  --target out/edited.mp4

# 5. 视频延长
python scripts/art_assets.py generate-video \
  --task-type extend --ref-video https://example.com/part1.mp4 \
  --duration 8 --prompt "承接 @视频1 结尾，镜头拉升越过山脊露出金色日出" \
  --target out/extended.mp4

# 6. 任务查询 / 列表 / 重新下载 / 删除
python scripts/art_assets.py video-task --action list --status succeeded --page-size 20
python scripts/art_assets.py video-task --action get --task-id cgt-2026xxxx
python scripts/art_assets.py video-task --action download --task-id cgt-2026xxxx --target out/redownload.mp4
python scripts/art_assets.py video-task --action delete --task-id cgt-2026xxxx
```
