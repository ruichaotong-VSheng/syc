# 贡献指南 (Contributing to SunPulse)

欢迎为 **SunPulse** 提交新数据源、分析规则优化、前端看板交互改进或 Bug 修复！

## 如何新增一个数据源采集器

1. 在 `sunpulse/collectors/` 下新建模块，继承 `BaseCollector`。
2. 实现 `collect(self) -> CollectReport`，将抓取结果封装为标准 `Statement` 对象（务必将 `published_at` 通过 `parse_datetime_to_utc_iso` 标准化为 UTC ISO-8601）。
3. 在 `sunpulse/collectors/__init__.py` 与 `sunpulse/cli.py` 中注册新采集器。
4. 在 `tests/test_sunpulse.py` 中补充对应解析与过滤的单元测试。

## 本地运行测试

```bash
python3 -m unittest discover -s tests -v
```

## 注意事项

- 请仅采集公开可访问的信息源，遵守目标站点服务条款，不要在仓库中提交任何 API Key、Cookie 或 `.env` 文件。
- 所有市场提示逻辑均需保持中立与客观，并保留免责声明。
