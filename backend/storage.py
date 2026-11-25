"""Supabase storage layer - replaces file-based storage."""
import os
import json
from datetime import datetime
from typing import Optional
from pathlib import Path
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from dataclasses import asdict

from config import RAW_ARTICLE_DIR, REPORTS_DIR, SYSTEM_DIR

SUPABASE_URL = os.getenv("SUPABASE_URL", "https://cpgehvzvovmbdnjeuqid.supabase.co")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "sb_publishable_71VDWn2-ZkoYk8qi5wbFtQ_N95tLeC7")
SUPABASE_SECRET = os.getenv("SUPABASE_SECRET", "")  # For writes, set in HF env

READ_HEADERS = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=representation",
}


def _headers_for(method: str) -> dict:
    key = SUPABASE_SECRET if method.upper() in {"POST", "PATCH", "PUT", "DELETE"} and SUPABASE_SECRET else SUPABASE_KEY
    headers = READ_HEADERS.copy()
    headers["apikey"] = key
    headers["Authorization"] = f"Bearer {key}"
    return headers

_session = requests.Session()
_session.mount("https://", HTTPAdapter(max_retries=Retry(
    total=2,
    backoff_factor=0.3,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=("GET", "HEAD", "OPTIONS"),
)))

def _rpc(method, path, data=None, params=None):
    """Make a Supabase REST API call."""
    url = f"{SUPABASE_URL}/rest/v1{path}"
    kwargs = {"headers": _headers_for(method)}
    if params:
        kwargs["params"] = params
    if data is not None:
        kwargs["json"] = data
    resp = _session.request(method, url, timeout=(5, 20), **kwargs)
    resp.raise_for_status()
    return resp.json() if resp.text else []

def article_exists(appmsgid: int) -> bool:
    """Check if an article already exists by appmsgid."""
    result = _rpc("GET", "/articles", params={
        "select": "id",
        "appmsgid": f"eq.{appmsgid}",
        "limit": "1"
    })
    return len(result) > 0

def save_article(article):
    """Save an article to Supabase."""
    data = {
        "appmsgid": article.appmsgid,
        "title": article.title,
        "source": article.source,
        "url": article.url,
        "digest": getattr(article, "digest", ""),
        "cover_url": getattr(article, "cover_url", ""),
        "post_time": article.post_time_str,
        "category": json.dumps(getattr(article, "category", []), ensure_ascii=False),
        "tags": json.dumps(getattr(article, "ai_tags", []), ensure_ascii=False),
        "ai_summary": getattr(article, "ai_summary", ""),
        "ai_key_data": json.dumps(getattr(article, "ai_key_data", []), ensure_ascii=False),
        "ai_policy": json.dumps(getattr(article, "ai_policy", []), ensure_ascii=False),
        "ai_viewpoint": getattr(article, "ai_viewpoint", ""),
        "importance": getattr(article, "importance", 1),
        "ai_analyzed": getattr(article, "ai_analyzed", False),
    }
    _rpc("POST", "/articles", data=data, params={"on_conflict": "appmsgid"})

def update_article_frontmatter(md_path, article):
    """Update article analysis data in Supabase."""
    data = {
        "category": json.dumps(getattr(article, "category", []), ensure_ascii=False),
        "tags": json.dumps(getattr(article, "ai_tags", []), ensure_ascii=False),
        "ai_summary": getattr(article, "ai_summary", ""),
        "ai_key_data": json.dumps(getattr(article, "ai_key_data", []), ensure_ascii=False),
        "ai_policy": json.dumps(getattr(article, "ai_policy", []), ensure_ascii=False),
        "ai_viewpoint": getattr(article, "ai_viewpoint", ""),
        "importance": getattr(article, "importance", 1),
        "ai_analyzed": True,
    }
    _rpc("PATCH", "/articles", data=data, params={"appmsgid": f"eq.{article.appmsgid}"})

