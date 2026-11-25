from fastapi import FastAPI, Query, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from pathlib import Path
import os
import secrets

from collector import get_collector
from analyzer import get_analyzer
from storage import list_articles, count_articles, get_recent_months, save_knowledge_base
from reporter import generate_and_save, list_reports, get_report, get_available_months
from scheduler import get_scheduler_status
from weekly import list_weekly_reports, extract_weekly_report
from prices import get_price_data, get_latest_prices


@asynccontextmanager
async def lifespan(app: FastAPI):
    from storage import ensure_dirs
    ensure_dirs()
    # Extract seed article data on first run / after rebuild
    try:
        import tarfile
        seed_tar = Path("../seed-data/articles-seed.tar.gz")
        raw_dir = Path("../data/raw-article")
        if seed_tar.exists() and (not raw_dir.exists() or len(list(raw_dir.rglob("*.md"))) < 10):
            raw_dir.mkdir(parents=True, exist_ok=True)
            with tarfile.open(seed_tar, "r:gz") as tar:
                tar.extractall(path=raw_dir.parent)
    except Exception as e:
        print(f"[lifespan] seed data extraction skipped: {e}")
    from scheduler import start_scheduler, stop_scheduler
    start_scheduler()
    yield
    stop_scheduler()


app = FastAPI(title="智擎商研", version="0.1.0", lifespan=lifespan)

_cors_origins = [origin.strip() for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin.strip()]
if not _cors_origins:
    _cors_origins = ["https://rhea0419-energy-report.hf.space"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Admin-Token"],
)


def require_admin(request: Request) -> None:
    """Protect mutating and cost-incurring endpoints with a shared admin token."""
    configured = os.getenv("ADMIN_TOKEN", "")
    supplied = request.headers.get("X-Admin-Token", "")
    auth = request.headers.get("Authorization", "")
    if not supplied and auth.lower().startswith("bearer "):
        supplied = auth[7:].strip()
    if not configured:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN is not configured")
    if not supplied or not secrets.compare_digest(supplied, configured):
        raise HTTPException(status_code=401, detail="Admin authentication required")


def safe_file(base: Path, filename: str, allowed_suffixes: set[str]) -> Path:
    """Resolve a user-selected file while preventing traversal outside base."""
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="Invalid filename")
    candidate = (base / filename).resolve()
    resolved_base = base.resolve()
    if candidate.parent != resolved_base or candidate.suffix.lower() not in allowed_suffixes:
        raise HTTPException(status_code=400, detail="Invalid filename")
    return candidate

# ── 采集 API ──────────────────────────────────────

@app.get("/api/status")
def get_status():
    return get_collector().get_status()


@app.get("/api/health/live")
def health_live():
    return {"status": "ok", "service": "zhiqing-energy-report"}


@app.get("/api/health/ready")
def health_ready():
    checks = {"frontend": FRONTEND_HTML.exists() if "FRONTEND_HTML" in globals() else True}
    try:
        list_articles(limit=1)
        checks["supabase"] = True
    except Exception:
        checks["supabase"] = False
    try:
        checks["prices"] = bool(get_latest_prices())
    except Exception:
        checks["prices"] = False
    if not all(checks.values()):
        raise HTTPException(status_code=503, detail={"status": "degraded", "checks": checks})
    return {"status": "ready", "checks": checks}


@app.get("/api/collect-all")
def collect_all_get(pages: int = Query(default=1, ge=1, le=15), force: bool = False, _: None = Depends(require_admin)):
    """GET-based collection for HF Spaces (bypasses POST timeout)"""
    collector = get_collector()
    results = collector.collect_all(pages_per_account=pages, force=force)
    total = sum(len(v) for v in results.values())
    return {"total_new": total, "accounts": {k: len(v) for k, v in results.items()}}

@app.post("/api/collect")
def trigger_collection(
    account: str = "",
    pages: int = Query(default=1, ge=1, le=15),
    force: bool = False,
    _: None = Depends(require_admin),
):
    collector = get_collector()
    if account:
        articles = collector.collect_account(account, pages=pages, force=force)
        return {"account": account, "new_articles": len(articles), "articles": [
            {"title": a.title, "url": a.url, "post_time": a.post_time_str} for a in articles
        ]}
    else:
        results = collector.collect_all(pages_per_account=pages, force=force)
        total = sum(len(v) for v in results.values())
        return {"total_new": total, "accounts": {
            k: len(v) for k, v in results.items()
        }}


