"""SQLite 持久化存储层：负责言论去重入库、分析结果绑定与按最新时间排序检索。"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from sunpulse.models import AnalysisResult, MarketAssetQuote, Statement


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS statements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    url TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_type TEXT NOT NULL,
    published_at TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'zh',
    author TEXT NOT NULL DEFAULT 'Justin Sun / 孙宇晨',
    raw_meta TEXT NOT NULL DEFAULT '{}',
    collected_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_statements_published_at ON statements(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_statements_source_type ON statements(source_type);

CREATE TABLE IF NOT EXISTS analyses (
    statement_id INTEGER PRIMARY KEY,
    engine TEXT NOT NULL,
    sentiment_label TEXT NOT NULL,
    sentiment_score INTEGER NOT NULL,
    speech_type TEXT NOT NULL,
    assets TEXT NOT NULL DEFAULT '[]',
    narratives TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    market_hint TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.65,
    analyzed_at TEXT NOT NULL,
    FOREIGN KEY(statement_id) REFERENCES statements(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS market_snapshots (
    symbol TEXT PRIMARY KEY,
    price_usd REAL NOT NULL,
    change_24h_pct REAL NOT NULL,
    source TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backtest_returns (
    statement_id INTEGER PRIMARY KEY,
    btc_entry REAL,
    btc_ret_24h REAL,
    btc_ret_7d REAL,
    trx_entry REAL,
    trx_ret_24h REAL,
    trx_ret_7d REAL,
    evaluated_at TEXT NOT NULL,
    FOREIGN KEY(statement_id) REFERENCES statements(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS run_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at TEXT NOT NULL,
    collector_summary TEXT NOT NULL,
    new_items INTEGER NOT NULL DEFAULT 0,
    analyzed_items INTEGER NOT NULL DEFAULT 0
);
"""


