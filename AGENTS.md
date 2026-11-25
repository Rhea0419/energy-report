# 智擎商研 (ZhiQing ThinkTank) — AI Agent Handoff

> 写于 2026-07-17，最近更新 2026-11-17（grok 接手 + 大家啦 API 升级已记录）。接手此项目的 AI Agent 请先读完本文档。

---

## 0. 本机运行环境（接手必读）

- **网络**：国内网络环境下，`dajiala.com`、`supabase`、`smm.cn` 可直连；`x.ai` / `api.x.ai` / `huggingface.co` 被墙，需走本机 Clash 代理 `127.0.0.1:7897`。
- **运行 Grok Build**：本机已装 `grok`（xAI 本地编码 Agent）。运行前需 export 代理 + API Key（x.ai 被墙，缺了跑不了）：
  ```bash
  export HTTPS_PROXY=http://127.0.0.1:7897 HTTP_PROXY=http://127.0.0.1:7897 ALL_PROXY=http://127.0.0.1:7897
  export XAI_API_KEY="xai-..."   # xAI API Key（console.x.ai 建）
  ```
- **Python**：SMM 拉数必须用系统 `/usr/bin/python3`（hermes venv 无 openpyxl）。

---

## 1. 项目概览

**智擎商研**是一个能源行业信息监测平台，服务于采购研究中心研究员。覆盖新能源（风电/光伏/储能/火电/招投标）原材料价格追踪和公众号文章监测。

| 项目 | 值 |
|------|-----|
| 线上地址 | https://rhea0419-energy-report.hf.space |
| GitHub | https://github.com/Rhea0419/energy-report |
| 本地路径 | `/Users/rhea/energy-report` |
| 部署平台 | HuggingFace Spaces (Docker + cpu-basic) |
| HF 账号 | Rhea0419（已订阅 PRO） |
| 数据库 | Supabase (项目: `cpgehvzvovmbdnjeuqid`) |
| 价格数据 | SQLite (`seed-data/prices.db`) |
| AI 模型 | OpenRouter → `anthropic/claude-4.6-sonnet` |

## 2. 目录结构

```
energy-report/
├── Dockerfile                    # Docker 部署配置
├── backend/
│   ├── main.py                   # FastAPI 入口 (uvicorn, port 7860)
│   ├── analyzer.py               # OpenRouter AI 文章分析
│   ├── collector.py              # 大家啦 API 文章采集
│   ├── config.py                 # 配置常量（公众号列表等）
│   ├── prices.py                 # SMM 价格数据访问层 (SQLite)
│   ├── reporter.py               # 月报生成（旧版）
│   ├── structured_report.py      # 结构化月报（政策/主题/技术三部分）
│   ├── scheduler.py              # 定时任务（8:30/18:30 分析新文章）
│   ├── storage.py                # Supabase REST API 存储层
│   ├── weekly.py                 # 周报 docx 管理
│   └── pdf_extractor.py          # PDF 提取
├── frontend/
│   └── index.html                # 单页 SPA，8 栏目
└── seed-data/
    ├── prices.db                 # SMM 价格 SQLite（9 品种，约 188KB）
    ├── weekly/                   # 周报 docx 文件
    ├── 采购研究月报/              # 往期月报 PDF
    ├── special-reports/          # 往期专题报告 docx/pdf
    ├── ai-reports/               # AI 热点解读报告 (.md)
    └── past-reports/             # 往期月报 markdown
```

## 3. 8 个前端栏目

1. **周报数据追踪** — SMM 9 品种价格卡片+折线图
2. **月报信息洞察** — 政策动态+技术视野+主题卡片
3. **AI 热点解读** — 报告列表+公文格式渲染+ECharts
4. **往期周报** — docx 下载
5. **往期月报** — PDF 下载
6. **文章列表** — 卡片式+标签筛选
7. **数据看板** — 统计概览
8. **往期专题报告** — docx/pdf 下载

移动端（≤1024px）用顶部横向标签栏替代侧边栏。

## 4. 最近完成的工作

### 4.1 Space 恢复（2026-07-17）

- HF 对 Docker Space 免费 cpu-basic 要求 PRO 订阅
- 用户订阅 PRO 后恢复
- 修复了 `main.py` 中 `lifespan` 函数里的 tar 解压代码（加了 try/except）
- 手动运行 `sync_prices.sh` 同步了缺失一周的价格数据

### 4.2 价格数据更新至 2026-07-16

- 9 品种最新数据已在线上

