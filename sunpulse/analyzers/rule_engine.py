"""零依赖中英双语本地量化规则引擎。

即使不配置任何大模型 API Key，也能对孙宇晨的全网发言完成：
1. 提及标的识别（BTC / ETH / TRX / HTX / USDD / WLFI / SOL 等）
2. 核心叙事赛道打标（稳定币、Meme、AI、RWA、监管合规、宏观政治等）
3. 发言类型分类（市场预判、生态发布、热点造势、回应辟谣、宏观观点、人物访谈）
4. 情绪量化打分 (0~100) 与市场提示生成
"""

from __future__ import annotations

import re

from sunpulse.models import AnalysisResult, Statement

ASSET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("BTC", re.compile(r"\b(btc|bitcoin)\b|比特币|大饼", re.IGNORECASE)),
    ("ETH", re.compile(r"\b(eth|ethereum)\b|以太坊|以太", re.IGNORECASE)),
    ("TRX", re.compile(r"\b(trx|tron)\b|波场", re.IGNORECASE)),
    ("HTX", re.compile(r"\b(htx|huobi)\b|火币|火必", re.IGNORECASE)),
    ("USDD", re.compile(r"\busdd\b", re.IGNORECASE)),
    ("USDT", re.compile(r"\b(usdt|tether)\b|泰达", re.IGNORECASE)),
    ("FDUSD", re.compile(r"\b(fdusd|first digital)\b", re.IGNORECASE)),
    ("USD1", re.compile(r"\busd1\b", re.IGNORECASE)),
    ("WLFI", re.compile(r"\b(wlfi|world liberty financial)\b", re.IGNORECASE)),
    ("TRUMP", re.compile(r"\b(\$?trump)\b|特朗普币", re.IGNORECASE)),
    ("SUN", re.compile(r"\b(sunpump|sundog|sun\.io|\$sun)\b", re.IGNORECASE)),
    ("BTT", re.compile(r"\b(btt|bittorrent)\b", re.IGNORECASE)),
    ("SOL", re.compile(r"\b(sol|solana)\b", re.IGNORECASE)),
    ("DOGE", re.compile(r"\b(doge|dogecoin)\b|狗狗币", re.IGNORECASE)),
    ("BNB", re.compile(r"\b(bnb|binance)\b|币安", re.IGNORECASE)),
]

NARRATIVE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("稳定币/支付", re.compile(r"稳定币|支付|结算|usdt|usdd|fdusd|usd1|stablecoin|payment|treasury|tusd", re.IGNORECASE)),
    ("Meme/情绪热点", re.compile(r"meme|模因|土狗|sunpump|banana|香蕉|热点|狂热|pepe|doge|trump", re.IGNORECASE)),
    ("AI/智能体", re.compile(r"(?:^|[^A-Za-z])ai(?:[^A-Za-z]|$)|人工智能|agent|智能体|大模型|llm|deepseek|openai|gpu", re.IGNORECASE)),
    ("抗量子/底层安全", re.compile(r"quantum|后量子|抗量子|量子安全|post-quantum|security rollout|安全升级", re.IGNORECASE)),
    ("RWA/美股合规", re.compile(r"(?:^|[^A-Za-z])rwa(?:[^A-Za-z]|$)|国债|美股|纳斯达克|nasdaq|ipo|上市|etf|现货|代币化|tokenized|wall street", re.IGNORECASE)),
    ("监管/法律博弈", re.compile(r"(?:^|[^A-Za-z])sec(?:[^A-Za-z]|$)|诉讼|和解|监管|合规|起诉|法院|lawsuit|settlement|regulator|compliance|insolvency|破产|冻结|sued|accuses", re.IGNORECASE)),
    ("DeFi/生态质押", re.compile(r"defi|质押|staking|tvl|链上|gas|免手续费|layer\s?2|公链|协议|流动性|liquidity", re.IGNORECASE)),
    ("宏观/政经周期", re.compile(r"降息|美联储|fed|宏观|牛市|熊市|周期|特朗普|trump|大选|关税|tariff|白宫|政策", re.IGNORECASE)),
    ("交易所/资金动向", re.compile(r"交易所|上币|提币|储备|鲸鱼|增持|买入|加仓|抛售|转入|ftx|exchange|listing|whale|accumulate|buy|sell", re.IGNORECASE)),
]

GOSSIP_PATTERN = re.compile(r"约会|绯闻|恋情|女友|八卦|分手|曾颖|谷爱凌|dating|romance|gossip", re.IGNORECASE)

