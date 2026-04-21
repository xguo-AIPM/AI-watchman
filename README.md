# AI Watchman 一见视觉智能体

AI Watchman 是一个面向餐饮后厨安全值守场景的验证型视觉 Agent MVP。它把“已有摄像头但仍靠人工盯屏”的流程，抽象成可复用的视觉值守链路：自然语言查询、摄像头/ROI 选择、抽帧、视觉标注、风险判断、飞书告警卡片、证据图片查看、人工反馈和 bad case 回流。

> 当前版本用于验证产品闭环和工程可行性，不是生产级监控替代系统，也不声明已经完成 PMF 验证。

## Demo 能力

- 飞书优先交互：用户在群里直接询问“现在后厨有没有安全隐患？”
- 通用 Agent 链路：`parse_intent -> select_camera -> sample_frames -> annotate_frames -> detect_event -> summarize_evidence -> send_alert_card -> log_feedback`
- 餐饮后厨事件：未戴帽/口罩、禁区进入、明火无人值守、操作台杂乱、遮挡/低置信度
- 双标注器：默认 `mock` 标注器保证链路稳定，可选本地 `Qwen3-VL-4B-Instruct` 读取真实图片
- 飞书交互卡片：告警类型、点位/区域、证据描述、置信度、建议动作
- 证据图片按钮：展示本次 Agent 抽取并用于判断的图片帧，支持公网链接打开原图
- 人工闭环：确认异常、标记误报、继续追问，并写入 feedback/bad case
- 评估埋点：记录查询、选点、抽帧、标注、事件判断、卡片生成、反馈等关键指标

## 为什么做

大量门店、后厨、仓库和工业现场已经有摄像头，但传统监控软件主要负责“看见”，真正的安全值守仍依赖人工盯屏、口头提醒和事后追责。AI Watchman 的目标不是重新造监控平台，而是利旧接入已有画面，把视觉模型能力放进一个能解释、能追问、能反馈、能迭代的值守流程里。

## 架构概览

```text
Feishu message / local CLI
        |
        v
AIWatchmanAgent
        |
        +-- parse_intent
        +-- select_camera
        +-- sample_frames
        +-- annotate_frames: mock or local Qwen3-VL
        +-- detect_event_from_annotations
        +-- summarize_evidence
        |
        v
AlertCard
        |
        +-- Feishu interactive card
        +-- evidence image card
        +-- feedback / bad case logs
        +-- metrics JSONL
```

## 项目结构

```text
ai_watchman/
  agent.py                 # Agent 编排与日志写入
  tools.py                 # 意图解析、选点、抽帧、事件判断、卡片摘要
  feishu.py                # 飞书事件解析、卡片构造、OpenAPI client
  feishu_server.py         # 飞书 webhook server 和证据图片静态访问
  annotators/
    mock.py                # 稳定可测的 mock 标注器
    qwen_vl.py             # 本地 Qwen3-VL 图片标注器
data/
  camera_points.json       # 后厨摄像头点位和 ROI
  event_taxonomy.json      # 事件类型、风险等级和 SOP
  mvp_scenes.json          # 样本帧配置
assets/samples/            # 样例图片目录结构；真实图片默认不提交
docs/                      # PRD、联调说明、安全与架构说明
tests/                     # 单元测试
```

## 快速开始

基础链路只依赖 Python 标准库。

```bash
python3 -m unittest discover -s tests
python3 demo_cli.py query '现在后厨有没有安全隐患？'
```

查询指定区域：

```bash
python3 demo_cli.py query '帮我看灶台区域是否异常。' --annotator mock
python3 demo_cli.py query '操作台有没有未戴帽/口罩的情况？' --annotator mock
```

记录反馈：

```bash
python3 demo_cli.py feedback latest mark_false_positive '现场确认该告警为误报。'
```

运行后会生成本地日志：

```text
data/logs/alerts.jsonl
data/logs/frame_annotations.jsonl
data/logs/feedback.jsonl
data/logs/bad_cases.jsonl
data/logs/metrics.jsonl
```

这些日志可能包含回调数据和用户标识，已在 `.gitignore` 中排除。

## 样例图片