# ── 文章 API ──────────────────────────────────────

@app.get("/api/articles")
def get_articles(
    source: str = "",
    month: str = "",
    category: str = "",
    keyword: str = "",
    tag: str = "",
    analyzed_only: bool = False,
    limit: int = Query(default=50, le=200),
    offset: int = 0,
):
    # Get total count first (without limit)
    all_articles = list_articles(source=source, month=month, analyzed_only=analyzed_only, limit=9999)
    # Post-filter
    if category:
        all_articles = [a for a in all_articles if category in a.category]
    if keyword:
        kw = keyword.lower()
        all_articles = [a for a in all_articles if kw in a.title.lower() or kw in a.ai_summary.lower()]
    if tag:
        all_articles = [a for a in all_articles if a.ai_tags and tag in a.ai_tags]
    
    total = len(all_articles)
    articles = all_articles[offset:offset + limit]

    return {
        "total": total,
        "articles": [
            {
                "appmsgid": a.appmsgid,
                "title": a.title,
                "source": a.source,
                "url": a.url,
                "post_time": a.post_time_str,
                "digest": a.digest,
                "cover_url": a.cover_url,
                "category": a.category,
                "ai_tags": a.ai_tags,
                "ai_summary": a.ai_summary,
                "ai_key_data": a.ai_key_data,
                "ai_policy": a.ai_policy,
                "ai_viewpoint": a.ai_viewpoint,
                "importance": a.importance,
                "ai_analyzed": a.ai_analyzed,
            }
            for a in articles
        ],
    }


@app.get("/api/articles/stats")
def get_article_stats():
    sources = {}
    total = 0
    tag_counts = {}
    for a in list_articles(limit=10000):
        total += 1
        sources[a.source] = sources.get(a.source, 0) + 1
        if a.ai_tags:
            for t in a.ai_tags:
                tag_counts[t] = tag_counts.get(t, 0) + 1

    return {
        "total": total,
        "by_source": sources,
        "by_category": {},
        "months": get_recent_months(12),
        "tags": {k: v for k, v in sorted(tag_counts.items(), key=lambda x: -x[1]) if v >= 2},
    }


# ── AI 分析 API ───────────────────────────────────

@app.post("/api/analyze")
def trigger_analysis(limit: int = Query(default=50, ge=1, le=200), _: None = Depends(require_admin)):
    analyzer = get_analyzer()
    results = analyzer.analyze_unanalyzed(limit=limit)
    return {
        "analyzed": len(results),
        "articles": [
            {"title": a.title, "source": a.source, "ai_summary": a.ai_summary,
             "importance": a.importance}
            for a in results
        ],
    }


@app.post("/api/analyze/{appmsgid}")
def analyze_single_article(appmsgid: int, _: None = Depends(require_admin)):
    """Analyze a single article by appmsgid."""
    from storage import list_articles, update_article_frontmatter
    articles = list_articles(analyzed_only=False, limit=10000)
    article = None
    for a in articles:
        if a.appmsgid == appmsgid:
            article = a
            break
    if not article:
        raise HTTPException(status_code=404, detail="Article not found")

    analyzer = get_analyzer()
    result = analyzer.analyze_article(article)
    if result:
        update_article_frontmatter("", result)
        return {
            "ok": True,
            "appmsgid": appmsgid,
            "ai_summary": result.ai_summary,
            "ai_tags": getattr(result, 'ai_tags', []),
            "ai_policy": getattr(result, 'ai_policy', None),
            "ai_viewpoint": getattr(result, 'ai_viewpoint', None),
            "ai_analyzed": result.ai_analyzed,
        }
    return {"ok": False, "appmsgid": appmsgid, "error": "Analysis returned no result"}


@app.post("/api/knowledge-base/update")
def update_knowledge_base(month: str = "", _: None = Depends(require_admin)):
    if not month:
        from datetime import datetime
        month = datetime.now().strftime("%Y-%m")
    save_knowledge_base(month)
    return {"status": "ok", "month": month}


# ── 月报 API ──────────────────────────────────────

@app.get("/api/reports")
def get_reports():
    return {"reports": list_reports(), "months": get_available_months()}


@app.post("/api/reports/generate")
def generate_report(month: str = "", theme: str = "综合", _: None = Depends(require_admin)):
    result = generate_and_save(month=month, theme=theme)
    return result

@app.get("/api/reports/structured")
def get_structured_report(month: str = ""):
    from structured_report import generate_structured_report
    return generate_structured_report(month=month)