### 4.3 公众号采集接口排查（2026-11-17）

- 实测 12 个公众号：11 活 + 1 死（储能领跑者联盟）
- 发现大家啦 API 升级：参数 `name`→`nickname`、分页 `total_page`→offset 游标，`collector.py` 已失效（详见第 10 节）

## 5. 部署流程

### 代码部署（Docker Space 需 rebuild）

```bash
# 1. 上传修改的文件
hf upload Rhea0419/energy-report backend/main.py backend/main.py --repo-type space

# 2. 触发 Docker 重建（不是 restart！）
hf spaces restart Rhea0419/energy-report --factory-reboot

# 3. 等待 60-90 秒，验证
curl -s "https://rhea0419-energy-report.hf.space/"
```

⚠️ `restart` ≠ `factory_reboot`。Docker Space 的文件通过 COPY 打入镜像，单纯 restart 不会更新文件。

### 价格数据部署

```bash
# 完整流程：拉取 → 复制 → 上传 → 重建
bash ~/.hermes/scripts/sync_prices.sh
```

此脚本由 cron 每天 18:00 自动执行，同时也有一个 cron job (`aa5c4fec34ad`) 在 18:00 Mon-Fri 拉 SMM 数据。

## 6. 关键凭据

| 凭据 | 位置 |
|------|------|
| HuggingFace Token | `~/.cache/huggingface/token` |
| SMM Token | `~/.hermes/.smm_token` |
| SMM 账号 | 16601772191 |
| OpenRouter API Key | 环境变量 `ANTHROPIC_API_KEY`（已配在 HF Space） |
| Supabase 凭据 | HF Space 环境变量 (`SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_SECRET`) |
| 大家啦 API Key | HF Space 环境变量 `DAJIALA_KEY` |

## 7. Supreme 数据库

- URL: `https://cpgehvzvovmbdnjeuqid.supabase.co`
- Anon key: `sb_publishable_71VDWn2-ZkoYk8qi5wbFtQ_N95tLeC7`
- Service role: `sb_secret_YRt2zZNOHyWHkGABqWmbBQ_ol5reJe`
- 表: `articles` (主键 appmsgid)

### Supabase 最大坑

⚠️ **免费项目 1 周无活动自动暂停** → 域名 NXDOMAIN → 所有依赖端点 500。但用户已订阅 HF PRO，这不等于 Supabase 不会暂停。Supabase 是独立服务，需要定期有请求保持活跃。

⚠️ 新建表后必须：`ALTER TABLE articles DISABLE ROW LEVEL SECURITY;`

⚠️ SQL Editor 可能假成功，必须用 curl POST 验证 RLS 确实关了。

## 8. SMM 价格数据

### 9 个品种

| product_id | 品种 | 单位 | 频率 |
|---|---|---|---|
| 201102250392 | 1#银 | 元/千克 | 日度 |
| 202501060001 | N型致密料 | 元/千克 | 日度 |
| 202212050001 | 碳酸锂指数 | 元/吨 | 日度 |
| 201102250311 | A00铝 | 元/吨 | 日度 |
| 201102250376 | 1#电解铜 | 元/吨 | 日度 |
| 202401150001 | PCS 1725kW | 元/kW | 周度 |
| 202406250001 | PCS 2500kW | 元/kW | 周度 |
| 202601160010 | LFP 314Ah | 元/Wh | 周度 |
| 202211090001 | LFP 280Ah | 元/Wh | 周度 |

### 数据流

```
SMM API → fetch_smm.py → commodities/data/prices.db
                                    ↓ cp
                    energy-report/seed-data/prices.db
                                    ↓ hf upload + factory_reboot
                    HF Space (Docker 容器内 /app/seed-data/prices.db)
```

### 拉数据

```bash
# 务必用系统 Python（hermes venv 没 openpyxl）
/usr/bin/python3 /Users/rhea/Documents/Kapathy/commodities/fetch_smm.py
```

### Token 过期

重新登录 `user-old.smm.cn/center_auth` → 更新 `~/.hermes/.smm_token`

## 9. AI 分析状态

- **OpenRouter 余额已用完**（402 Payment Required）
- AI 月报主题报告已回退到数据聚合模式
- 充值后恢复

## 10. 大家啦 API（公众号采集）— ⚠️ 接口已升级（2026-11-17 实测）

采集通道：`POST https://www.dajiala.com/fbmain/monitor/v3/post_history`，Key 在 `backend/local_config.py`（本地）和 HF Space 环境变量 `DAJIALA_KEY`（生产），两处一致。

