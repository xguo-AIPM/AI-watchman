# GitHub Publishing Guide

本地仓库已按公开发布整理。远程发布需要 GitHub 账号授权，当前环境没有可用的 `gh` CLI 或 HTTPS token，因此需要在本机完成一次登录/建库。

## 公开前检查

已经配置为不提交：

- `.env` 和真实密钥
- `data/logs/` 运行日志
- `AGENTS.md` 本地 agent 指令
- `docs/我的推进进度.txt` 个人推进记录
- `.venv/` 虚拟环境
- `models/` 本地模型权重
- `assets/samples/**/*.jpg|jpeg|png|webp` 真实图片素材

推荐发布前再运行：

```bash
git status --short --ignored
git diff --cached --check
git grep -n -E '(/home/gx|cli_[0-9a-f]{12,}|oc_[0-9a-f]{12,}|ou_[0-9a-f]{12,}|om_[0-9a-f]{12,}|sk-[A-Za-z0-9]{20,}|trycloudflare\.com)' HEAD
python3 -m unittest discover -s tests
```

## 方式 A：网页创建仓库

1. 打开 GitHub：https://github.com/new
2. Owner 选择 `xguo-AIPM`
3. Repository name 填 `AI-watchman`
4. Visibility 选择 `Public`
5. 不要勾选初始化 README、`.gitignore` 或 License，本地已经有这些文件
6. 创建后回到本地执行：

```bash
git remote -v
git push -u origin main
```

## 方式 B：安装 GitHub CLI

```bash
gh auth login
gh repo create xguo-AIPM/AI-watchman --public --source=. --remote=origin --push
```

如果远程已存在：

```bash
git push -u origin main
```

## 当前本地远程地址

```bash
origin  https://github.com/xguo-AIPM/AI-watchman.git
```