BULLISH_TERMS = [
    ("bullish", 12), ("牛市", 14), ("大涨", 12), ("看多", 14), ("新高", 13), ("ath", 12),
    ("突破", 10), ("breakout", 10), ("surge", 10), ("rally", 11), ("soar", 11), ("moon", 10),
    ("买入", 10), ("增持", 11), ("加仓", 11), ("抄底", 12), ("accumulate", 11), ("buy", 7),
    ("launch", 8), ("上线", 8), ("合作", 8), ("partnership", 9), ("record", 8), ("里程碑", 9),
    ("milestone", 9), ("growth", 8), ("增长", 8), ("看好", 12), ("信心", 9), ("optimistic", 11),
    ("supercycle", 14), ("超级周期", 14), ("all in", 12), ("all-in", 12), ("万亿", 10), ("trillion", 10),
    ("approval", 10), ("批准", 10), ("和解", 10), ("settle", 9), ("pause", 6), ("win", 8),
    ("zero fee", 9), ("免手续费", 9), ("upgrade", 8), ("升级", 8), ("ipo", 9), ("nasdaq", 9),
    ("overreacting", 14), ("过度反应", 14), ("量子安全", 9), ("post-quantum", 9), ("quantum-resistant", 9),
    ("rollout", 7), ("deliver", 7), ("硬仗", 6),
]

BEARISH_TERMS = [
    ("bearish", 12), ("熊市", 13), ("暴跌", 14), ("崩盘", 15), ("crash", 14), ("plunge", 13),
    ("dump", 12), ("抛售", 11), ("减持", 10), ("风险", 8), ("risk", 7), ("warning", 9),
    ("警告", 9), ("诈骗", 14), ("fraud", 14), ("scam", 14), ("insolvent", 15), ("资不抵债", 15),
    ("破产", 15), ("bankrupt", 15), ("lawsuit", 11), ("起诉", 11), ("调查", 10), ("probe", 10),
    ("hack", 13), ("被盗", 13), ("黑客", 13), ("freeze", 10), ("冻结", 11), ("脱锚", 13),
    ("depeg", 13), ("指控", 11), ("accuse", 11), ("sec charges", 12), ("争议", 8), ("controversy", 8),
]

HYPE_TERMS = [
    "everything", "historic", "history", "big news", "huge", "重磅", "史诗", "颠覆",
    "下一个", "百倍", "千倍", "100x", "banana", "香蕉", "太空", "space", "火星",
    "买下", "拍下", "dinner", "晚宴", "announcement", "stay tuned", "敬请期待",
]

DEFENSIVE_TERMS = [
    "辟谣", "回应", "澄清", "不实", "造谣", "fud", "deny", "denies", "refute",
    "false", "rumor", "谣言", "维权", "起诉", "悬赏", "bounty", "insolvent",
]

PREDICTION_TERMS = [
    "预测", "预判", "未来", "周期", "趋势", "目标", "年内", "今年", "明年", "将会",
    "predict", "forecast", "expect", "will reach", "cycle", "future", "outlook", "target", "bull run",
]


