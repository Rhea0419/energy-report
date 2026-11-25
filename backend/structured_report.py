"""Structured monthly report generator — extracts policies, themes, tech highlights."""
import json
import re
from datetime import datetime
from storage import list_articles
from analyzer import get_analyzer


def _build_report_from_data(tname: str, matched: list) -> str:
    """Build a structured theme report by aggregating existing AI analysis data."""
    top = matched[:30]  # Use top 30 articles (was 15)
    
    # Collect viewpoints for trends/outlook
    viewpoints = []
    for m in top:
        v = m["article"].ai_viewpoint
        if v and len(v) > 10:
            viewpoints.append(f"• {v}")
    
    # Collect summaries for market/events
    summaries = []
    for m in top:
        s = m["article"].ai_summary or m["article"].digest
        if s:
            url = m['article'].url or ''
            link = f' [🔗]({url})' if url else ''
            summaries.append(f"• 【{m['article'].title}】{s}{link}")
    
    # Collect key data
    data_points = []
    for m in top:
        kd = m["article"].ai_key_data or []
        for d in kd:
            if isinstance(d, dict):
                name = d.get("指标", d.get("name", ""))
                val = d.get("数值", d.get("value", ""))
                unit = d.get("单位", d.get("unit", ""))
                if name and val:
                    data_points.append(f"• {name}：{val}{unit}")
    
    # Article titles for events (show more)
    titles = [f"• [{m['article'].title}]({m['article'].url or ''})（{m['article'].source}）" for m in top[:15]]
    
    report = f"""## 一、市场动态

本月{tname}行业共监测到{len(matched)}篇相关动态，选取{len(top)}篇重点分析。

{chr(10).join(summaries[:8]) if summaries else "暂无详细摘要数据。"}

## 二、重点项目/事件

{chr(10).join(titles) if titles else "暂无相关项目/事件。"}

{chr(10).join(data_points[:8]) if data_points else ""}

## 三、技术进展

本月暂无相关信息（请对文章进行AI分析后获取技术进展提炼）。

## 四、政策影响

本月暂无相关信息（请对文章进行AI分析后获取政策影响分析）。

## 五、趋势展望

{chr(10).join(viewpoints[:8]) if viewpoints else "本月暂无相关信息。"}
"""
    return report


