# 跨境物流在途 & 库存日报（飞书 → GitHub 自动日报）

数据来自飞书多维表格 **在途数据统计表** 与 **各仓库存汇总表**，
每天北京时间 **10:00** 由 GitHub Actions 自动拉取并更新页面。

## 仓库结构

```
template.html                 # 页面模板（含数据占位标记）
build.py                      # 拉取飞书数据 → 生成 index.html
index.html                    # 生成的日报页面（Actions 自动提交）
.github/workflows/daily-update.yml
```

## 一次性配置

### 1. 推送到 GitHub

```bash
git init
git add .
git commit -m "init: 飞书自动日报"
git branch -M main
git remote add origin <你的仓库地址>
git push -u origin main
```

### 2. 配置 Secrets

仓库 → **Settings → Secrets and variables → Actions → New repository secret**：

| Name | Value |
|---|---|
| `FEISHU_APP_ID` | 飞书自建应用的 App ID |
| `FEISHU_APP_SECRET` | 飞书自建应用的 App Secret |

### 3. 飞书侧准备

1. 在 [飞书开放平台](https://open.feishu.cn/) 创建**企业自建应用**。
2. 开通权限（权限管理 → 搜索并开通）：
   - `bitable:app:readonly`（查看多维表格）
3. 发布应用版本并通过审核。
4. 打开目标多维表格 → 右上角 **分享 → 添加文档应用** → 选中该应用，授予可阅读权限。
   （应用没有文档权限时，接口会返回 99991672 / 1254302 等错误。）

### 4. 开启 GitHub Pages

仓库 → **Settings → Pages → Build and deployment → Source** 选择 **GitHub Actions**。
工作流构建成功后，日报地址为：

```
https://<你的用户名>.github.io/<仓库名>/
```

## 运行方式

| 触发 | 说明 |
|---|---|
| 定时 | 每天 02:00 UTC（北京时间 10:00）自动运行 |
| 手动 | Actions → 「每日日报更新」→ **Run workflow** |
| 推送 | 修改 `template.html` / `build.py` 并推送到 main 时会立即重建 |

> GitHub 定时任务在高峰期可能延迟数分钟，属正常现象。
> 另注意：公开仓库 **60 天无活动** 后 GitHub 会自动暂停定时工作流，到 Actions 页面重新启用即可（每日数据提交一般可保持活跃）。

## 本地调试

```bash
export FEISHU_APP_ID=xxx
export FEISHU_APP_SECRET=xxx
python build.py        # 生成 index.html，浏览器直接打开即可
```

## 数据口径

- **在途批次状态**：取表内「是否正常 / 超出日期」字段；未装柜（无装柜时间）单独标黄。
- **周转状态**：按在仓货值加权平均，≤90 天正常 · 91–180 天关注 · >180 天预警。
- **筛选**：页面顶部支持国家/地区、项目、关键词（批次、物流商、备注）联动筛选。