@app.post("/api/reports/weekly")
def generate_weekly_report(start: str = "", end: str = "", theme: str = "综合", _: None = Depends(require_admin)):
    """Generate a weekly report in the same style as existing docx weekly reports."""
    from reporter import generate_weekly as gen_weekly
    result = gen_weekly(start=start, end=end, theme=theme)
    return result


@app.get("/api/reports/{month}/{theme}")
def read_report(month: str, theme: str):
    report = get_report(month, theme)
    if report is None:
        return {"error": "Report not found"}, 404
    return report


# ── 知识库 API ────────────────────────────────────

@app.get("/api/knowledge-base")
def get_knowledge_base(month: str = "", category: str = ""):
    articles = list_articles(month=month, analyzed_only=False, limit=9999)
    if category:
        articles = [a for a in articles if category in a.category]

    # Extract suppliers/companies from article titles
    import re
    suppliers = {}
    company_kw = ["集团", "公司", "科技", "能源", "电力", "电气", "新能", "材料", "股份", "有限", "风电", "光伏", "储能", "电池", "电缆", "线缆"]
    for a in articles:
        text = a.title + " " + (a.ai_summary or "")
        # Extract potential company names
        for kw in company_kw:
            # Find words containing the keyword
            for match in re.finditer(r'[\u4e00-\u9fa5A-Za-z]+' + kw + r'[\u4e00-\u9fa5]*', text):
                name = match.group()
                if len(name) >= 3:
                    if name not in suppliers:
                        suppliers[name] = {"name": name, "articles": [], "count": 0}
                    suppliers[name]["count"] += 1
                    if len(suppliers[name]["articles"]) < 5:
                        suppliers[name]["articles"].append({
                            "title": a.title, "source": a.source, "url": a.url
                        })

    data_points = []
    policies = []
    viewpoints = []
    analyzed_only = [a for a in articles if a.ai_summary]
    
    for a in analyzed_only:
        if a.ai_key_data:
            data_points.extend(a.ai_key_data)
        if a.ai_policy:
            policies.extend(a.ai_policy)
        if a.ai_viewpoint:
            viewpoints.append({
                "title": a.title, "source": a.source,
                "viewpoint": a.ai_viewpoint, "date": a.post_time_str,
            })

    return {
        "month": month,
        "article_count": len(articles),
        "analyzed_count": len(analyzed_only),
        "suppliers": sorted(suppliers.values(), key=lambda x: x["count"], reverse=True)[:50],
        "data_points": data_points,
        "policies": policies,
        "viewpoints": viewpoints,
        "categories": list(set(
            cat for a in articles for cat in a.category
        )),
    }


# ── 往期报告 API ────────────────────────────────

@app.get("/api/past-reports")
def get_past_reports():
    from pdf_extractor import get_report_list
    return {"reports": get_report_list()}


@app.get("/api/past-reports/{filename}")
def get_past_report(filename: str):
    from pdf_extractor import get_report_content
    report = get_report_content(filename)
    if report is None:
        return {"error": "Report not found"}, 404
    return report

@app.get("/api/past-reports/pdf/{pdfname}")
def serve_past_report_pdf(pdfname: str):
    from urllib.parse import unquote
    from pdf_extractor import PDF_DIR
    pdfname = unquote(pdfname)
    pdf_path = safe_file(PDF_DIR, pdfname, {".pdf"})
    if not pdf_path.exists():
        return {"error": "PDF not found"}, 404
    return FileResponse(str(pdf_path), media_type="application/pdf")


# ── 往期专题报告 API ──────────────────────────

SPECIAL_DIR = Path(__file__).parent.parent / "seed-data" / "special-reports"

@app.get("/api/special-reports")
def list_special_reports():
    if not SPECIAL_DIR.exists():
        return {"reports": []}
    files = []
    for f in sorted(SPECIAL_DIR.iterdir(), key=lambda x: x.name):
        if f.suffix.lower() in ('.pdf', '.docx', '.doc'):
            files.append({
                "filename": f.name,
                "size": f.stat().st_size,
                "type": f.suffix.lower()
            })
    return {"reports": files}

@app.get("/api/special-reports/download/{filename}")
def download_special_report(filename: str):
    from urllib.parse import unquote
    filename = unquote(filename)
    file_path = safe_file(SPECIAL_DIR, filename, {".pdf", ".docx", ".doc"})
    if not file_path.exists():
        return {"error": "File not found"}, 404
    ext = file_path.suffix.lower()
    media_map = {
        '.pdf': 'application/pdf',
        '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        '.doc': 'application/msword'
    }
    return FileResponse(str(file_path), media_type=media_map.get(ext, 'application/octet-stream'), filename=filename)


