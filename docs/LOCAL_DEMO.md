# AI Watchman 本地闭环 Demo

本地 Demo 已从方案 A 升级到 B1 骨架：不接真实飞书，但引入“图片帧 -> 机器标注 -> 事件判断 -> 卡片”的链路。默认使用 `mock` 标注器，也可以切换到本地 `Qwen3-VL-4B-Instruct` 标注器。

## 运行查询

```bash
python3 demo_cli.py query '现在后厨有没有安全隐患？'
```

也可以显式指定标注器：

```bash
python3 demo_cli.py query '帮我看灶台区域是否异常。' --annotator mock
```

预期输出为一张飞书卡片风格的 JSON，包含：

- `alert_id`
- 告警类型
- 点位/区域
- 时间范围
- 证据描述
- 置信度
- 建议动作
- 证据帧路径
- 按钮：确认异常、标记误报、继续追问、查看证据图片

## 记录反馈

```bash
python3 demo_cli.py feedback latest mark_false_positive '画面里有人但被遮挡，误判为无人值守。'
```

反馈会写入：

- `data/logs/feedback.jsonl`
- `data/logs/bad_cases.jsonl`，仅误报进入该文件

## B1：机器标注链路

当前链路是：

```text
sample_frames
-> annotate_frames
-> detect_event_from_annotations
-> summarize_evidence
-> card JSON
```

每次查询会把机器标注写入：

- `data/logs/frame_annotations.jsonl`

标注字段包括：

- `frame_id`
- `camera_id`
- `asset_path`
- `roi`
- `visible_objects`
- `people_status`
- `scene_state`
- `event_candidates`
- `evidence_summary`
- `confidence`
- `uncertainty_reason`
- `source`

## 使用真实图片

把真实或公开餐饮厨房图片放入对应目录：

- `assets/samples/kitchen_entrance/`
- `assets/samples/prep_counter/`
- `assets/samples/stove_fire/`

然后在 `data/mvp_scenes.json` 中把 `asset_path` 指向真实图片路径。默认 `mock` 标注器不读取图片内容，只用于保证链路稳定；真实 VLM 标注器会读取图片文件。

## 可选：本地 Qwen3-VL 标注

当前工程接入了本地 `Qwen3-VL-4B-Instruct` 视觉标注器，默认模型路径为：

```bash
models/qwen/Qwen3-VL-4B-Instruct
```

建议在项目虚拟环境中安装依赖，避免污染公共环境：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-qwen.txt
```

运行：

```bash
.venv/bin/python demo_cli.py query '帮我看灶台区域是否异常。' --annotator qwen
```

可选环境变量：

```bash
export QWEN_VL_MODEL_PATH='models/qwen/Qwen3-VL-4B-Instruct'
```

注意：

- `qwen` 标注器要求当前 Python 环境安装 `torch`、`transformers`，并能加载本地模型。
- 公开仓库不包含模型权重；如模型在其他目录，请用 `QWEN_VL_MODEL_PATH` 指向本机路径。
- `qwen` 标注器要求 `asset_path` 指向真实存在的图片。
- 模型只输出结构化 `FrameAnnotation`，最终告警仍由规则层生成。
- 如果模型输出非法 JSON，命令会报错，并在 `metrics.jsonl` 中记录失败阶段。
- 首次加载本地 4B 模型通常较慢，建议先用 `mock` 标注器完成链路联调。

## 埋点日志

关键链路会写入：

- `data/logs/metrics.jsonl`

当前埋点阶段包括：

- `query_received`
- `intent_parsed`
- `camera_selected`
- `frames_sampled`
- `frames_annotated`
- `events_detected`
- `card_generated`
- `query_completed`
- `feedback_recorded`

## 关键文件

- `data/camera_points.json`：3 个后厨摄像头点位和 ROI。
- `data/event_taxonomy.json`：事件类型、默认风险等级和 SOP。
- `data/mvp_scenes.json`：模拟监控素材标注。
- `ai_watchman/annotators/`：机器标注器，默认 `MockAnnotator`，可选 `QwenVLAnnotator`。
- `ai_watchman/tools.py`：`parse_intent -> select_camera -> sample_frames -> detect_event_from_annotations -> summarize_evidence`。
- `ai_watchman/agent.py`：本地 Agent 编排和日志写入。

## 验证

```bash
python3 -m unittest discover -s tests
```

当前测试覆盖：

- 灶台查询能映射到 `stove_fire_03`。
- 广义后厨安全查询能返回告警卡片。
- 查询会写入结构化机器标注。
- 误报反馈能写入结构化反馈记录。
