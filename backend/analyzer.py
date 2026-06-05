import json
import requests
from pathlib import Path
from typing import Optional

from config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL, OPENROUTER_BASE, CATEGORIES
from models import Article
from storage import (
    list_articles, read_frontmatter, update_article_frontmatter,
    RAW_ARTICLE_DIR, save_knowledge_base,
)

ANALYSIS_PROMPT = """你是一位采购研究中心资深分析师。分析以下文章，提取关键信息，以JSON格式返回（只返回JSON，不要其他文字）。

文章标题：{title}
文章摘要：{digest}

请提取：
1. category: 从以下分类中选择1-3个最相关的：{categories}
2. tags: 3-5个关键词标签
3. summary: 一句话概括核心内容（50字以内）
4. key_data: 文章中提到的结构化数据，格式 [{{"指标":"名称","数值":"值","单位":"单位"}}]。如果文章没有具体数据则返回空数组
5. policy: 涉及的政策法规，格式 [{{"名称":"政策名","发布机构":"机构名","要点":"核心要点"}}]。没有则返回空数组
6. viewpoint: 文章核心观点或行业判断（100字以内）。纯新闻稿可留空字符串
7. importance: 重要程度1-5（1=一般资讯，3=行业重要动态，5=重大政策/行业转折点）

返回格式：
{{"category":[],"tags":[],"summary":"","key_data":[],"policy":[],"viewpoint":"","importance":1}}"""

REPORT_PROMPT = """你是一位采购研究中心资深分析师，为"供应链服务中心（采购研究中心）"撰写月度报告。

报告主题：{theme}
报告月份：{month}

【往期报告风格参考】
{style_reference}

【本月素材】
{articles_text}

请模仿往期报告的专业风格，按以下结构撰写月报。要求：数据准确、分析深入、语言精练，政策解读要参考往期报告的专业表述方式。

## 一、本月概览
200字左右的月度综述，概括最重要的趋势和变化。

## 二、关键数据
用Markdown表格列出本月关键数据：
| 指标 | 数值 | 环比变化 | 来源 |
|------|------|----------|------|

## 三、政策法规
按重要性排列本月重要政策，每条包括名称、发布机构、要点和影响分析。政策解读参考往期报告的深度和格式。

## 四、行业要闻
按时间线排列重要事件（5-10条），每条100字左右。

## 五、重点企业动态
主要企业的重要动向。

## 六、趋势研判
200字左右的行业趋势分析和展望。参考往期"综合分析"栏目的写法。

直接输出Markdown格式的月报内容。"""

WEEKLY_PROMPT = """你是一位采购研究中心资深分析师，为"供应链服务中心（采购研究中心）"撰写产业链价格指数周报。

报告时间：{start_date} 至 {end_date}

以下是本期相关文章：

{articles}

请按照以下格式生成周报（直接输出Markdown，不要额外说明）：

# 产业链价格指数周报

## 【光伏行业价格走势及分析】
### 一、产业链价格走势
总结本期光伏产业链（硅料、硅片、电池片、组件、光伏玻璃、EVA粒子等）各环节价格变化。

### 二、价格分析
分析价格变动原因，包括供需关系、成本变化、政策影响等。

### 三、供需及市场分析
光伏行业供需格局、产能变化、招投标动态、市场情绪等综合分析。

## 【风电行业价格走势及分析】
### 一、产业链价格走势
总结风电产业链（风机、塔筒、叶片、铸件、海缆等）各环节价格及招标价格变化。

### 二、价格分析
分析价格变动原因。

### 三、供需及市场分析
风电行业供需格局、项目进展、政策等综合分析。

## 【储能行业价格走势及分析】
### 一、产业链价格走势
总结储能产业链（电芯、系统集成、EPC等）各环节价格变化。

### 二、价格分析
分析价格变动原因。

### 三、供需及市场分析
储能行业供需格局、项目进展等综合分析。

## 总结
本期产业链价格总体趋势、关键数据回顾、下期展望。"""