class PulseStorage:
    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def upsert_statements(self, statements: list[Statement]) -> tuple[int, int]:
        """批量写入言论，按 fingerprint 去重。返回 (新增条数, 跳过重复条数)。"""
        inserted = 0
        skipped = 0
        with self._connect() as conn:
            for item in statements:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO statements (
                        fingerprint, title, content, url, source_name, source_type,
                        published_at, language, author, raw_meta, collected_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item.fingerprint,
                        item.title,
                        item.content,
                        item.url,
                        item.source_name,
                        item.source_type,
                        item.published_at,
                        item.language,
                        item.author,
                        json.dumps(item.raw_meta, ensure_ascii=False),
                        item.collected_at,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1
                else:
                    skipped += 1
        return inserted, skipped

    def get_unanalyzed_statements(
        self,
        limit: int = 100,
        include_rule_for_llm_upgrade: bool = False,
        force_all: bool = False,
    ) -> list[Statement]:
        """按最新时间获取尚未分析（或强制重算 / 可升级为 LLM 分析）的言论。"""
        if force_all:
            sql = """
            SELECT s.* FROM statements s
            ORDER BY s.published_at DESC
            LIMIT ?
            """
        elif include_rule_for_llm_upgrade:
            sql = """
            SELECT s.* FROM statements s
            LEFT JOIN analyses a ON a.statement_id = s.id
            WHERE a.statement_id IS NULL OR a.engine = 'rule'
            ORDER BY s.published_at DESC
            LIMIT ?
            """
        else:
            sql = """
            SELECT s.* FROM statements s
            LEFT JOIN analyses a ON a.statement_id = s.id
            WHERE a.statement_id IS NULL
            ORDER BY s.published_at DESC
            LIMIT ?
            """
        with self._connect() as conn:
            rows = conn.execute(sql, (limit,)).fetchall()
        return [self._row_to_statement(r) for r in rows]

    def save_analysis(self, result: AnalysisResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO analyses (
                    statement_id, engine, sentiment_label, sentiment_score, speech_type,
                    assets, narratives, summary, market_hint, confidence, analyzed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(statement_id) DO UPDATE SET
                    engine=excluded.engine,
                    sentiment_label=excluded.sentiment_label,
                    sentiment_score=excluded.sentiment_score,
                    speech_type=excluded.speech_type,
                    assets=excluded.assets,
                    narratives=excluded.narratives,
                    summary=excluded.summary,
                    market_hint=excluded.market_hint,
                    confidence=excluded.confidence,
                    analyzed_at=excluded.analyzed_at
                """,
                (
                    result.statement_id,
                    result.engine,
                    result.sentiment_label,
                    int(result.sentiment_score),
                    result.speech_type,
                    json.dumps(result.assets, ensure_ascii=False),
                    json.dumps(result.narratives, ensure_ascii=False),
                    result.summary,
                    result.market_hint,
                    float(result.confidence),
                    result.analyzed_at,
                ),
            )

    def get_timeline(self, limit: int = 120, source_type: str | None = None) -> list[dict[str, Any]]:
        """按发布时间倒序获取言论 + 分析结果 + 历史回测涨跌幅的完整视图。"""
        params: list[Any] = []
        where = ""
        if source_type:
            where = "WHERE s.source_type = ?"
            params.append(source_type)
        params.append(limit)
        sql = f"""
        SELECT
            s.id, s.fingerprint, s.title, s.content, s.url, s.source_name,
            s.source_type, s.published_at, s.language, s.author, s.raw_meta, s.collected_at,
            a.engine, a.sentiment_label, a.sentiment_score, a.speech_type,
            a.assets, a.narratives, a.summary, a.market_hint, a.confidence, a.analyzed_at,
            b.btc_entry, b.btc_ret_24h, b.btc_ret_7d, b.trx_entry, b.trx_ret_24h, b.trx_ret_7d
        FROM statements s
        LEFT JOIN analyses a ON a.statement_id = s.id
        LEFT JOIN backtest_returns b ON b.statement_id = s.id
        {where}
        ORDER BY s.published_at DESC, s.id DESC
        LIMIT ?
        """
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()

        records: list[dict[str, Any]] = []
        for r in rows:
            records.append(
                {
                    "id": r["id"],
                    "fingerprint": r["fingerprint"],
                    "title": r["title"],
                    "content": r["content"],
                    "url": r["url"],
                    "source_name": r["source_name"],
                    "source_type": r["source_type"],
                    "published_at": r["published_at"],
                    "language": r["language"],
                    "author": r["author"],
                    "raw_meta": json.loads(r["raw_meta"] or "{}"),
                    "collected_at": r["collected_at"],
                    "analysis": {
                        "engine": r["engine"] or "pending",
                        "sentiment_label": r["sentiment_label"] or "neutral",
                        "sentiment_score": r["sentiment_score"] if r["sentiment_score"] is not None else 50,
                        "speech_type": r["speech_type"] or "市场动态",
                        "assets": json.loads(r["assets"] or "[]"),
                        "narratives": json.loads(r["narratives"] or "[]"),
                        "summary": r["summary"] or "",
                        "market_hint": r["market_hint"] or "",
                        "confidence": r["confidence"] if r["confidence"] is not None else 0.5,
                        "analyzed_at": r["analyzed_at"] or "",
                    },
                    "backtest": {
                        "btc_entry": r["btc_entry"],
                        "btc_ret_24h": r["btc_ret_24h"],
                        "btc_ret_7d": r["btc_ret_7d"],
                        "trx_entry": r["trx_entry"],
                        "trx_ret_24h": r["trx_ret_24h"],
                        "trx_ret_7d": r["trx_ret_7d"],
                    },
                }
            )
        return records

    def save_backtests(self, items: list[Any]) -> None:
        if not items:
            return
        with self._connect() as conn:
            for bt in items:
                conn.execute(
                    """
                    INSERT INTO backtest_returns (
                        statement_id, btc_entry, btc_ret_24h, btc_ret_7d,
                        trx_entry, trx_ret_24h, trx_ret_7d, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(statement_id) DO UPDATE SET
                        btc_entry=excluded.btc_entry,
                        btc_ret_24h=excluded.btc_ret_24h,
                        btc_ret_7d=excluded.btc_ret_7d,
                        trx_entry=excluded.trx_entry,
                        trx_ret_24h=excluded.trx_ret_24h,
                        trx_ret_7d=excluded.trx_ret_7d,
                        evaluated_at=excluded.evaluated_at
                    """,
                    (
                        bt.statement_id,
                        bt.btc_entry,
                        bt.btc_ret_24h,
                        bt.btc_ret_7d,
                        bt.trx_entry,
                        bt.trx_ret_24h,
                        bt.trx_ret_7d,
                        bt.evaluated_at,
                    ),
                )

    def save_market_quotes(self, quotes: list[MarketAssetQuote]) -> None:
        if not quotes:
            return
        with self._connect() as conn:
            for q in quotes:
                conn.execute(
                    """
                    INSERT INTO market_snapshots (symbol, price_usd, change_24h_pct, source, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        price_usd=excluded.price_usd,
                        change_24h_pct=excluded.change_24h_pct,
                        source=excluded.source,
                        updated_at=excluded.updated_at
                    """,
                    (q.symbol, q.price_usd, q.change_24h_pct, q.source, q.updated_at),
                )

    def get_market_quotes(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT symbol, price_usd, change_24h_pct, source, updated_at FROM market_snapshots ORDER BY symbol"
            ).fetchall()
        return [dict(r) for r in rows]

    def log_run(self, run_at: str, collector_summary: dict[str, Any], new_items: int, analyzed_items: int) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO run_logs (run_at, collector_summary, new_items, analyzed_items)
                VALUES (?, ?, ?, ?)
                """,
                (run_at, json.dumps(collector_summary, ensure_ascii=False), new_items, analyzed_items),
            )

    def get_stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM statements").fetchone()[0]
            analyzed = conn.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
            by_source = conn.execute(
                "SELECT source_type, COUNT(*) AS cnt FROM statements GROUP BY source_type"
            ).fetchall()
            latest = conn.execute(
                "SELECT MAX(published_at) FROM statements"
            ).fetchone()[0]
        return {
            "total_statements": total,
            "analyzed_statements": analyzed,
            "by_source_type": {r["source_type"]: r["cnt"] for r in by_source},
            "latest_published_at": latest or "",
        }

    @staticmethod
    def _row_to_statement(r: sqlite3.Row) -> Statement:
        return Statement(
            id=r["id"],
            fingerprint=r["fingerprint"],
            title=r["title"],
            content=r["content"],
            url=r["url"],
            source_name=r["source_name"],
            source_type=r["source_type"],
            published_at=r["published_at"],
            language=r["language"],
            author=r["author"],
            raw_meta=json.loads(r["raw_meta"] or "{}"),
            collected_at=r["collected_at"],
        )