def generate_structured_report(month: str = "", theme: str = "综合"):
    """Generate a structured monthly report with 3 sections."""
    if not month:
        month = datetime.now().strftime("%Y-%m")
    
    articles = list_articles(month=month, analyzed_only=False, limit=9999)
    if not articles:
        return {"error": f"{month} 暂无文章数据"}
    
    # ── Section 1: Policy highlights ──
    policies = []
    policy_kw = ["政策", "法规", "标准", "通知", "意见", "办法", "方案", "规划", "指南", "公告", "发改委", "能源局", "工信部", "住建部", "生态", "碳中和", "碳达峰", "国标", "行业标准", "规范", "监管", "合规", "文件", "印发", "发布"]
    for a in articles:
        # First check AI-extracted policies
        policy_items = a.ai_policy or []
        for p in policy_items:
            if isinstance(p, dict):
                policies.append({
                    "title": p.get("名称", p.get("name", "")),
                    "source": p.get("发布机构", p.get("org", "")),
                    "points": p.get("要点", p.get("points", "")),
                    "from_article": a.title,
                    "from_source": a.source,
                    "from_url": a.url,
                })
        # Also search article title/summary for policy keywords
        text = (a.title + " " + (a.ai_summary or "") + " " + (a.digest or ""))
        matched_kw = [kw for kw in policy_kw if kw in text]
        if matched_kw and not policy_items:  # Only if not already captured by AI
            policies.append({
                "title": a.title,
                "source": a.source,
                "points": (a.ai_summary or a.digest or "")[:200],
                "from_article": a.title,
                "from_source": a.source,
                "from_url": a.url,
            })
    
    # ── Section 2: Theme analysis (风/光/储/氢/火电/招中标) ──
    themes_map = {
        "风电": ["风电", "风机", "风电场", "海上风电", "陆上风电", "漂浮式", "混塔", "塔筒", "叶片", "风电项目", "风资源"],
        "光伏": ["光伏", "太阳能", "硅料", "硅片", "电池片", "组件", "逆变器", "多晶硅", "EVA", "光伏玻璃", "分布式光伏", "集中式"],
        "储能": ["储能", "电芯", "锂电池", "充放电", "容量电价", "调频", "调峰", "储能电站", "储能系统", "储能项目"],
        "氢能": ["氢能", "氢", "电解槽", "制氢", "储氢", "燃料电池", "绿氢", "灰氢", "加氢站"],
        "火电": ["火电", "煤电", "煤电机组", "火电机组", "燃煤", "超超临界"],
        "招中标": ["招标", "中标", "开标", "框采", "EPC", "候选人", "公示"],
    }

    themes = {}
    for tname, keywords in themes_map.items():
        matched = []
        for a in articles:
            text = (a.title + " " + (a.ai_summary or "") + " " + (a.digest or "")).lower()
            score = sum(1 for kw in keywords if kw in text)
            if score > 0:
                matched.append({"article": a, "score": score})
        matched.sort(key=lambda x: x["score"], reverse=True)

        if matched:
            # Attempt AI-generated report first
            report = ""
            analyzer = get_analyzer()
            if analyzer.api_key:
                article_texts = []
                for m in matched[:20]:
                    art = m["article"]
                    parts = [f"【{art.title}】（来源：{art.source}）"]
                    if art.ai_summary:
                        parts.append(f"摘要：{art.ai_summary}")
                    if art.ai_viewpoint:
                        parts.append(f"观点：{art.ai_viewpoint}")
                    if art.ai_key_data and len(art.ai_key_data) > 0:
                        parts.append(f"关键数据：{json.dumps(art.ai_key_data, ensure_ascii=False)}")
                    article_texts.append("\n".join(parts))

                article_list = "\n".join(f"\n--- 第{i+1}篇 ---\n{t}" for i, t in enumerate(article_texts))
                prompt = f"""你是采购研究中心高级分析师。请根据以下{tname}行业本月相关文章，撰写一份结构化的{tname}行业月度分析报告。

报告要求：
1. 内容基于提供的文章事实，不要编造数据
2. 语言专业、客观、简洁，适合采购决策参考
3. 每部分3-5行，重点突出

报告结构：
## 一、市场动态
（价格走势、供需变化、产能情况、市场竞争格局）

## 二、重点项目/事件
（本月重大项目进展、企业重要动态、标志性事件）

## 三、技术进展
（技术突破、新产品发布、效率提升、创新应用）

## 四、政策影响
（相关政策对行业的影响分析、合规要求变化）

## 五、趋势展望
（下月预判、风险提示、采购建议）

以下为{tname}行业本月相关文章（共{len(matched)}篇，选取前{min(20, len(matched))}篇分析）：

{article_list}

请直接输出报告正文，使用上述结构。如某部分无相关信息，写"本月暂无相关信息"。"""

                try:
                    report = analyzer._call_llm(prompt, max_tokens=2048)
                except Exception:
                    report = ""

            # Fallback: aggregate from existing AI analysis data
            if not report:
                report = _build_report_from_data(tname, matched)

            themes[tname] = {
                "article_count": len(matched),
                "report": report or "",
                "key_articles": [
                    {"title": m["article"].title, "source": m["article"].source, "url": m["article"].url}
                    for m in matched[:5]
                ]
            }
    
    # ── Section 3: Technology highlights ──
    tech_keywords = ["最大", "最远", "最高", "首次", "突破", "成功", "创新", "纪录", "里程碑", "首批", "首个"]
    tech_highlights = []
    for a in articles:
        text = a.title + " " + (a.ai_summary or "")
        matched_kw = [kw for kw in tech_keywords if kw in text]
        if matched_kw:
            tech_highlights.append({
                "title": a.title,
                "source": a.source,
                "url": a.url,
                "keywords": matched_kw,
                "snippet": (a.ai_summary or a.digest or "")[:200]
            })
    
    return {
        "month": month,
        "article_count": len(articles),
        "policies": policies[:30],
        "themes": themes,
        "tech_highlights": tech_highlights[:20]
    }