class Analyzer:
    def __init__(self):
        self.api_key = ANTHROPIC_API_KEY
        self.model = ANTHROPIC_MODEL
        self.base_url = OPENROUTER_BASE

    def _call_llm(self, prompt: str, max_tokens: int = 1024) -> str:
        """Call OpenRouter API (OpenAI-compatible format)."""
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
        resp = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=payload,
            timeout=120,
            proxies={"http": None, "https": None},
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]

    def analyze_article(self, article: Article) -> Article:
        """Analyze a single article and enrich it with AI-extracted data."""
        if not self.api_key:
            return article

        prompt = ANALYSIS_PROMPT.format(
            title=article.title,
            digest=article.digest[:1000],
            categories="、".join(CATEGORIES),
        )

        try:
            text = self._call_llm(prompt, max_tokens=1024)
            if "```json" in text:
                text = text.split("```json")[1].split("```")[0]
            elif "```" in text:
                text = text.split("```")[1].split("```")[0]
            result = json.loads(text.strip())

            article.category = result.get("category", [])[:3]
            article.ai_tags = result.get("tags", [])[:5]
            article.ai_summary = result.get("summary", "")
            article.ai_key_data = result.get("key_data", [])
            article.ai_policy = result.get("policy", [])
            article.ai_viewpoint = result.get("viewpoint", "")
            article.importance = int(result.get("importance", 1))
            article.ai_analyzed = True
        except Exception as e:
            article.ai_summary = f"[分析失败: {e}]"
            article.ai_analyzed = False

        return article

    def analyze_unanalyzed(self, limit: int = 20) -> list[Article]:
        """Find and analyze articles that haven't been analyzed yet."""
        from storage import list_articles
        articles = list_articles(analyzed_only=False, limit=10000)
        # Filter to unanalyzed
        unanalyzed = [a for a in articles if not a.ai_summary]
        results = []
        count = 0
        for art in unanalyzed:
            if count >= limit:
                break
            art = self.analyze_article(art)
            if art.ai_analyzed:
                from storage import update_article_frontmatter
                update_article_frontmatter(None, art)
                results.append(art)
                count += 1
        return results

    def generate_report(self, month: str, theme: str = "综合") -> str:
        """Generate a monthly report for a given month and theme, referencing past reports."""
        if not self.api_key:
            return "# 错误: 未配置 AI API Key"

        articles = list_articles(month=month, analyzed_only=True)
        if not articles:
            # Fall back to all articles if none analyzed yet
            articles = list_articles(month=month, analyzed_only=False)
        if theme != "综合":
            articles = [a for a in articles if theme in a.category]

        if not articles:
            return f"# {theme}月报 — {month}\n\n本月暂无相关文章数据。\n\n> 提示：请先在「文章列表」点击「📥 采集新文章」获取最新数据。"

        articles_text = "\n\n---\n\n".join([
            f"### {a.title}\n来源: {a.source} | {a.post_time_str}\n摘要: {a.ai_summary}\n"
            f"数据: {json.dumps(a.ai_key_data, ensure_ascii=False)}\n"
            f"政策: {json.dumps(a.ai_policy, ensure_ascii=False)}\n"
            f"观点: {a.ai_viewpoint}"
            for a in articles[:50]
        ])

        # Build style reference from past reports
        style_ref = "暂无往期报告参考。"
        try:
            from pdf_extractor import build_report_context, search_past_reports
            style_ref = build_report_context(max_chars=3000)
            if not style_ref:
                style_ref = "暂无往期报告参考。"
        except Exception:
            pass

        prompt = REPORT_PROMPT.format(
            theme=theme, month=month,
            articles_text=articles_text,
            style_reference=style_ref,
        )

        try:
            return self._call_llm(prompt, max_tokens=4096)
        except Exception as e:
            return f"# 生成失败\n\n错误: {e}"


_analyzer_instance: Optional[Analyzer] = None


def get_analyzer() -> Analyzer:
    global _analyzer_instance
    if _analyzer_instance is None:
        _analyzer_instance = Analyzer()
    return _analyzer_instance
