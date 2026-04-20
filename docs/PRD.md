# AI Watchman MVP 产品需求文档

版本：v0.1
日期：2026-04-17
范围：验证型 MVP，工程落地优先
来源：`docs/MVP准备清单.md`、`docs/Project.md`

---

## 1. Executive Summary

### 1.1 Problem Statement

餐饮、工业等一线场景已经部署大量传统摄像头，但异常发现仍高度依赖人工盯屏、事后翻录像和经验判断。传统监控软件通常菜单复杂、告警割裂、缺少自然语言入口和人工反馈闭环，导致“看得到画面”不等于“管得住风险”。

本 MVP 先聚焦餐饮后厨安全值守，用真实监控业务结构抽象 AI Watchman 的标准化原子能力：看哪里、看什么、怎么看、怎么告警、怎么让人工确认并沉淀 bad case。

### 1.2 Proposed Solution

构建一个飞书优先的视觉 Agent Demo。用户在飞书群里用自然语言提问，AI Watchman 将指令解析为监控任务，选择摄像头点位和 ROI，抽取模拟监控帧，调用视觉分析工具，生成带证据、置信度、风险等级和处置建议的飞书告警卡片，并记录人工反馈。

该 MVP 不宣称已经接管真实生产监控，也不宣称完成 PMF 验证；它的目标是跑通“自然语言指令 -> 视觉动作 -> AI 分析 -> 告警卡片 -> 人工反馈 -> bad case 复盘”的产品闭环。

### 1.3 Success Criteria

结果层指标：

- 有效告警率：v0 演示样本中，被人工确认的异常告警占所有异常告警的比例 >= 70%。
- 人工反馈完成率：告警卡片展示后，用户能完成“确认异常”或“标记误报”的比例 >= 90%。
- 巡检效率：用户无需打开传统监控菜单即可获得点位、事件、证据和建议动作，核心演示链路在 30 秒内完成。

过程层指标：

- ROI 命中率：针对 3 个预置点位的 5 条核心指令，摄像头/ROI 选择正确率 >= 80%。
- 事件识别可解释率：每条异常告警都必须包含事件类型、证据帧描述、置信度和建议动作。
- 追问解释成功率：v1 中用户追问“为什么判断异常？”时，系统能返回基于证据帧和规则的解释，演示样本通过率 >= 80%。

系统层指标：

- 卡片返回成功率：本地演示中，飞书消息或模拟卡片返回成功率 >= 95%。
- 调用失败可降级率：VLM/API 不可用时，可切换到 mock 检测结果完成演示链路。
- 误报沉淀率：被标记误报的告警必须写入 bad case 记录，字段完整率 100%。

---

## 2. User Experience & Functionality

### 2.1 User Personas

| 角色 | 核心诉求 | MVP 使用方式 |
|---|---|---|
| 门店店长 | 快速知道今天后厨有没有安全或卫生异常 | 在飞书群提问，查看告警卡片和今日摘要 |
| 值班主管 | 判断当前是否需要立刻处理现场 | 接收告警卡片，点击确认异常或标记误报 |
| 区域运营 | 了解多点位异常趋势和门店管理问题 | v1 查看日报摘要和 bad case，v2 扩展到多门店 |

### 2.2 Core Scenarios

MVP 首选场景为餐饮后厨安全值守，预置 3 个摄像头点位：

| 点位 | Camera ID | ROI | 重点事件 | 业务价值 |
|---|---|---|---|---|
| 后厨入口 | `kitchen_entrance_01` | 门口/通道 | 非工作人员进入、未戴帽进入 | 降低卫生与安全风险 |
| 操作台 | `prep_counter_02` | 切配台/备餐区 | 未戴帽/口罩、台面杂乱、人员离岗 | 提升巡检效率 |
| 明火/灶台 | `stove_fire_03` | 灶台/油锅/明火区 | 明火异常、无人值守、地面积水/杂物 | 降低安全事故风险 |

### 2.3 Natural Language Inputs

v0 必须支持或可稳定模拟以下指令：

- “现在后厨有没有安全隐患？”
- “帮我看灶台区域是否异常。”
- “过去 10 分钟有没有人进入禁区？”
- “操作台有没有未戴帽/口罩的情况？”
- “只看入口摄像头，帮我总结最近异常。”
- “这条告警是误报，帮我记录一下原因。”

v1 增加：

- “为什么判断这是异常？”
- “今天有哪些后厨安全问题？”
- “把重复的灶台告警合并一下。”

