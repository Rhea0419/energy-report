from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional
import json

from analyzer import get_analyzer
from storage import REPORTS_DIR, list_articles, get_recent_months


def generate_and_save(month: str = "", theme: str = "综合") -> dict:
    """Generate a report and save to Obsidian vault."""
    if not month:
        month = datetime.now().strftime("%Y-%m")

    analyzer = get_analyzer()
    content = analyzer.generate_report(month, theme)

    report_dir = REPORTS_DIR / month
    report_dir.mkdir(parents=True, exist_ok=True)
    filename = f"月报-{theme}.md"
    filepath = report_dir / filename
    filepath.write_text(content, encoding="utf-8")

    return {
        "month": month,
        "theme": theme,
        "filepath": str(filepath),
        "content": content,
    }


def list_reports() -> list[dict]:
    reports = []
    for md in sorted(REPORTS_DIR.rglob("*.md"), reverse=True):
        month = md.parent.name
        theme = md.stem.replace("月报-", "")
        reports.append({
            "month": month,
            "theme": theme,
            "filepath": str(md),
        })
    return reports


def get_report(month: str, theme: str) -> dict | None:
    filepath = REPORTS_DIR / month / f"月报-{theme}.md"
    if not filepath.exists():
        return None
    return {
        "month": month,
        "theme": theme,
        "filepath": str(filepath),
        "content": filepath.read_text(encoding="utf-8"),
    }


def get_available_months() -> list[str]:
    return get_recent_months(12)


def generate_weekly(start: str = "", end: str = "", theme: str = "综合") -> dict:
    """Generate a weekly report matching the existing docx format."""
    if not start:
        start = (datetime.now().strftime("%Y-%m-%d"))
    
    # Get articles in date range
    articles = list_articles(analyzed_only=False)
    range_articles = []
    for a in articles:
        pt = a.post_time_str[:10] if a.post_time_str else ""
        if start <= pt <= (end or datetime.now().strftime("%Y-%m-%d")):
            range_articles.append(a)
    
    # Filter by theme
    if theme != "综合":
        range_articles = [a for a in range_articles if theme in a.category]
    
    if not range_articles:
        return {"error": f"{start} 至 {end} 期间暂无相关文章，请先采集文章。"}
    
    # Build text for AI
    articles_text = "\n\n---\n\n".join([
        f"### {a.title}\n来源: {a.source} | {a.post_time_str}\n"
        f"摘要: {a.ai_summary or '未分析'}\n"
        f"数据: {json.dumps(a.ai_key_data or [], ensure_ascii=False)}\n"
        for a in range_articles[:30]
    ])
    
    analyzer = get_analyzer()
    if not analyzer.api_key:
        return {"error": "未配置 AI API Key"}
    
    from analyzer import WEEKLY_PROMPT
    prompt = WEEKLY_PROMPT.format(
        start_date=start,
        end_date=end or datetime.now().strftime("%Y-%m-%d"),
        articles=articles_text,
    )
    
    content = analyzer._call_llm(prompt, max_tokens=2048)
    return {"content": content, "start": start, "end": end, "theme": theme, "article_count": len(range_articles)}
