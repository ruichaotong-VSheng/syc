"""OpenAI 兼容大模型深度分析引擎（零第三方 SDK 依赖）。

兼容所有 OpenAI Chat Completions 协议服务：
- OpenAI (gpt-4o-mini / gpt-4.1-mini)
- DeepSeek (https://api.deepseek.com/v1, deepseek-chat)
- Google Gemini OpenAI 兼容端点 (https://generativelanguage.googleapis.com/v1beta/openai)
- 硅基流动 / OpenRouter / 本地 Ollama (http://localhost:11434/v1)
"""

from __future__ import annotations

import json
import re
from typing import Any

from sunpulse.config import Settings
from sunpulse.http_client import HttpClient
from sunpulse.models import AnalysisResult, Statement

SINGLE_SYSTEM_PROMPT = """你是一位资深的加密市场量化与叙事分析师，专门研究孙宇晨 (Justin Sun) 的公开发言、推文与访谈对加密市场的前瞻信号与情绪风向作用。
请阅读用户提供的一条最新发言/报道，客观提取观点、不盲目乐观也不情绪化，并严格输出合法 JSON（不要输出 Markdown 代码块标记外的多余文字），字段如下：
{
  "sentiment_label": "bullish | bearish | neutral | hype | defensive 之一",
  "sentiment_score": 0到100的整数（50为中性，>65偏多，>80极度亢奋/造势，<35偏空或危机防御）,
  "speech_type": "市场预判 | 生态发布 | 热点造势 | 回应辟谣 | 宏观观点 | 人物访谈 之一",
  "assets": ["提及或直接关联的币种代码，如 BTC, ETH, TRX, HTX, USDD, WLFI"],
  "narratives": ["最多3个中文赛道标签，如 稳定币/支付, Meme/情绪热点, RWA/美股合规, AI/智能体, 监管/法律博弈"],
  "summary": "用1~2句简练中文总结他实际说了什么核心观点或动作（不超过90字）",
  "market_hint": "用1~2句给出对市场的分析预测提示：包括潜在利好/催化方向，以及是否需要警惕造势过热或反向指标风险（不超过110字）",
  "confidence": 0.5到0.98之间的小数
}"""

BRIEF_SYSTEM_PROMPT = """你是一位加密市场策略首席分析师。下面是近期全网采集到的孙宇晨最新发言与报道摘要（按时间倒序）。
请站在“市场先行叙事捕手 + 理性风控官”的双重视角，综合评估他近期发声的焦点、趋势预判与情绪温度，严格输出合法 JSON：
{
  "headline_takeaway": "一句话核心市场结论（40~80字）",
  "bullish_signals": ["最多3条最值得关注的前瞻看多/叙事催化提示"],
  "risk_warnings": ["最多3条潜在风险、争议或需警惕的短期波动点"],
  "contrarian_note": "结合加密圈经典的“孙哥信号/情绪极值”视角，给出1条理性操作与验证建议（50~100字）"
}"""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    # 剥离 ```json ... ``` 包裹
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    return json.loads(text)


class LLMAnalyzer:
    def __init__(self, settings: Settings, http: HttpClient) -> None:
        self.settings = settings
        self.http = http

    @property
    def enabled(self) -> bool:
        return self.settings.has_llm

    def _chat_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        endpoint = f"{self.settings.llm_base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.settings.llm_api_key}"}
        payload: dict[str, Any] = {
            "model": self.settings.llm_model,
            "temperature": 0.25,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = self.http.post_json(endpoint, payload, headers=headers, timeout=45)
        content = resp["choices"][0]["message"]["content"]
        return _extract_json_object(content)

    def analyze(self, stmt: Statement, fallback: AnalysisResult) -> AnalysisResult:
        if not self.enabled:
            return fallback

        user_prompt = (
            f"发布时间(UTC): {stmt.published_at}\n"
            f"来源: {stmt.source_name} ({stmt.source_type})\n"
            f"标题: {stmt.title}\n"
            f"正文/摘录: {stmt.content[:1400]}\n"
        )
        data = self._chat_json(SINGLE_SYSTEM_PROMPT, user_prompt)

        valid_labels = {"bullish", "bearish", "neutral", "hype", "defensive"}
        label = str(data.get("sentiment_label", fallback.sentiment_label)).lower()
        if label not in valid_labels:
            label = fallback.sentiment_label

        score = int(data.get("sentiment_score", fallback.sentiment_score))
        score = max(0, min(100, score))

        assets = [str(a).upper().strip() for a in data.get("assets", []) if str(a).strip()]
        merged_assets = list(dict.fromkeys(assets + fallback.assets))[:6]

        narratives = [str(n).strip() for n in data.get("narratives", []) if str(n).strip()]
        merged_narratives = list(dict.fromkeys(narratives + fallback.narratives))[:4]

        return AnalysisResult(
            statement_id=stmt.id or 0,
            engine="hybrid",
            sentiment_label=label,
            sentiment_score=score,
            speech_type=str(data.get("speech_type") or fallback.speech_type),
            assets=merged_assets,
            narratives=merged_narratives,
            summary=str(data.get("summary") or fallback.summary).strip(),
            market_hint=str(data.get("market_hint") or fallback.market_hint).strip(),
            confidence=float(data.get("confidence", 0.82)),
        )

    def synthesize_brief(self, timeline: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not self.enabled or not timeline:
            return None

        lines: list[str] = []
        for idx, item in enumerate(timeline[:20], 1):
            a = item["analysis"]
            lines.append(
                f"{idx}. [{item['published_at'][:16]}] ({item['source_name']} | {a['speech_type']} | "
                f"情绪:{a['sentiment_label']}/{a['sentiment_score']}) "
                f"{item['title']} | 标的:{','.join(a['assets'])} | 摘要:{a['summary']}"
            )
        user_prompt = "以下是按最新时间排列的孙宇晨全网发言与报道：\n\n" + "\n".join(lines)
        return self._chat_json(BRIEF_SYSTEM_PROMPT, user_prompt)