### 2.4 User Stories

#### Story 1: 自然语言发起巡检

As a 门店店长, I want to 在飞书群里直接问“现在后厨有没有安全隐患”, so that 我不用打开传统监控软件也能快速知道当前风险。

Acceptance Criteria:

- 系统能接收飞书群消息或本地 webhook 模拟消息。
- 系统能识别指令意图为 `safety_check`。
- 系统能在未指定点位时覆盖 3 个预置摄像头。
- 系统必须返回至少 1 条最高风险结果或明确返回“未发现高风险异常”。
- 返回内容必须包含点位、ROI、时间范围、结论和下一步建议。

#### Story 2: 指定区域查询

As a 值班主管, I want to 只查看灶台区域是否异常, so that 我能优先处理高风险明火事件。

Acceptance Criteria:

- “灶台”“明火”“油锅”等关键词必须映射到 `stove_fire_03`。
- 事件检测范围必须限定为灶台 ROI 和其支持事件。
- 若发现明火无人值守，风险等级应为 `high`。
- 若画面不确定，应返回 `medium` 或 `low` 置信度，并建议人工确认。

#### Story 3: 告警卡片处置

As a 值班主管, I want to 在飞书卡片上确认异常或标记误报, so that 系统能形成处置记录和后续优化依据。

Acceptance Criteria:

- 每条告警必须生成唯一 `alert_id`。
- 卡片必须包含“确认异常”“标记误报”“继续追问”三个动作。
- 点击“确认异常”后，反馈日志 `user_action` 记录为 `confirm_abnormal`。
- 点击“标记误报”后，反馈日志 `user_action` 记录为 `mark_false_positive`，并要求或模拟记录 `feedback_reason`。
- 反馈日志必须包含 `alert_id`、`operator`、`created_at`。

#### Story 4: 证据解释追问

As a 门店店长, I want to 追问“为什么判断异常”, so that 我能理解告警依据，而不是盲目信任模型。

Acceptance Criteria:

- v1 支持基于上一条 `alert_id` 的解释。
- 解释必须引用事件规则和证据帧描述。
- 解释必须说明置信度来源，例如连续帧、ROI 命中、人物/明火关系。
- 如果无上一条告警上下文，系统应提示用户指定告警或重新发起巡检。

#### Story 5: 今日巡检摘要

As a 区域运营, I want to 查看今日异常摘要, so that 我能判断门店管理问题是否集中在某类点位或事件。

Acceptance Criteria:

- v1 支持输出当日告警总数、按风险等级统计、按事件类型统计。
- 摘要必须区分已确认异常、误报和待确认。
- 摘要必须列出 1-3 条需要复盘的 bad case。
- 若当天无记录，应返回“暂无告警记录”，而不是报错。

### 2.5 Non-Goals

MVP 不做以下事项：

- 不直接接入真实生产 RTSP 摄像头，v0 使用模拟图片或视频帧。
- 不建设完整传统监控大屏。
- 不建设多门店权限、组织架构和工单系统。
- 不承诺生产级准确率、生产级稳定性或已完成 PMF。
- 不让 AI 自动代替人工完成现场处置；所有高风险告警都必须由人工确认。
- 不把飞书仅当通知通道，而是作为 LUI 入口和轻量处置台。

---

## 3. AI System Requirements

### 3.1 Agent Chain

核心链路：

```text
用户自然语言指令
-> parse_intent
-> select_camera
-> sample_frames
-> detect_event
-> summarize_evidence
-> send_alert_card
-> log_bad_case
```

v0 允许 `send_alert_card` 使用飞书真实卡片或本地 JSON/card preview 模拟；`detect_event` 允许使用 VLM API 或 mock 检测结果，但输出结构必须一致。

### 3.2 Tool Requirements

| Tool | 输入 | 输出 | v0 要求 | v1 增强 |
|---|---|---|---|---|
| `parse_intent` | 用户文本、会话上下文 | 意图、时间范围、点位关键词、事件关键词 | 支持 5 条核心指令 | 支持追问和上一条告警上下文 |
| `select_camera` | 意图、区域、事件关键词 | 摄像头 ID、ROI、候选事件 | 预置 3 个摄像头映射 | 支持多点位聚合查询 |
| `sample_frames` | 摄像头 ID、时间范围 | 关键帧列表、采样说明 | 从本地模拟素材读取 | 支持连续帧窗口和干扰样本 |
| `detect_event` | 关键帧、ROI、事件规则 | 事件结果、置信度、证据 | VLM 或 mock 均可 | 加入连续帧和阈值判断 |
| `summarize_evidence` | 事件结果、帧描述、规则 | 告警摘要、风险等级、建议动作 | 输出卡片字段 | 支持“为什么异常”解释 |
| `send_alert_card` | 告警摘要、按钮配置 | 飞书卡片或模拟卡片 | 返回告警卡片 | 支持日报摘要卡片 |
| `log_bad_case` | 反馈动作、原因、告警上下文 | 反馈记录、bad case 记录 | JSON/CSV 持久化 | 追加优化建议字段 |