**接口变化（2026-11 起，旧代码已失效）：**
- 请求参数：`name` → **`nickname`**（发 `name` 会返回 `code=105`「参数错误，建议采用 ghid、url 或 nickname」）
- 分页：`total_page`（页码）→ **`offset`（游标）+ `is_end`（0/1，1=结束）**，已无 `total_page` 字段
- 公众号名字段：`mp_nickname` → `nickname`；ghid：`mp_ghid` → `ghid`
- 不变：`remain_money`（余额）、`data`（文章数组，字段 `appmsgid`/`title`/`post_time_str`/`url`/`digest` 仍在）、`cost_money`（每次扣费约 0.16 元）

**当前状态：`collector.py` 已坏**——`_call_api` 发 `name`、翻页读 `total_page`，导致每次采集返回 code=105，一篇文章都收不到。修复点：`_call_api` 里 `name`→`nickname`；`collect_account` 翻页改 offset 游标 + is_end 判断；`mp_nickname`/`mp_ghid` 改读 `nickname`/`ghid`。

**公众号清单（2026-11-17 实测）：**
- 活跃 11 个：北极星储能网 / 北极星电力网 / 北极星风力发电网 / 北极星光伏学社 / 北极星火力发电网 / 北极星太阳能光伏网 / CCPA风电混塔分会 / 储能头条 / 风电头条 / 光伏头条 / 光伏們
- 新死号：储能领跑者联盟（`code=107`「公众号不存在」）
- 更早删除的 7 个死号：海上风电 / 黑鹰光伏 / 索比光伏网 / 索比咨询 / 线缆哥 / 中国电力报 / 中国招标投标协会

## 11. 常见陷阱

1. **Docker Space restart ≠ rebuild** → 必须 `--factory-reboot`
2. **Supabase 免费项目自动暂停** → NXDOMAIN，需手动 Resume
3. **RLS 必须禁用** → 否则所有写操作 401
4. **prices.db 数据不更新** → 检查 cron 是否跑、cp 到 seed-data 了没、factory_reboot 了没
5. **HF Space 环境变量覆盖代码默认值** → 换库需同时更新 env var
6. **国内 HF 被墙** → 用 hf-mirror.com 做 API 调用，Space URL 不受影响
7. **SMM fetch 用系统 python3** → `/usr/bin/python3`
8. **前端 JS 字符串拼接严禁内嵌复杂 onclick** → 用 data 属性+事件委托
9. **月报洞察不要双栏** → 用户明确要求单列布局
10. **AI 写报告严禁编造数据** → 不确定的数字直接删除
11. **大家啦采集返回 code=105** → 接口参数已从 `name` 改成 `nickname`（2026-11），改 `collector.py` 的 `_call_api`；分页读 `total_page` 已失效，改用 `offset` + `is_end`

## 12. Cron 定时任务

| 名称 | 时间 | 功能 |
|------|------|------|
| 智擎商研-价格每日同步 | 每天 18:00 | fetch_smm → cp → hf upload → factory_reboot |
| SMM每日价格更新 | Mon-Fri 18:00 | 拉取 SMM 原始数据 |
| 公众号文章监控 | Mon-Fri 8:00, 18:00 | 采集公众号文章 |
| 奥地利岗位周报 | 每周一 9:00 | LinkedIn 岗位搜索 |

## 13. 用户偏好

- 免费部署优先（但 HF PRO 已订阅）
- 蓝白简洁 UI（#3B82F6 主色）
- 移动端优先、卡片式 > 表格
- 全自动化（不要手动点按钮）
- 数据不能丢（HF 重建清零是最大痛点）
- 报告要有 PDF/docx 下载
- 向领导汇报：业务视角，不堆砌技术参数
- 文件读写避免 read_file+write_file 连环损坏 → 用终端 Python 脚本
- Vision 模型用本地 Ollama + MiniCPM-V-4.6

## 14. 相关技能文档

Hermes Agent 中 `zhiqing-energy-report` skill 包含更详细的参考文件：

- `references/supabase-rebuild.md` — Supabase 重建流程
- `references/supabase-auto-pause.md` — 自动暂停诊断
- `references/price-sync-cron.md` — 价格同步流水线
- `references/chart-system.md` — 图表系统规范
- `references/report-style-guide.md` — 报告撰写规范
- `references/frontend-patterns.md` — 前端代码模式
- `references/dead-accounts-dajiala.md` — 死号清单
- `references/supply-chain-map.md` — 供应链图谱页面
