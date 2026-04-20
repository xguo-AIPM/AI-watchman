# 飞书接入与测试复盘

日期：2026-04-19
阶段：B2 飞书真实联调
结论：飞书接入问题已解决。根因是公网地址变化后，飞书应用后台配置已修改，但应用版本未发布，导致线上事件订阅仍未使用最新配置。

---

## 1. 最终链路

```text
飞书群消息
-> 飞书开放平台事件订阅
-> cloudflared 公网地址
-> http://127.0.0.1:8787/feishu/events
-> AIWatchmanAgent
-> FrameAnnotation
-> EventResult
-> 飞书交互卡片
-> 卡片按钮回调
-> feedback / bad case / metrics
```

当前服务入口：

```bash
.venv/bin/python demo_cli.py serve-feishu --host 0.0.0.0 --port 8787 --annotator mock
```

真实视觉标注版本：

```bash
.venv/bin/python demo_cli.py serve-feishu --host 0.0.0.0 --port 8787 --annotator qwen
```

---

## 2. 飞书应用配置流程

### 2.1 创建应用

- 应用类型：企业自建应用。
- 应用能力：机器人。
- 应用名称：`AI Watchman 一见视觉值守员`。
- 应用用途：接收群消息巡检指令，返回交互卡片，并处理按钮反馈。

### 2.2 配置权限

至少需要：

- 接收群消息事件。
- 机器人发送消息。
- 发送交互式卡片。
- 处理交互卡片回调。

如果后续要读取飞书消息中的图片/附件，再补资源读取权限。

### 2.3 配置事件订阅

请求地址：

```text
https://<cloudflared-domain>/feishu/events
```

订阅事件：

```text
im.message.receive_v1
```

卡片回调地址同样使用：

```text
https://<cloudflared-domain>/feishu/events
```

当前开发阶段建议先不启用事件加密。进入正式环境后，需要补 token 校验和加密解密。

### 2.4 发布应用版本

这是本次最大的坑：

> 飞书开发者后台修改配置后，不等于线上立刻生效。必须创建/更新版本并发布，否则真实群聊仍可能使用旧事件订阅 URL 或旧权限。

每次修改以下内容后都要重新发布：

- 事件订阅 URL。
- 卡片回调 URL。
- 机器人权限。
- 消息权限。
- 可用范围或测试群配置。

---

## 3. 本地与公网服务流程

### 3.1 启动本地服务

同一个终端里设置环境变量并启动服务：

```bash
cd AI-watchman

export FEISHU_APP_ID='cli_xxx'
export FEISHU_APP_SECRET='xxx'
export FEISHU_ENABLE_SEND='1'

.venv/bin/python demo_cli.py serve-feishu --host 0.0.0.0 --port 8787 --annotator mock
```

注意：

- `export` 和启动服务必须在同一个 shell/session 中。
- 如果重启服务，必须重新确认环境变量仍存在。
- 不要把 `APP_SECRET` 写进代码、文档或日志。

### 3.2 启动公网隧道

推荐使用 HTTP2，避免 QUIC 在不稳定网络下 timeout：

```bash
cloudflared tunnel --protocol http2 --url http://127.0.0.1:8787
```

拿到公网地址后，飞书后台配置：

```text
https://<cloudflared-domain>/feishu/events
```

如果公网地址变化，需要：

1. 修改飞书后台事件订阅 URL。
2. 修改卡片回调 URL。
3. 重新发布应用版本。
4. 在群里重新测试。

---

## 4. 测试顺序

### 4.1 本地健康检查

```bash
curl http://127.0.0.1:8787/
```

预期：

```json
{"ok": true, "service": "ai-watchman-feishu-b2"}
```

### 4.2 公网健康检查

```bash
curl https://<cloudflared-domain>/
```

预期同上。

### 4.3 飞书 URL challenge

飞书后台配置事件订阅时，服务应返回：

```json
{"challenge": "..."}
```

### 4.4 飞书群消息测试

在测试群里发：

```text
现在后厨有没有安全隐患？
```

预期：

- `metrics.jsonl` 出现完整 query 链路。
- `alerts.jsonl` 写入告警卡片。
- `feishu_events.jsonl` 出现 `message_received` 和 `card_send_success`。
- 群里出现 AI Watchman 交互卡片。

### 4.5 卡片按钮测试

点击：

```text
确认异常
```

检查：

```bash
tail -n 1 data/logs/feedback.jsonl
```

点击：

```text
标记误报
```

检查：

```bash
tail -n 1 data/logs/bad_cases.jsonl
```

点击后的飞书端预期：

- 按钮点击后应弹出 Toast，例如“已记录：确认异常”或“已记录：误报样本”。
- 原告警卡片应更新为结果态卡片，标题变为“已确认异常”或“已标记误报”。
- 结果态卡片不再展示原按钮，避免同一告警被连续重复点击。
- 卡片配置包含 `update_multi=true`，用于让同一条卡片在群内呈现一致处理状态。
- 本地日志新增 `card_action_response`，指标日志新增 `card_action_handled`。

点击：

```text
查看证据图片
```

检查：

```bash
tail -n 3 data/logs/feishu_events.jsonl
tail -n 3 data/logs/metrics.jsonl
```

预期：

