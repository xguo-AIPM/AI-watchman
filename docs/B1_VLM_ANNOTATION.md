# B1 真实图片与 VLM 自动标注方案

B1 的目标是把 A 方案中的“人工预置 expected_event 直接出告警”升级为：

```text
真实/公开厨房图片
-> VLM 或 mock annotator 自动生成 FrameAnnotation
-> 规则层基于 annotation 判断事件
-> 输出飞书卡片风格 JSON
-> 人工反馈进入 bad case
```

## 设计原则

- 模型负责“看图和结构化标注”，不直接负责最终处置决策。
- 规则层负责把标注结果转成监控业务事件。
- 低置信度、遮挡、低光样本不能强行高危告警，必须建议人工复核。
- 人工只确认告警、误报、漏报和不确定样本，不逐帧标注。

## FrameAnnotation

当前机器标注结构在 `ai_watchman/models.py` 中定义：

```json
{
  "frame_id": "stove_fire_03_001",
  "camera_id": "stove_fire_03",
  "asset_path": "assets/samples/stove_fire/abnormal_unattended_001.jpg",
  "roi": "灶台 ROI",
  "time_range": "当前",
  "visible_objects": ["stove", "open_flame"],
  "people_status": {
    "person_visible": false,
    "near_roi": false,
    "ppe_status": "unknown"
  },
  "scene_state": {
    "open_flame_visible": true,
    "countertop_messy": false,
    "occlusion": false,
    "low_light": false
  },
  "event_candidates": ["open_flame_unattended"],
  "evidence_summary": "灶台 ROI 存在明火，连续多帧未检测到人员靠近。",
  "confidence": 0.78,
  "uncertainty_reason": null,
  "source": "mock"
}
```

## 本地运行

默认 mock 标注：

```bash
python3 demo_cli.py query '帮我看灶台区域是否异常。' --annotator mock
```

查看标注日志：

```bash
tail -n 1 data/logs/frame_annotations.jsonl
```

可选本地 Qwen3-VL 标注：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-qwen.txt
.venv/bin/python demo_cli.py query '帮我看灶台区域是否异常。' --annotator qwen
```

默认模型路径：

```bash
models/qwen/Qwen3-VL-4B-Instruct
```

也可以通过环境变量覆盖：

```bash
export QWEN_VL_MODEL_PATH='models/qwen/Qwen3-VL-4B-Instruct'
```

当前运行环境需要安装 `torch` 和支持 `Qwen3VLForConditionalGeneration` 的 `transformers`。
公开仓库不包含模型权重；如果模型在其他目录，请用 `QWEN_VL_MODEL_PATH` 指向本机路径。

## 放置真实图片

把图片放到：

- `assets/samples/kitchen_entrance/`
- `assets/samples/prep_counter/`
- `assets/samples/stove_fire/`

然后更新 `data/mvp_scenes.json` 的 `asset_path`。真实图片建议使用公开授权、脱敏或自制素材，不使用包含清晰人脸或敏感信息的生产监控截图。

## 后续接入方案 B

B1 完成后，方案 B 只需要把输入/输出层替换掉：

```text
飞书消息事件
-> 当前 AIWatchmanAgent
-> FrameAnnotation
-> EventResult
-> 飞书交互卡片
-> 卡片按钮回调
```

Agent、标注结构、事件判断和反馈日志可以复用。

## 评估埋点

每次查询都会写入 `data/logs/metrics.jsonl`，用于后续评估：

- `intent_parsed`：意图解析耗时、点位和事件 hint。
- `camera_selected`：选中的摄像头数量和 ID。
- `frames_sampled`：抽帧数量和素材路径。
- `frames_annotated`：标注器、耗时、标注数量、平均置信度、候选事件。
- `events_detected`：事件数量、事件类型、最高风险、最高置信度。
- `card_generated`：告警卡片生成耗时、风险等级、告警类型。
- `query_completed`：端到端耗时。
- `feedback_recorded`：人工反馈和 bad case 是否记录。