def list_articles(source="", month="", analyzed_only=False, limit=100, offset=0):
    """List articles with filters."""
    params = {
        "select": "*",
        "order": "post_time.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if source:
        params["source"] = f"eq.{source}"
    # Month filter: get all and filter in Python (Supabase TEXT LIKE unreliable)
    month_filter = month
    month_param = None
    if analyzed_only:
        params["ai_analyzed"] = "eq.true"
    
    rows = _rpc("GET", "/articles", params=params)
    
    # Python-level month filtering
    if month_filter:
        rows = [r for r in rows if str(r.get("post_time") or "").strip("'").startswith(month_filter)]
    
    # Convert rows to Article objects
    from models import Article
    articles = []
    for r in rows:
        # Clean up Supabase text storage quirks
        post_time = (r.get("post_time") or "").strip("'")
        cat_raw = r.get("category", "[]") or "[]"
        tags_raw = r.get("tags", "[]") or "[]"
        kd_raw = r.get("ai_key_data", "[]") or "[]"
        pol_raw = r.get("ai_policy", "[]") or "[]"
        summary = (r.get("ai_summary") or "").strip("'")
        viewpoint = (r.get("ai_viewpoint") or "").strip("'")
        
        # Parse JSON fields
        import json as _j
        try: category = _j.loads(cat_raw) if isinstance(cat_raw, str) else cat_raw
        except: category = []
        try: tags = _j.loads(tags_raw) if isinstance(tags_raw, str) else tags_raw
        except: tags = []
        try: key_data = _j.loads(kd_raw) if isinstance(kd_raw, str) else kd_raw
        except: key_data = []
        try: policy = _j.loads(pol_raw) if isinstance(pol_raw, str) else pol_raw
        except: policy = []
        
        a = Article(
            appmsgid=r["appmsgid"],
            title=r["title"],
            source=r["source"],
            url=r["url"],
            digest=r.get("digest", ""),
            cover_url=r.get("cover_url", ""),
            post_time=0,
            post_time_str=post_time,
            position=0, item_show_type=0,
            msg_status=0, msg_fail_reason="", is_deleted="0",
            original=0, types=0, pre_post_time=0, update_time=0,
            send_to_fans_num=-1, pic_cdn_url_16_9="",
            pic_cdn_url_1_1="", pic_cdn_url_235_1="",
        )
        a.category = category
        a.ai_tags = tags
        a.ai_summary = summary
        a.ai_key_data = key_data
        a.ai_policy = policy
        a.ai_viewpoint = viewpoint
        a.importance = r.get("importance", 1) or 1
        a.ai_analyzed = r.get("ai_analyzed", False)
        articles.append(a)
    
    return articles

def count_articles(source=""):
    """Count articles, optionally by source."""
    params = {"select": "appmsgid"}
    if source:
        params["source"] = f"eq.{source}"
    rows = _rpc("GET", "/articles", params=params)
    return len(rows)

def get_recent_months(n=12):
    """Get recent months with articles."""
    rows = _rpc("GET", "/articles", params={"select": "post_time", "order": "post_time.desc", "limit": "10000"})
    months = sorted(set(r["post_time"][:7] for r in rows if r.get("post_time")), reverse=True)
    return months[:n]

def read_frontmatter(md_path):
    """Compatibility shim - read from Supabase."""
    # This is called by analyzer with a file path; we need appmsgid
    # Not easily mappable; return empty for backward compat
    return {}

def save_knowledge_base(month):
    """Knowledge base is now live-queried."""
    pass

def ensure_dirs():
    """No-op for Supabase."""
    pass

# State persistence (kept as local file)
from models import CollectionStatus, SystemState

def load_state() -> SystemState:
    state_file = SYSTEM_DIR / "collection_state.json"
    if state_file.exists():
        try:
            raw = json.loads(state_file.read_text(encoding="utf-8"))
            raw["accounts"] = {
                name: value if isinstance(value, CollectionStatus) else CollectionStatus(**value)
                for name, value in raw.get("accounts", {}).items()
            }
            return SystemState(**raw)
        except Exception:
            pass
    return SystemState()

def save_state(state: SystemState):
    SYSTEM_DIR.mkdir(parents=True, exist_ok=True)
    state_file = SYSTEM_DIR / "collection_state.json"
    temp_file = state_file.with_suffix(".tmp")
    temp_file.write_text(json.dumps(asdict(state), ensure_ascii=False, indent=2), encoding="utf-8")
    temp_file.replace(state_file)