### 3.3 Event Taxonomy

| Event Type | 中文名 | 适用点位 | 触发条件 | 默认风险 | SOP |
|---|---|---|---|---|---|
| `unauthorized_entry` | 非工作人员进入 | 后厨入口 | 入口 ROI 出现疑似非工作人员或禁区进入 | medium | 通知值班主管现场确认 |
| `missing_cap_or_mask` | 未戴帽/口罩 | 后厨入口、操作台 | 人员头部/面部防护缺失，置信度 >= 0.7 | medium | 提醒现场整改并记录 |
| `open_flame_unattended` | 明火无人值守 | 明火/灶台 | 灶台 ROI 有明火，连续帧未发现人员靠近 | high | 2 分钟内现场确认 |
| `messy_countertop` | 台面杂乱 | 操作台 | 操作台 ROI 出现明显杂物堆积或卫生异常 | low | 纳入巡检摘要 |
| `obstruction_or_low_confidence` | 遮挡/低置信度 | 全部点位 | 光线暗、遮挡、多人重叠或模型置信度不足 | low | 建议人工复核，不触发高危告警 |

### 3.4 Detection Rules

v0 基线规则：

- 单次查询必须返回结构化 `EventResult`，即使没有异常也返回 `normal` 结论。
- `confidence >= 0.75` 且事件为高风险时，可生成高风险告警。
- `0.5 <= confidence < 0.75` 时，不得直接使用确定性措辞，必须表达为“疑似”并建议人工确认。
- `confidence < 0.5` 时，默认输出低置信度或无明确异常，不触发高风险告警。
- 同一查询中多个异常并存时，按 `high > medium > low` 返回主告警，并在备注中列出次要发现。

v1 轻量规则：

- 连续 3 帧命中同一异常时，才升级为稳定告警。
- 同一摄像头、同一事件、5 分钟内重复出现时，合并为一条重复告警摘要。
- 用户追问原因时，解释必须基于 ROI、帧描述、规则和置信度，不得编造未观察到的细节。

### 3.5 Evaluation Strategy

结果层：

- `effective_alert_rate = confirmed_abnormal_alerts / total_alerts`
- `feedback_completion_rate = feedback_count / alert_card_count`
- `inspection_time_saved` 通过演示脚本估算：用户从提问到获得结论 <= 30 秒。

过程层：

- `intent_parse_accuracy`：核心指令意图解析正确率。
- `roi_hit_rate`：选择正确摄像头和 ROI 的比例。
- `event_detection_accuracy`：模拟样本中事件识别正确率。
- `explanation_pass_rate`：追问解释是否包含规则、证据和置信度。

系统层：

- `card_send_success_rate`：卡片发送或模拟渲染成功率。
- `vlm_call_failure_rate`：视觉模型调用失败比例。
- `duplicate_alert_rate`：v1 中同类重复告警占比。
- `bad_case_record_completeness`：误报/漏报记录字段完整率。

---

## 4. Technical Specifications

### 4.1 Architecture Overview

推荐工程结构按以下边界实现：

```text
Feishu Group / Local Demo Input
-> API Layer: FastAPI webhook or local CLI/demo endpoint
-> Agent Orchestrator: intent parsing and tool routing
-> Camera Scene Config: camera points, ROI, event rules
-> Frame Sampler: local image/video-frame assets
-> Vision Analyzer: VLM API adapter or mock detector
-> Evidence Summarizer: alert result and explanation generator
-> Card Renderer: Feishu card JSON or local preview
-> Storage: alerts, feedback, bad cases, eval logs
```

架构约束：

- UI/交互层不得直接读取或改写检测逻辑，应通过 Agent/API 层调用。
- 视觉检测输出必须先标准化为 `EventResult`，再进入卡片生成。
- mock 检测与真实 VLM 检测必须共用同一输出 schema，方便后续替换。
- 每完成一个可运行功能后，应执行对应 lint/test/check。
- 若后续产生新的架构坑或安全经验，应追加到 `docs/ARCHITECTURE.md` 或 `docs/SECURITY.md`。