class RuleAnalyzer:
    """本地规则分析器：速度快、确定性强、零 API 成本。"""

    def analyze(self, stmt: Statement) -> AnalysisResult:
        text = f"{stmt.title}\n{stmt.content}"
        lower_text = text.lower()

        assets = self._extract_matches(text, ASSET_PATTERNS)
        narratives = self._extract_matches(text, NARRATIVE_PATTERNS)

        bull_score = 0
        bear_score = 0
        for kw, weight in BULLISH_TERMS:
            if kw in lower_text:
                bull_score += weight
        for kw, weight in BEARISH_TERMS:
            if kw in lower_text:
                bear_score += weight

        hype_hits = sum(1 for kw in HYPE_TERMS if kw in lower_text)
        defensive_hits = sum(1 for kw in DEFENSIVE_TERMS if kw in lower_text)
        prediction_hits = sum(1 for kw in PREDICTION_TERMS if kw in lower_text)

        # 计算 0~100 情绪分
        raw_score = 52 + min(bull_score, 42) - min(bear_score, 45) + min(hype_hits * 4, 10)
        sentiment_score = max(5, min(96, int(round(raw_score))))

        # 确定情绪标签
        if defensive_hits >= 2 or (defensive_hits >= 1 and bear_score >= 12):
            sentiment_label = "defensive"
            sentiment_score = min(sentiment_score, 45)
        elif bear_score >= 18 and bear_score > bull_score + 6:
            sentiment_label = "bearish"
        elif hype_hits >= 2 and sentiment_score >= 62:
            sentiment_label = "hype"
        elif sentiment_score >= 60:
            sentiment_label = "bullish"
        elif sentiment_score <= 40:
            sentiment_label = "bearish"
        else:
            sentiment_label = "neutral"

        # 花边八卦类报道识别与市场降噪
        is_gossip = bool(GOSSIP_PATTERN.search(text)) and not narratives
        if is_gossip:
            return AnalysisResult(
                statement_id=stmt.id or 0,
                engine="rule",
                sentiment_label="neutral",
                sentiment_score=50,
                speech_type="花边/非市场",
                assets=assets,
                narratives=["花边/舆论噪音"],
                summary=f"[花边/非市场] {stmt.title[:90]}",
                market_hint="非直接市场基本面言论（八卦/舆论噪音），建议忽略，不纳入交易决策权重。",
                confidence=0.8,
            )

        # 分类发言类型
        speech_type = self._classify_speech_type(
            stmt, narratives, prediction_hits, defensive_hits, hype_hits, bull_score
        )

        # 生成中文要点摘要与市场提示
        summary = self._build_summary(stmt, speech_type, assets, narratives)
        market_hint = self._build_market_hint(
            sentiment_label, sentiment_score, speech_type, assets, narratives
        )

        confidence = 0.62
        if assets:
            confidence += 0.08
        if narratives:
            confidence += 0.08
        if abs(sentiment_score - 50) >= 15:
            confidence += 0.07

        return AnalysisResult(
            statement_id=stmt.id or 0,
            engine="rule",
            sentiment_label=sentiment_label,
            sentiment_score=sentiment_score,
            speech_type=speech_type,
            assets=assets,
            narratives=narratives,
            summary=summary,
            market_hint=market_hint,
            confidence=round(min(confidence, 0.88), 2),
        )

    @staticmethod
    def _extract_matches(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[str]:
        found: list[str] = []
        for label, pat in patterns:
            if pat.search(text):
                found.append(label)
        return found

    @staticmethod
    def _classify_speech_type(
        stmt: Statement,
        narratives: list[str],
        prediction_hits: int,
        defensive_hits: int,
        hype_hits: int,
        bull_score: int,
    ) -> str:
        if stmt.source_type == "youtube":
            return "人物访谈"
        if defensive_hits >= 1 and ("监管/法律博弈" in narratives or defensive_hits >= 2):
            return "回应辟谣"
        if prediction_hits >= 1:
            return "市场预判"
        if hype_hits >= 2:
            return "热点造势"
        if "宏观/政经周期" in narratives or "RWA/美股合规" in narratives:
            return "宏观观点"
        if "DeFi/生态质押" in narratives or "稳定币/支付" in narratives or bull_score >= 12:
            return "生态发布"
        return "市场动态"

    @staticmethod
    def _build_summary(
        stmt: Statement,
        speech_type: str,
        assets: list[str],
        narratives: list[str],
    ) -> str:
        asset_txt = "、".join(assets[:4]) if assets else "加密市场整体"
        narr_txt = " / ".join(narratives[:2]) if narratives else "综合行业动态"
        snippet = stmt.title[:90] + ("…" if len(stmt.title) > 90 else "")
        return f"[{speech_type}] 围绕 {asset_txt}（{narr_txt}）：{snippet}"

    @staticmethod
    def _build_market_hint(
        sentiment_label: str,
        sentiment_score: int,
        speech_type: str,
        assets: list[str],
        narratives: list[str],
    ) -> str:
        focus_assets = "/".join(assets[:3]) if assets else "TRX 与主流币"
        focus_narr = narratives[0] if narratives else "情绪主线"

        if sentiment_label == "hype":
            return (
                f"高调造势信号（情绪 {sentiment_score}）：关注 {focus_assets} 短期脉冲热度，"
                f"同时警惕情绪过热后的“利好兑现/反向指标”回撤风险。"
            )
        if sentiment_label == "defensive":
            return (
                f"防御/危机公关信号：涉及 {focus_assets} 及 {focus_narr} 争议，"
                f"短期需防流动性波动与关联资产折价，等待实锤进展。"
            )
        if sentiment_label == "bearish":
            return (
                f"偏空/风险暴露信号：与 {focus_assets} 相关的监管或资金风险升温，"
                f"建议降低杠杆并密切观察链上稳定币流向。"
            )
        if sentiment_label == "bullish":
            if speech_type == "市场预判":
                return (
                    f"先行看多预判（情绪 {sentiment_score}）：重点锚定 {focus_narr} 与 {focus_assets}，"
                    f"可结合成交量与资金费率验证是否形成板块共振。"
                )
            return (
                f"偏多催化信号：聚焦 {focus_narr}，留意 {focus_assets} 及波场/HTX 关联生态的联动弹性。"
            )
        return (
            f"中性观察信号：信息聚焦 {focus_narr}（{focus_assets}），"
            f"暂未出现极端情绪极值，建议持续跟踪后续表态密度。"
        )
