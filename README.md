# SunPulse · 孙宇晨全网言论追踪与市场风向标

> 按最新时间全网采集 **孙宇晨 (Justin Sun)** 的公开言论、X 推文、媒体报道与访谈/AMA，自动提炼情绪温度、核心叙事与关联标的，生成可交互的暗黑量化看板与市场预测辅助提示。

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776ab.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Zero Required Deps](https://img.shields.io/badge/Core%20Dependencies-Zero-brightgreen.svg)](#快速开始)

---

## 为什么做 SunPulse？

在加密市场，孙宇晨对行业周期、稳定币支付、Meme 情绪热点、美股/监管动向的发声往往极其超前，同时他的高频造势又常常成为市场情绪极值的温度计。

**SunPulse** 致力于把零散分布在新闻媒体、X 平台和视频访谈中的公开言论**按时间线自动归档、去重并量化解读**，帮助你从两个视角审视信号：
1. **先行叙事雷达**：追踪他连续提及的新赛道与核心标的（BTC / ETH / TRX / HTX / USDD / WLFI / RWA / AI / Meme）。
2. **情绪温度与风控提示**：识别「前瞻预判」「生态发布」「高调造势」「辟谣防御」等不同发言模式，避免在情绪过热时盲目追高。

---

## 核心特性

- **全网多源聚合（插件化 + 自动降级）**
  - **加密与财经媒体**：Google News 中/英文专题检索（覆盖律动、PANews、Foresight、吴说、CoinDesk 等）+ PANews / Cointelegraph / Decrypt / CryptoSlate / Bitcoinist / CoinDesk 直连 RSS。
  - **X (`@justinsuntron`) 多级适配器**：按优先级自动尝试 `X API v2` → `RSSHub` → `Nitter` → `Google News X 实时引用索引`。
  - **YouTube 访谈与 AMA**：订阅频道 Atom RSS + 全网访谈/AMA/播客专题检索 + 可选 `youtube-transcript-api` 字幕自动抽取。
  - **行情快照与 24h/7d 历史回测**：自动拉取 BTC / ETH / TRX / HTX 实时行情（Gate.io → CoinGecko → Binance → Kraken 多源降级），并匹配多周期历史 K 线计算每条发言发布后 **24h / 7d 的真实涨跌幅与分组胜率**（直观检验「先行指标」vs「造势反向指标」）。
- **双引擎分析（开箱即用，零成本也能跑）**
  - **无 API Key**：自动运行内置中英双语量化规则引擎（标的提取 + 赛道打标 + 发言分类 + 0~100 情绪打分 + 市场提示）。
  - **配置 LLM API Key**：兼容 **OpenAI / DeepSeek / Gemini / 硅基流动 / OpenRouter / 本地 Ollama**，自动升级为「AI 深度解读 + 规则校验」双引擎并生成全局策略研报。
- **开箱即用的开源交付**
  - SQLite 自动指纹去重，严格按发布时间倒序排列。
  - 一键输出单文件暗黑量化看板（`docs/index.html`，无外部 CDN 依赖，直接支持 **GitHub Pages**）、Markdown 简报（`docs/latest_report.md`）与标准 JSON Feed（`docs/feed.json`）。
  - 内置 GitHub Actions（`.github/workflows/update-pulse.yml`），Fork 后配置可选 Secrets 即可每 4 小时全自动更新上线。

---

## 项目架构

```text
sunpulse/
├── .github/workflows/update-pulse.yml   # 每 4 小时自动抓取与更新看板
├── sunpulse/
│   ├── cli.py                           # CLI 命令行入口 (run / collect / analyze / build / stats)
│   ├── config.py                        # .env 与环境变量配置加载
│   ├── models.py                        # Statement / AnalysisResult / MarketBrief 模型
│   ├── storage.py                       # SQLite 持久化与去重存储
│   ├── http_client.py                   # 健壮 HTTP 客户端（支持代理与重试）
│   ├── collectors/
│   │   ├── news_rss.py                  # 加密与财经媒体 RSS 采集器
│   │   ├── twitter_x.py                 # X (@justinsuntron) 多级降级适配器
│   │   ├── youtube.py                   # YouTube 访谈/AMA 与字幕采集器
│   │   └── market.py                    # BTC/ETH/TRX 行情快照采集器
│   ├── analyzers/
│   │   ├── rule_engine.py               # 零依赖中英双语本地规则引擎
│   │   ├── llm_engine.py                # OpenAI 兼容大模型深度引擎
│   │   └── pipeline.py                  # 双引擎调度与全局市场研报聚合
│   └── exporters/
│       ├── dashboard.py                 # 单文件暗黑量化仪表盘 HTML 生成器
│       └── reports.py                   # Markdown 简报与 JSON Feed 导出器
├── tests/test_sunpulse.py               # 单元测试套件
└── docs/                                # 输出产物（可直接作为 GitHub Pages 根目录）
```

---

## 快速开始

### 1. 安装（核心零第三方依赖，Python 3.10+ 直接跑）

```bash
git clone https://github.com/<your-username>/sunpulse.git
cd sunpulse
python3 -m venv .venv
source .venv/bin/activate

# 基础安装（零外部依赖即可完整运行）
pip install -e .

# 可选：安装 Scrapling 解析加速与 YouTube 字幕提取增强
pip install -e ".[all]"
```

### 2. 一键全网采集 + 分析 + 生成看板

```bash
sunpulse run
```

运行完成后，用浏览器直接打开生成的 `docs/index.html` 即可查看交互式看板，或阅读 `docs/latest_report.md`。

### 3. 开启大模型深度解读（可选）

复制 `.env.example` 为 `.env`，填入任意 OpenAI 兼容 API（如 DeepSeek、OpenAI、Gemini、Ollama）：

```bash
cp .env.example .env
```

以 DeepSeek 为例：

```env
LLM_API_KEY=sk-your-key
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_MODEL=deepseek-chat
```

重新执行 `sunpulse run`，系统会自动对最新言论进行 AI 深度观点提炼与市场预测汇总。

### 4. 常用 CLI 子命令

```bash
sunpulse run --sources news,x,youtube --limit 150   # 全流程运行（采集 + 分析 + 回测 + 看板）
sunpulse collect --sources news,x                   # 仅抓取并去重入库
sunpulse analyze --force                            # 对最新条目执行双引擎分析（支持 DEEPSEEK_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY 自动识别）
sunpulse backtest --limit 260                       # 单独执行发布后 24h / 7d BTC & TRX 胜率回测
sunpulse build                                      # 重新生成看板、回测表、Markdown 与 JSON
sunpulse stats                                      # 查看数据库统计与最新 5 条言论
```

---

## 一键部署到 GitHub Pages（全自动运行）

1. Fork 本仓库。
2. 在仓库 `Settings -> Pages` 中，将 Branch 设为 `main`，目录选择 `/docs`。
3. （可选）在 `Settings -> Secrets and variables -> Actions` 中添加：
   - `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`（开启 AI 深度研报）
   - `X_BEARER_TOKEN`（直连 X 官方 API v2）
   - `WEBHOOK_URL`（飞书/钉钉/Discord 定时推送）
4. 在 `Actions` 页面手动触发一次 `Update SunPulse Dashboard`，之后每 4 小时自动更新。

---

## 免责声明

> 本项目为开源信息聚合与市场情绪研究工具，仅抓取互联网公开可访问的信息并基于规则/大模型进行自动化总结。所有输出内容（包括情绪温度、叙事标签、市场提示等）**均不构成任何形式的投资、交易或财务建议**。加密货币市场波动剧烈，请务必独立思考并自行承担风险（DYOR）。

## License

[MIT License](LICENSE)
