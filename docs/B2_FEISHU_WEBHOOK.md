# B2 飞书接入骨架

B2 的目标是把 B1 的本地链路接到飞书消息和交互卡片：

```text
飞书群消息
-> /feishu/events webhook
-> AIWatchmanAgent
-> FrameAnnotation
-> EventResult
-> 飞书交互卡片
-> 卡片按钮回调
-> feedback / bad case
```

当前实现保持低依赖，使用 Python 标准库 HTTP server，不额外引入 FastAPI。

## 本地模拟运行

```bash
.venv/bin/python demo_cli.py serve-feishu --host 127.0.0.1 --port 8787 --annotator mock
```

健康检查：

```bash
curl http://127.0.0.1:8787/
```

模拟飞书消息事件：

```bash
curl -X POST http://127.0.0.1:8787/feishu/events \
  -H 'Content-Type: application/json' \
  -d '{
    "header": {"event_type": "im.message.receive_v1"},
    "event": {
      "sender": {"sender_id": {"open_id": "ou_demo"}},
      "message": {
        "chat_id": "oc_demo",
        "content": "{\"text\":\"现在后厨有没有安全隐患？\"}"
      }
    }
  }'
```

模拟卡片按钮回调：

```bash
curl -X POST http://127.0.0.1:8787/feishu/events \
  -H 'Content-Type: application/json' \
  -d '{
    "event": {
      "operator": {"operator_id": {"open_id": "ou_demo"}},
      "action": {
        "value": {
          "alert_id": "替换为真实 alert_id",
          "user_action": "mark_false_positive",
          "feedback_reason": "现场确认该告警为误报。"
        }
      }
    }
  }'
```

## 接真实飞书

配置环境变量：

```bash
export FEISHU_APP_ID='cli_xxx'
export FEISHU_APP_SECRET='xxx'
export FEISHU_ENABLE_SEND='1'
export FEISHU_PUBLIC_BASE_URL='https://你的公网地址'
```

启动服务后，用公网隧道把 `/feishu/events` 暴露给飞书开放平台事件订阅。`FEISHU_PUBLIC_BASE_URL` 用于生成证据图片的公网链接，应填写当前 cloudflared/ngrok 等隧道根地址，不要带 `/feishu/events`。

当前支持：

- URL verification challenge。
- `im.message.receive_v1` 消息事件解析。
- 交互卡片 JSON 构造。
- 卡片按钮动作解析。
- `confirm_abnormal` / `mark_false_positive` 反馈记录。
- 卡片按钮点击后的可见响应：返回 Toast，并将原卡片更新为“已确认异常 / 已标记误报 / 继续追问”结果态。
- `查看证据图片` 按钮：展示本次 Agent 抽取并用于判断的证据帧路径、证据说明；配置公网根地址后可从飞书打开原图。
- `/assets/samples/...` 本地素材静态访问，仅开放 MVP 样本目录，供证据图片按钮使用。
- 无密钥时本地返回 `feishu_card` JSON，方便调试。

### 按钮点击后的响应结构

飞书卡片回传交互要求业务服务端在 3 秒内响应。当前本地服务对按钮回调返回：

```json
{
  "toast": {
    "type": "warning",
    "content": "已记录：误报样本"
  },
  "card": {
    "type": "raw",
    "data": {
      "config": {"wide_screen_mode": true, "update_multi": true},
      "header": {
        "template": "orange",
        "title": {"tag": "plain_text", "content": "已标记误报"}
      },
      "elements": []
    }
  }
}
```

因此按钮点击后应看到两类变化：

- 客户端弹出 Toast，提示本次按钮操作已被服务端接收。
- 原告警卡片替换为结果态卡片，按钮收起，显示告警 ID、处理结果、处理人、处理说明和闭环状态。

### 证据图片按钮测试

新告警卡片会额外出现：

```text
查看证据图片
```

点击后应看到：

- Toast：“已展示本次判断使用的证据图片”。
- 卡片标题变为“证据图片”。
- 卡片展示 `告警 ID`、`点位/区域`、`证据图片`、`证据说明`、`查看人`。
- 若设置了 `FEISHU_PUBLIC_BASE_URL`，卡片内会出现“打开原图”按钮和公网图片地址。
- 证据卡片仍保留“确认异常 / 标记误报 / 继续追问”，便于看图后继续闭环。

本地验证图片访问：

```bash
curl -s -o /dev/null -w '%{http_code} %{content_type}\n' \
  http://127.0.0.1:8787/assets/samples/kitchen_entrance/entrance.jpg
```

如果飞书端打不开原图，优先检查：

- `FEISHU_PUBLIC_BASE_URL` 是否是当前公网隧道根地址。
- 飞书开放平台事件订阅是否已经重新发布。
- 公网地址下的 `/assets/samples/...` 是否可被外部访问。

## 文件

- `ai_watchman/feishu.py`：飞书事件解析、卡片构造、OpenAPI client。
- `ai_watchman/feishu_server.py`：本地 webhook HTTP server。
- `tests/test_feishu.py`：飞书消息、卡片、反馈回调测试。