### 4.2 Integration Points

飞书集成：

- 接收消息事件：机器人接收群消息，提取用户自然语言指令。
- 发送消息：分析完成后发送文本或交互式卡片。
- 交互卡片：提供确认异常、标记误报、继续追问按钮。
- 事件回调：处理按钮点击，写入反馈日志。

本地演示降级：

- 若飞书事件订阅暂未完成，可用本地 HTTP endpoint 或 CLI 模拟用户输入。
- 若飞书卡片发送暂不可用，可输出卡片 JSON 并保存为 demo artifact。
- 若 VLM API 不可用，可使用基于样本标注的 mock detector，保证链路不断。

### 4.3 Data Shapes

#### Camera Scene Config

```json
{
  "camera_id": "stove_fire_03",
  "camera_name": "后厨 03 号摄像头",
  "location": "明火/灶台",
  "roi_name": "灶台 ROI",
  "supported_events": ["open_flame_unattended", "obstruction_or_low_confidence"],
  "sample_assets": [
    "assets/samples/stove_fire/normal_001.jpg",
    "assets/samples/stove_fire/abnormal_unattended_001.jpg",
    "assets/samples/stove_fire/ambiguous_dark_001.jpg"
  ]
}
```

Required fields:

- `camera_id`
- `camera_name`
- `location`
- `roi_name`
- `supported_events`
- `sample_assets`

#### Event Result

```json
{
  "alert_id": "alert_20260417_001",
  "event_type": "open_flame_unattended",
  "camera_id": "stove_fire_03",
  "roi": "灶台 ROI",
  "time_range": "14:10-14:12",
  "risk_level": "high",
  "confidence": 0.78,
  "evidence_frames": [
    "assets/samples/stove_fire/abnormal_unattended_001.jpg"
  ],
  "evidence_summary": "灶台区域存在明火，连续多帧未检测到人员靠近。",
  "suggested_action": "请值班主管 2 分钟内确认现场。"
}
```

Required fields:

- `event_type`
- `camera_id`
- `roi`
- `time_range`
- `risk_level`
- `confidence`
- `evidence_frames`
- `evidence_summary`
- `suggested_action`

#### Feishu Alert Card

```json
{
  "alert_type": "明火区疑似无人值守",
  "point_area": "后厨 03 号摄像头 / 灶台 ROI",
  "time_range": "14:10-14:12",
  "evidence_frame_description": "灶台区域存在明火，连续多帧未检测到人员靠近。",
  "confidence": "中高，0.78",
  "suggested_action": "请值班主管 2 分钟内确认现场。",
  "buttons": ["确认异常", "标记误报", "继续追问"],
  "remark": "若连续出现，进入今日巡检摘要。"
}
```

Card fields:

- 告警类型
- 点位/区域
- 时间范围
- 证据帧描述
- 置信度
- 建议动作
- 按钮：确认异常、标记误报、继续追问
- 备注/是否纳入日报

#### Feedback Log

```json
{
  "alert_id": "alert_20260417_001",
  "user_action": "mark_false_positive",
  "feedback_reason": "画面角落有人，但被灶台遮挡，模型误判无人值守。",
  "operator": "shift_supervisor",
  "created_at": "2026-04-17T14:15:00+08:00",
  "next_optimization": "增加遮挡场景样本；明火无人值守规则加入人员距离和遮挡说明。"
}
```

Required fields:

- `alert_id`
- `user_action`
- `feedback_reason`
- `operator`
- `created_at`
- `next_optimization`

### 4.4 Security & Privacy

- v0 不接入真实门店生产摄像头，不保存真实人员敏感影像。
- 所有 demo 素材应使用公开素材、模拟素材或脱敏素材。
- 飞书 token、app secret、VLM API key 不得写入代码和文档，应使用环境变量或本地配置文件。
- 告警和反馈日志不得包含无关个人身份信息。
- 高风险结论必须保留“人工确认”环节，避免 AI 直接替代现场处置。
- 需求定义清楚后，每次迭代需对照本 PRD，避免功能漂移。

---

## 5. Risks & Roadmap

### 5.1 Phased Rollout

#### v0: 最小闭环

目标：问一句 -> 出卡片 -> 人工反馈。

功能范围：