公开仓库不提交真实监控图片。`data/mvp_scenes.json` 保留了期望路径，默认 `mock` 标注器不读取图片像素，所以主链路可以直接运行。若要测试本地 VLM 或飞书“查看证据图片”，请把公开、合成或已授权的图片放到 `assets/samples/` 对应目录。

## 可选：本地 Qwen3-VL 标注

如果你已经在本机部署 `Qwen3-VL-4B-Instruct`，可以使用真实图片标注链路。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-qwen.txt
export QWEN_VL_MODEL_PATH='models/qwen/Qwen3-VL-4B-Instruct'
.venv/bin/python demo_cli.py query '帮我看灶台区域是否异常。' --annotator qwen
```

说明：

- 仓库不包含模型权重。
- `QWEN_VL_MODEL_PATH` 可以指向任意本机模型目录。
- 视觉模型只负责结构化标注，最终风险等级和处置建议由规则层生成。
- 如果模型输出非法 JSON，系统会在 `metrics.jsonl` 中记录失败阶段。

## 飞书联调

复制环境变量样例：

```bash
cp .env.example .env
```

配置：

```bash
export FEISHU_APP_ID='cli_xxx'
export FEISHU_APP_SECRET='your_app_secret'
export FEISHU_ENABLE_SEND='1'
export FEISHU_PUBLIC_BASE_URL='https://your-public-tunnel.example.com'
```

启动本地 webhook：

```bash
.venv/bin/python demo_cli.py serve-feishu --host 0.0.0.0 --port 8787 --annotator mock
```

用 cloudflared/ngrok 等工具把本地端口暴露给飞书开放平台：

```bash
cloudflared tunnel --url http://127.0.0.1:8787
```

飞书侧需要配置：

- 事件订阅 URL：`https://your-public-tunnel.example.com/feishu/events`
- 卡片回调 URL：同上
- 机器人入群
- 消息发送权限
- 修改配置后创建并发布新版本

更多排查见 [docs/B2_FEISHU_WEBHOOK.md](docs/B2_FEISHU_WEBHOOK.md) 和 [docs/FEISHU_INTEGRATION_REVIEW.md](docs/FEISHU_INTEGRATION_REVIEW.md)。

## 飞书卡片交互

告警卡片包含：

- `确认异常`：写入 feedback，作为正例样本保留
- `标记误报`：写入 feedback 和 bad case
- `继续追问`：返回追问提示
- `查看证据图片`：展示本次用于判断的证据帧路径和证据说明，配置公网地址后可打开原图

卡片按钮点击后，服务端返回飞书支持的 `toast + card(raw)` 响应，因此用户能看到点击前后的卡片状态变化。

## 评估与日志

关键埋点写入 `data/logs/metrics.jsonl`：

- `query_received`
- `intent_parsed`
- `camera_selected`
- `frames_sampled`
- `frames_annotated`
- `events_detected`
- `card_generated`
- `query_completed`
- `feedback_recorded`
- `card_action_handled`

这些指标服务于三类评估：

- 结果指标：告警是否包含事件、ROI、置信度、证据和建议动作
- 过程指标：Agent 是否按预期完成选点、抽帧、标注、判断、反馈闭环
- 系统指标：响应时延、模型调用失败、卡片发送失败、重复告警和误报记录

## 开源与隐私说明

本仓库面向作品集和技术交流开放，开源前做了以下处理：

- 不提交 `.env`、Feishu 密钥、公网隧道地址或运行日志
- 不提交本地模型权重和私有图片
- 不提交个人推进记录和临时 agent 工作文件
- 示例图片目录只保留结构；真实门店、人员、时间戳或现场图像不应提交到公开仓库
- 进入生产环境前需要补充 Feishu Verification Token 校验、事件加密、RTSP 凭证管理和访问控制

## 下一步计划

短期计划是补齐主动值守模式：

```text
watch scheduler
-> periodic frame sampling
-> VLM annotation
-> alert policy
-> duplicate merge / cooldown
-> proactive Feishu alert
```

也就是说，系统既能响应“人类发消息查询”，也能在后台巡检时主动发现风险并推送到预设飞书群。

## License

MIT License. See [LICENSE](LICENSE).
# AI-watchman