# ── AI热点解读 API ──────────────────────────

AI_REPORTS_DIR = Path(__file__).parent.parent / "seed-data" / "ai-reports"

@app.get("/api/ai-reports")
def list_ai_reports():
    if not AI_REPORTS_DIR.exists():
        return {"reports": []}
    files = []
    for f in sorted(AI_REPORTS_DIR.iterdir(), key=lambda x: x.name):
        if f.suffix.lower() == '.md':
            # Extract title from first heading
            title = f.stem
            try:
                with open(f, 'r', encoding='utf-8') as fp:
                    first = fp.readline()
                    if first.startswith('# '):
                        title = first[2:].strip()
            except:
                pass
            files.append({
                "filename": f.name,
                "title": title,
                "size": f.stat().st_size
            })
    return {"reports": files}

@app.get("/api/ai-reports/{filename}")
def get_ai_report(filename: str):
    from urllib.parse import unquote
    filename = unquote(filename)
    file_path = safe_file(AI_REPORTS_DIR, filename, {".md"})
    if not file_path.exists():
        return {"error": "File not found"}, 404
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    # Extract title
    title = filename.replace('.md', '')
    first_line = content.split('\n')[0]
    if first_line.startswith('# '):
        title = first_line[2:].strip()
    return {"filename": filename, "title": title, "content": content}


@app.post("/api/ai-reports/{filename}/save")
async def save_ai_report(filename: str, request: Request, _: None = Depends(require_admin)):
    """Save edited report as a new version."""
    from urllib.parse import unquote
    import json as _json
    filename = unquote(filename)
    body = await request.json()
    html_content = body.get("html", "")
    
    # Save versioned backup
    from datetime import datetime
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    orig_path = safe_file(AI_REPORTS_DIR, filename, {".md"})
    if orig_path.exists():
        backup_name = filename.replace('.md', f'_v{ts}.md')
        import shutil
        shutil.copy2(orig_path, AI_REPORTS_DIR / backup_name)
    
    # Save current version
    with open(orig_path, 'w', encoding='utf-8') as f:
        f.write(html_content)
    
    return {"ok": True, "backup": f"已保存，原版本备份为 {ts}"}