- 预置 3 个摄像头点位。
- 预置 6-10 张模拟监控图片或视频帧。
- 支持 5 条核心自然语言查询。
- 支持飞书卡片或本地卡片 JSON 输出。
- 支持确认异常、标记误报、继续追问入口。
- 记录告警、反馈和 bad case。

v0 Done:

- “现在后厨有没有安全隐患？”能完成全链路演示。
- 灶台异常能返回高风险告警卡片。
- 误报点击后能写入 feedback log。
- VLM 不可用时 mock detector 可完成同样输出。

#### v1: 轻量产品化

目标：更像真实监控产品，体现数据驱动迭代。

功能范围：

- 告警等级：高/中/低。
- 重复告警合并。
- 支持追问：“为什么判断异常？”
- 输出今日巡检摘要。
- bad case 表记录误报原因、漏报原因和下一步优化。

v1 Done:

- 同一摄像头同一事件 5 分钟内重复出现可合并。
- 今日摘要能按风险等级和事件类型统计。
- 追问解释包含 ROI、证据帧、规则和置信度。
- bad case 记录可用于下一轮 prompt/规则/阈值优化。

#### v2: 后续扩展，不纳入当前 MVP 必交付

候选方向：

- RTSP/真实摄像头接入调研。
- 多门店点位管理。
- 多维表格沉淀异常记录。
- 周报/日报自动生成。
- 更细的 ROI 标注和事件规则配置。

### 5.2 Technical Risks

| 风险 | 表现 | 影响 | 缓解方案 |
|---|---|---|---|
| VLM 幻觉 | 编造画面细节或过度确定 | 告警可信度下降 | 强制输出证据字段；低置信度必须人工确认 |
| 误报 | 正常画面被判断异常 | 用户疲劳 | 置信度阈值、连续帧规则、误报反馈 |
| 漏报 | 异常未发现 | 安全风险 | bad case 复盘、补充样本、规则迭代 |
| 延迟 | 用户提问后卡片返回慢 | 演示体验变差 | 本地 mock 降级；限制样本数量 |
| 卡片回调失败 | 按钮点击未记录 | 闭环中断 | 本地日志兜底；回调失败提示重试 |
| 重复告警 | 同一异常反复推送 | 值守疲劳 | v1 加入 5 分钟合并窗口 |
| demo 数据偏差 | 样本过少或过于理想 | 无法体现专业性 | 加入正常、异常、易误判三类素材 |

---

## 6. Test Plan

### 6.1 PRD Acceptance

- 每个 v0 功能均有可检查的验收条件。
- v1 能力与 v0 能力明确分开。
- 文档不宣称已完成 PMF、生产接管或生产级准确率。
- 文档包含非目标、风险控制、安全约束和降级策略。
- 数据结构足够明确，工程实现不需要重新决定核心字段。

### 6.2 Product Flow Scenarios

| 场景 | 输入 | 期望结果 |
|---|---|---|
| 广义后厨安全巡检 | “现在后厨有没有安全隐患？” | 返回最高风险当前告警或明确无高风险异常 |
| 指定灶台查询 | “帮我看灶台区域是否异常。” | 选择 `stove_fire_03` 和灶台 ROI |
| 入口时间窗口查询 | “过去 10 分钟有没有人进入禁区？” | 选择 `kitchen_entrance_01` 和入口相关事件 |
| 操作台卫生查询 | “操作台有没有未戴帽/口罩的情况？” | 选择 `prep_counter_02`，返回防护或台面事件 |
| 误报反馈 | 点击“标记误报”并填写原因 | 写入 feedback log 和 bad case |
| 证据追问 | “为什么判断异常？” | 返回基于上一条告警的证据解释 |

### 6.3 Evaluation Scenarios

- 正常帧不应生成高风险告警。
- 异常帧必须包含事件、ROI、置信度、证据和建议动作。
- 模糊帧或遮挡帧应返回低/中置信度，并建议人工确认。
- v1 中重复告警应被合并为摘要。
- 反馈动作必须更新 bad case 记录。
- VLM 调用失败时，mock detector 应返回相同 schema 的结果。

---

## 7. Assumptions

- PRD 面向工程落地，同时保留面试/demo 所需的产品叙事。
- MVP 范围锁定为 `v0 + v1轻量`。
- 飞书是主交互入口；钉钉只作为未来渠道扩展，不进入 v0/v1 必交付。
- v0 使用模拟或公开监控帧，不接真实 RTSP。
- 本 MVP 验证产品闭环和 Agent 行为，不验证生产级监控准确率。
- 如果工程实现中发现更安全或更清晰的架构边界，应同步更新对应文档。