- 飞书弹出 Toast：“已展示本次判断使用的证据图片”。
- 原卡片更新为“证据图片”结果态，展示本次抽取并用于判断的 `assets/samples/...` 图片路径。
- 如果已配置 `FEISHU_PUBLIC_BASE_URL`，证据卡片出现“打开原图”按钮。
- `feishu_events.jsonl` 出现 `card_action_evidence`。
- `metrics.jsonl` 出现 `card_action_handled`，并记录 `evidence_frame_count`。

---

## 5. 诊断日志

### 5.1 飞书事件日志

```bash
tail -f data/logs/feishu_events.jsonl
```

关键阶段：

- `payload_received`：飞书事件已到服务。
- `message_received`：服务识别为群消息。
- `card_send_skipped`：服务生成了卡片但没有发回飞书。
- `card_send_error`：调用飞书发送 API 失败。
- `card_send_success`：飞书发送 API 成功。
- `card_action_feedback`：卡片按钮反馈已处理。
- `card_action_response`：卡片按钮已返回可见响应，包含 Toast 和结果态卡片。
- `card_action_evidence`：用户点击“查看证据图片”，服务端已返回证据帧结果态卡片。

### 5.2 Agent 指标日志

```bash
tail -f data/logs/metrics.jsonl
```

关键阶段：

- `query_received`
- `intent_parsed`
- `camera_selected`
- `frames_sampled`
- `frames_annotated`
- `events_detected`
- `card_generated`
- `query_completed`
- `feedback_recorded`

### 5.3 数据闭环日志

```bash
tail -f data/logs/alerts.jsonl
tail -f data/logs/frame_annotations.jsonl
tail -f data/logs/feedback.jsonl
tail -f data/logs/bad_cases.jsonl
```

---

## 6. 踩坑总结

### 坑 1：飞书后台配置修改后未发布

表现：

- 本地服务和公网 URL 都能访问。
- 飞书后台看起来配置已修改。
- 但真实群消息无响应，或仍打到旧配置。

根因：

- 飞书应用配置修改后需要发布新版本才会在线上生效。

解决：

- 每次修改事件订阅 URL、权限、回调 URL 后，都创建版本并发布。

### 坑 2：公网地址变化后只改了本地 tunnel

表现：

- `curl https://新公网地址/feishu/events` 正常。
- 飞书仍没有反应。

根因：

- 飞书后台仍使用旧公网地址，或修改后未发布。

解决：

- 更新飞书后台 URL。
- 重新发布应用。
- 再做 URL challenge 和群消息测试。

### 坑 3：服务收到了消息但没有发卡片

表现：

- `metrics.jsonl` 有 `query_received` 和 `query_completed`。
- 群里没有卡片。
- `feishu_events.jsonl` 出现 `card_send_skipped`。

常见原因：

- `FEISHU_ENABLE_SEND` 不是 `1`。
- `FEISHU_APP_ID` 或 `FEISHU_APP_SECRET` 缺失。
- 启动服务的 shell 没有 export 环境变量。

解决：

- 在同一个终端中 export 环境变量并重启服务。

### 坑 4：权限修改后没有重新发布

表现：

- 服务尝试调用飞书 API。
- `feishu_events.jsonl` 出现 `card_send_error`。
- 飞书返回无权限、应用不可用或机器人不可发送。

解决：

- 在飞书后台确认权限。
- 发布新版本。
- 确认机器人已加入测试群。

### 坑 5：cloudflared 默认 QUIC 不稳定

表现：

```text
failed to dial to edge with quic: timeout: no recent network activity
```

根因：

- QUIC 基于 UDP，部分网络对 UDP 长连接不稳定。

解决：

```bash
cloudflared tunnel --protocol http2 --url http://127.0.0.1:8787
```

必要时：

```bash
cloudflared tunnel --edge-ip-version 4 --protocol http2 --url http://127.0.0.1:8787
```

### 坑 6：只看群聊结果，不看服务端日志

表现：

- 群里没反应，不知道是飞书没打来、服务没解析、还是发送失败。

解决：

- 每次联调同时开三个窗口：
  - AI Watchman 服务。
  - cloudflared。
  - `tail -f data/logs/feishu_events.jsonl data/logs/metrics.jsonl`。

---

## 7. 推荐联调窗口布局

窗口 A：AI Watchman 服务

```bash
export FEISHU_APP_ID='cli_xxx'
export FEISHU_APP_SECRET='xxx'
export FEISHU_ENABLE_SEND='1'
.venv/bin/python demo_cli.py serve-feishu --host 0.0.0.0 --port 8787 --annotator mock
```

窗口 B：公网隧道

```bash
cloudflared tunnel --protocol http2 --url http://127.0.0.1:8787
```

窗口 C：日志观察

```bash
tail -f data/logs/feishu_events.jsonl data/logs/metrics.jsonl
```

窗口 D：本地辅助测试

```bash
curl http://127.0.0.1:8787/
curl https://<cloudflared-domain>/
```

---

## 8. 当前状态

- 飞书真实接入问题已定位并解决。
- 真实原因：应用配置修改后未发布。
- 当前 B2 链路已具备真实联调条件。
- 下一步可以继续推进：
  - 用 Qwen 标注器替换 mock 做真实视觉演示；
  - 增加 `Verification Token` 校验；
  - 增加事件加密解密；
  - 补充日报摘要、追问解释和重复告警合并。