@app.get("/api/ai-reports/{filename}/export")
def export_ai_report(filename: str, format: str = "docx"):
    """Export report as docx or pdf."""
    from urllib.parse import unquote
    filename = unquote(filename)
    file_path = safe_file(AI_REPORTS_DIR, filename, {".md"})
    if not file_path.exists():
        return {"error": "File not found"}, 404
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    if format == "docx":
        try:
            from docx import Document
            from docx.shared import Pt, Inches, Cm
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            import re
            
            doc = Document()
            # Set default font
            style = doc.styles['Normal']
            font = style.font
            font.name = '宋体'
            font.size = Pt(12)
            
            # Parse markdown to docx
            lines = content.split('\n')
            for line in lines:
                line = line.strip()
                if not line:
                    continue
                
                # Remove chart placeholders
                if line.startswith('图表：'):
                    continue
                
                # Title
                if line.startswith('# ') and lines.index(line) == 0:
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    run = p.add_run(line[2:])
                    run.font.name = '黑体'
                    run.font.size = Pt(22)
                    run.bold = True
                elif line.startswith('## '):
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    run = p.add_run(line[3:])
                    run.font.name = '黑体'
                    run.font.size = Pt(16)
                    run.bold = True
                elif line in ('内部资料', '注意保存'):
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    run = p.add_run(line)
                    run.font.size = Pt(12)
                elif line in ('采购研究中心',) or re.match(r'^\d{4}年\d{1,2}月$', line):
                    p = doc.add_paragraph()
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    run = p.add_run(line)
                    run.font.size = Pt(14)
                elif re.match(r'^[一二三四五六七八九十]、', line):
                    p = doc.add_paragraph()
                    pf = p.paragraph_format
                    pf.space_before = Pt(12)
                    run = p.add_run(line)
                    run.font.name = '黑体'
                    run.font.size = Pt(15)
                    run.bold = True
                elif re.match(r'^（[一二三四五六七八九十]）', line):
                    p = doc.add_paragraph()
                    pf = p.paragraph_format
                    pf.space_before = Pt(6)
                    run = p.add_run(line)
                    run.font.name = '黑体'
                    run.font.size = Pt(13)
                    run.bold = True
                else:
                    p = doc.add_paragraph()
                    pf = p.paragraph_format
                    pf.first_line_indent = Cm(0.74)  # 2 chars
                    line = re.sub(r'\*\*(.+?)\*\*', r'\1', line)
                    run = p.add_run(line)
                    run.font.name = '宋体'
                    run.font.size = Pt(12)
            
            import io
            buf = io.BytesIO()
            doc.save(buf)
            buf.seek(0)
            return StreamingResponse(buf, 
                media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                headers={'Content-Disposition': f'attachment; filename="{filename.replace(".md", ".docx")}"'})
        except ImportError:
            return {"error": "python-docx not installed"}, 500
    
    elif format == "pdf":
        # Simple HTML export as PDF alternative (browser print)
        title = filename.replace('.md', '')
        first_line = content.split('\n')[0]
        if first_line.startswith('# '):
            title = first_line[2:].strip()
        
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title>
        <style>
        body{{font-family:'SimSun',serif;font-size:14px;line-height:2;max-width:210mm;margin:0 auto;padding:20mm}}
        h1{{font-family:'SimHei',sans-serif;text-align:center;font-size:22px}}
        p{{text-indent:2em;margin:0}}
        table{{border-collapse:collapse;width:100%;margin:12px 0}}
        td{{border:1px solid #000;padding:4px 8px}}
        @media print{{body{{padding:15mm}}}}
        </style></head><body>
        <h1>{title}</h1>
        """
        for line in content.split('\n'):
            line = line.strip()
            if line.startswith('图表：'): continue
            if line.startswith('# '): continue
            if line.startswith('---'): continue
            if line and not line.startswith('|'):
                html += f'<p>{line}</p>'
        html += '</body></html>'
        
        return HTMLResponse(html)
    
    return {"error": "Invalid format"}, 400


# ── 调度器 API ───────────────────────────────────

@app.get("/api/scheduler")
def scheduler_status():
    return get_scheduler_status()

# ── 周报 API ──────────────────────────────────────

@app.get("/api/weekly-reports")
def get_weekly_reports():
    return {"reports": list_weekly_reports()}

@app.get("/api/weekly-reports/{period}")
def read_weekly_report(period: str, filename: str = ""):
    from urllib.parse import unquote
    filename = unquote(filename)
    reports = list_weekly_reports()
    target = None
    for r in reports:
        if r["period"] == period:
            if filename and r["filename"] != filename:
                continue
            target = r
            break
    if not target:
        return {"error": "Report not found"}, 404
    
    content = extract_weekly_report(target["path"])
    return {"period": period, "filename": target["filename"], "content": content}

@app.get("/api/weekly-reports/download/{period}")
def download_weekly_report(period: str, filename: str = ""):
    from urllib.parse import unquote
    from weekly import WEEKLY_DIR
    period = unquote(period)
    filename = unquote(filename) if filename else ""
    import os
    if not period or Path(period).name != period:
        raise HTTPException(status_code=400, detail="Invalid period")
    period_dir = (WEEKLY_DIR / period).resolve()
    if period_dir.parent != WEEKLY_DIR.resolve():
        raise HTTPException(status_code=400, detail="Invalid period")
    if filename:
        docx_path = safe_file(period_dir, filename, {".docx"})
    else:
        docs = list(period_dir.glob("*.docx"))
        docx_path = docs[0] if docs else None
    if not docx_path or not docx_path.exists():
        return {"error": "File not found"}, 404
    return FileResponse(str(docx_path), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                       filename=docx_path.name)

# ── 价格 API ──────────────────────────────────────

@app.get("/api/prices")
def get_prices(product: str = "", days: int = 180, date_from: str = "", date_to: str = ""):
    return get_price_data(product=product, days=days, date_from=date_from, date_to=date_to)

@app.get("/api/prices/latest")
def get_latest():
    return {"prices": get_latest_prices()}


# ── 前端页面 ──────────────────────────────────────

FRONTEND_HTML = Path(__file__).parent.parent / "frontend" / "index.html"


@app.get("/")
def serve_frontend():
    if FRONTEND_HTML.exists():
        return FileResponse(str(FRONTEND_HTML), media_type="text/html")
    return {"message": "智擎商研 API", "docs": "/docs"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
