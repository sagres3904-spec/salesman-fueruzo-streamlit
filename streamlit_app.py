from __future__ import annotations

import io
import json
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup
from pypdf import PdfReader

JST = ZoneInfo("Asia/Tokyo")
APP_TITLE = "セールスマンふえるぞう"
USER_AGENT = "SalesmanFueruzoStreamlit/0.1 contact:replace-with-your-email"

SALES_ROLE_TERMS = [
    "営業人員",
    "営業担当",
    "営業職",
    "営業組織",
    "営業体制",
    "営業部隊",
    "販売体制",
    "販売網",
    "直販",
    "法人営業",
    "代理店営業",
    "パートナーセールス",
    "インサイドセールス",
    "フィールドセールス",
    "カスタマーサクセス",
    "プリセールス",
    "アカウントエグゼクティブ",
    "エンタープライズ営業",
    "BDR",
    "SDR",
    "AE",
    "MR",
    "MSL",
    "RA",
    "CA",
    "go-to-market",
    "GTM",
    "sales force",
    "sales team",
    "account executive",
    "field sales",
    "inside sales",
    "販売パートナー",
    "販売代理店",
    "代理店網",
    "パートナー網",
    "リード獲得",
    "商談",
]

EXPANSION_TERMS = [
    "増員",
    "採用強化",
    "採用を強化",
    "人員増",
    "拡大",
    "拡充",
    "強化",
    "新設",
    "立ち上げ",
    "増強",
    "加速",
    "体制構築",
    "支店開設",
    "営業所開設",
    "拠点開設",
    "全国展開",
    "営業力強化",
    "販売力強化",
    "顧客基盤拡大",
    "顧客獲得",
    "新規顧客",
    "販路拡大",
    "チャネル拡大",
]

ORG_TERMS = [
    "営業所",
    "支店",
    "拠点",
    "エリアマネージャー",
    "営業責任者",
    "営業本部",
    "販売本部",
    "事業開発",
    "ビジネスデベロップメント",
    "BizDev",
    "代理店",
    "パートナー",
    "チャネル",
]

NEGATIVE_TERMS = [
    "営業利益",
    "営業外",
    "営業収益",
    "営業日",
    "営業時間",
    "通常営業",
    "店舗営業",
    "営業停止",
]

JOB_TITLE_TERMS = [
    "営業",
    "セールス",
    "sales",
    "Sales",
    "法人営業",
    "インサイドセールス",
    "フィールドセールス",
    "カスタマーサクセス",
    "プリセールス",
    "事業開発",
    "アカウントエグゼクティブ",
    "BDR",
    "SDR",
    "AE",
    "MR",
    "RA",
    "CA",
]

DIRECT_PATTERNS = [
    re.compile(
        r"(営業|セールス|Sales|sales|MR|AE|SDR|BDR|インサイドセールス|フィールドセールス)"
        r"[^。\n]{0,40}(人員|人数|人材|体制|組織|部隊|担当)"
        r"[^。\n]{0,60}(増員|拡大|拡充|強化|採用|新設|増強)",
        re.I,
    ),
    re.compile(
        r"(増員|拡大|拡充|強化|採用|新設|増強)[^。\n]{0,60}"
        r"(営業|セールス|Sales|sales|MR|AE|SDR|BDR)",
        re.I,
    ),
    re.compile(
        r"(営業|セールス|MR)[^。\n]{0,25}(\d+[,\.\d]*\s*(?:名|人)|前年比\s*[+＋]?\s*\d+%|前期比\s*[+＋]?\s*\d+%)",
        re.I,
    ),
]

BROAD_DISCLOSURE_HINTS = [
    "決算説明",
    "説明資料",
    "補足資料",
    "中期経営",
    "成長可能性",
    "事業計画",
    "月次",
    "新規事業",
    "資金調達",
    "業績予想",
    "事業説明",
    "投資家向け",
    "IR資料",
    "決算補足",
]


def now_jst() -> datetime:
    return datetime.now(JST)


def get_secret(name: str, default: str = "") -> str:
    try:
        value = st.secrets.get(name, default)
        return str(value) if value is not None else default
    except Exception:
        return default


def normalize_code(code: Any) -> str:
    if code is None:
        return ""
    code_str = str(code).strip()
    if code_str.endswith(".0"):
        code_str = code_str[:-2]
    return code_str[:4] if len(code_str) >= 4 else code_str


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    text = str(text).replace("\u3000", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def contains_negative_only(text: str) -> bool:
    if any(term.lower() in text.lower() for term in SALES_ROLE_TERMS):
        return False
    return any(neg in text for neg in NEGATIVE_TERMS)


def snippet(text: str, start: int, end: int, width: int = 90) -> str:
    lo = max(0, start - width)
    hi = min(len(text), end + width)
    return text[lo:hi].strip().replace("\n", " ")


@dataclass
class TextSignal:
    direct_hits: list[str]
    role_hits: list[str]
    expansion_hits: list[str]
    org_hits: list[str]
    snippets: list[str]

    @property
    def has_signal(self) -> bool:
        return bool(self.direct_hits or (self.role_hits and self.expansion_hits) or self.org_hits)


def analyze_text(text: str) -> TextSignal:
    text = normalize_text(text)
    if not text or contains_negative_only(text):
        return TextSignal([], [], [], [], [])

    direct_hits: list[str] = []
    snippets: list[str] = []
    for pattern in DIRECT_PATTERNS:
        for match in pattern.finditer(text):
            hit = match.group(0).strip()
            if any(neg in hit for neg in NEGATIVE_TERMS):
                continue
            direct_hits.append(hit)
            snippets.append(snippet(text, match.start(), match.end()))

    lower = text.lower()
    role_hits = sorted({term for term in SALES_ROLE_TERMS if term.lower() in lower})
    expansion_hits = sorted({term for term in EXPANSION_TERMS if term.lower() in lower})
    org_hits = sorted({term for term in ORG_TERMS if term.lower() in lower})

    if not snippets and role_hits and expansion_hits:
        idx_candidates = [lower.find(term.lower()) for term in role_hits + expansion_hits]
        idx_candidates = [i for i in idx_candidates if i >= 0]
        if idx_candidates:
            i = min(idx_candidates)
            snippets.append(snippet(text, i, min(len(text), i + 50)))

    return TextSignal(direct_hits[:8], role_hits[:12], expansion_hits[:12], org_hits[:12], snippets[:5])


def score_text_signal(signal: TextSignal) -> tuple[float, float, float]:
    direct = 0.0
    if signal.direct_hits:
        direct = min(40.0, 25.0 + 5.0 * len(signal.direct_hits))

    nlp = 0.0
    if signal.role_hits and signal.expansion_hits:
        nlp = min(15.0, 5.0 + 2.0 * len(signal.role_hits) + 1.5 * len(signal.expansion_hits))
    elif signal.role_hits:
        nlp = min(8.0, 2.0 * len(signal.role_hits))

    org = min(10.0, 3.0 * len(signal.org_hits))
    return direct, nlp, org


def rank_from_score(score: float) -> str:
    if score >= 80:
        return "A"
    if score >= 60:
        return "B"
    if score >= 40:
        return "C"
    return "D"


def request_json(url: str, params: dict[str, Any] | None = None, timeout: int = 30) -> dict[str, Any]:
    headers = {"User-Agent": get_secret("CRAWL_USER_AGENT", USER_AGENT)}
    response = requests.get(url, params=params, timeout=timeout, headers=headers)
    response.raise_for_status()
    return response.json()


@st.cache_data(ttl=600, show_spinner=False)
def fetch_yanoshin(key: str, limit: int = 300, keyword: str = "") -> list[dict[str, Any]]:
    url = f"https://webapi.yanoshin.jp/webapi/tdnet/list/{key}.json2"
    params: dict[str, Any] = {"limit": int(limit)}
    if keyword:
        params["keyword"] = keyword
    payload = request_json(url, params=params, timeout=45)
    raw_items = payload.get("items", payload if isinstance(payload, list) else [])
    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        d = item.get("TDnet") if isinstance(item, dict) and "TDnet" in item else item
        if not isinstance(d, dict):
            continue
        normalized.append(
            {
                "source": "yanoshin_tdnet",
                "source_id": str(d.get("id") or d.get("source_id") or ""),
                "pubdate": d.get("pubdate") or d.get("published_at"),
                "company_code": normalize_code(d.get("company_code")),
                "company_name": d.get("company_name") or d.get("company"),
                "title": d.get("title") or "",
                "document_url": d.get("document_url") or d.get("url") or d.get("pdf_url"),
                "xbrl_url": d.get("url_xbrl") or d.get("xbrl_url"),
                "markets_string": d.get("markets_string"),
                "raw": d,
            }
        )
    return normalized


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_edinet_documents(target_date: date, api_key: str) -> list[dict[str, Any]]:
    if not api_key:
        return []
    url = "https://api.edinet-fsa.go.jp/api/v2/documents.json"
    params = {"date": target_date.isoformat(), "type": 2, "Subscription-Key": api_key}
    payload = request_json(url, params=params, timeout=45)
    rows = []
    for d in payload.get("results", []):
        rows.append(
            {
                "source": "edinet",
                "source_id": str(d.get("docID") or d.get("docId") or ""),
                "pubdate": d.get("submitDateTime"),
                "company_code": normalize_code(d.get("secCode")),
                "company_name": d.get("filerName"),
                "title": d.get("docDescription") or "",
                "document_url": "",
                "xbrl_url": "",
                "markets_string": "",
                "raw": d,
            }
        )
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_jquants_master(api_key: str, date_str: str = "") -> pd.DataFrame:
    if not api_key:
        return pd.DataFrame()
    headers = {"x-api-key": api_key}
    params: dict[str, Any] = {}
    if date_str:
        params["date"] = date_str
    url = "https://api.jquants.com/v2/equities/master"
    rows: list[dict[str, Any]] = []
    pagination_key = None
    for _ in range(20):
        if pagination_key:
            params["pagination_key"] = pagination_key
        response = requests.get(url, params=params, headers=headers, timeout=60)
        response.raise_for_status()
        payload = response.json()
        rows.extend(payload.get("data", []))
        pagination_key = payload.get("pagination_key")
        if not pagination_key:
            break
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    for col in ["Code", "code", "LocalCode"]:
        if col in df.columns:
            df["company_code"] = df[col].map(normalize_code)
            break
    name_col = next((c for c in ["CompanyName", "company_name", "CompanyNameEnglish", "Name"] if c in df.columns), None)
    if name_col:
        df["jquants_company_name"] = df[name_col]
    return df


def pdf_text_from_url(url: str, max_pages: int = 8, max_bytes: int = 8_000_000) -> str:
    if not url or ".pdf" not in url.lower():
        return ""
    headers = {"User-Agent": get_secret("CRAWL_USER_AGENT", USER_AGENT)}
    response = requests.get(url, timeout=45, headers=headers)
    response.raise_for_status()
    content = response.content
    if len(content) > max_bytes:
        return ""
    reader = PdfReader(io.BytesIO(content))
    pages = []
    for page in reader.pages[:max_pages]:
        try:
            pages.append(page.extract_text() or "")
        except Exception:
            continue
    return "\n".join(pages)


def should_read_pdf(title: str) -> bool:
    if any(hint in title for hint in BROAD_DISCLOSURE_HINTS):
        return True
    text_signal = analyze_text(title)
    return text_signal.has_signal


def broad_watch_score(title: str) -> tuple[float, str]:
    """
    タイトルだけでは営業増員を断定できないが、本文確認対象として気になる資料に
    ごく小さいスコアを付ける。ユーザーが「何も出ない」と感じないように、
    取得・判定の入口を可視化するためのDランク候補。
    """
    hits = [hint for hint in BROAD_DISCLOSURE_HINTS if hint in title]
    if not hits:
        return 0.0, ""
    return min(12.0, 4.0 + 2.0 * len(hits)), "確認候補: " + ", ".join(hits[:5])


def score_disclosures(
    disclosures: list[dict[str, Any]],
    *,
    read_pdf: bool = False,
    max_pdf_reads: int = 15,
    pdf_pages: int = 8,
    include_broad_candidates: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    grouped: dict[str, dict[str, Any]] = {}
    evidence_rows: list[dict[str, Any]] = []
    pdf_reads = 0
    progress = st.progress(0, text="適時開示を判定しています...") if disclosures else None

    for idx, d in enumerate(disclosures):
        title = str(d.get("title") or "")
        doc_url = str(d.get("document_url") or "")
        full_text = title
        pdf_status = "未取得"
        if read_pdf and doc_url and pdf_reads < max_pdf_reads and should_read_pdf(title):
            try:
                pdf_text = pdf_text_from_url(doc_url, max_pages=pdf_pages)
                if pdf_text:
                    full_text = title + "\n" + pdf_text
                    pdf_status = "取得"
                else:
                    pdf_status = "空/大容量"
            except Exception as e:
                pdf_status = f"失敗: {str(e)[:60]}"
            finally:
                pdf_reads += 1
                time.sleep(0.2)

        signal = analyze_text(full_text)
        direct, nlp, org = score_text_signal(signal)
        broad_score, broad_reason = broad_watch_score(title) if include_broad_candidates else (0.0, "")
        if direct + nlp + org + broad_score <= 0:
            if progress:
                progress.progress(min(1.0, (idx + 1) / max(1, len(disclosures))), text="適時開示を判定しています...")
            continue

        code = normalize_code(d.get("company_code")) or f"NO_CODE_{d.get('source_id', idx)}"
        company_name = d.get("company_name") or ""
        current = grouped.setdefault(
            code,
            {
                "code": code.replace("NO_CODE_", ""),
                "company_name": company_name,
                "score": 0.0,
                "rank": "D",
                "direct_score": 0.0,
                "nlp_score": 0.0,
                "org_score": 0.0,
                "watch_score": 0.0,
                "career_score": 0.0,
                "hit_count": 0,
                "latest_pubdate": "",
                "main_evidence": "",
                "main_title": "",
                "main_url": "",
                "sources": "",
            },
        )
        current["company_name"] = current["company_name"] or company_name
        current["direct_score"] = max(float(current["direct_score"]), direct)
        current["nlp_score"] = max(float(current["nlp_score"]), nlp)
        current["org_score"] = max(float(current["org_score"]), org)
        current["watch_score"] = max(float(current.get("watch_score", 0.0)), broad_score)
        current["hit_count"] = int(current["hit_count"]) + 1
        current["latest_pubdate"] = str(d.get("pubdate") or current["latest_pubdate"])
        current["sources"] = ",".join(sorted(set((current.get("sources") or "").split(",") + [d.get("source", "")]) - {""}))

        evidence_text = signal.snippets[0] if signal.snippets else (broad_reason or title)
        evidence_rows.append(
            {
                "code": code.replace("NO_CODE_", ""),
                "company_name": company_name,
                "pubdate": d.get("pubdate"),
                "title": title,
                "evidence": evidence_text,
                "url": doc_url,
                "direct_score": direct,
                "nlp_score": nlp,
                "org_score": org,
                "watch_score": broad_score,
                "role_hits": ", ".join(signal.role_hits),
                "expansion_hits": ", ".join(signal.expansion_hits),
                "org_hits": ", ".join(signal.org_hits),
                "pdf_status": pdf_status,
                "source": d.get("source"),
            }
        )
        if not current["main_evidence"] or direct + nlp + org + broad_score >= float(current["direct_score"]) + float(current["nlp_score"]) + float(current["org_score"]) + float(current.get("watch_score", 0.0)):
            current["main_evidence"] = evidence_text
            current["main_title"] = title
            current["main_url"] = doc_url

        if progress:
            progress.progress(min(1.0, (idx + 1) / max(1, len(disclosures))), text="適時開示を判定しています...")

    if progress:
        progress.empty()

    rows = []
    for row in grouped.values():
        row["score"] = float(row["direct_score"]) + float(row["nlp_score"]) + float(row["org_score"]) + float(row.get("watch_score", 0.0)) + float(row["career_score"])
        row["rank"] = rank_from_score(float(row["score"]))
        rows.append(row)
    scores = pd.DataFrame(rows)
    if not scores.empty:
        scores = scores.sort_values(["score", "hit_count"], ascending=[False, False]).reset_index(drop=True)
    evidences = pd.DataFrame(evidence_rows)
    return scores, evidences


def parse_career_urls(text: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "," in line:
            code, url = [part.strip() for part in line.split(",", 1)]
        elif "\t" in line:
            code, url = [part.strip() for part in line.split("\t", 1)]
        else:
            parts = line.split()
            if len(parts) < 2:
                continue
            code, url = parts[0], parts[1]
        if url.startswith("http"):
            rows.append((normalize_code(code), url))
    return rows


def crawl_career_page(code: str, url: str) -> dict[str, Any]:
    headers = {"User-Agent": get_secret("CRAWL_USER_AGENT", USER_AGENT)}
    response = requests.get(url, timeout=45, headers=headers)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript"]):
        tag.extract()
    text = normalize_text(soup.get_text("\n"))
    lines = [line.strip() for line in text.splitlines() if len(line.strip()) >= 2]
    title_candidates = []
    for line in lines:
        if any(term.lower() in line.lower() for term in JOB_TITLE_TERMS):
            if not any(neg in line for neg in NEGATIVE_TERMS):
                title_candidates.append(line[:120])
    unique_titles = []
    for title in title_candidates:
        if title not in unique_titles:
            unique_titles.append(title)
    count = len(unique_titles)
    score = min(25.0, 6.0 + 3.0 * count) if count > 0 else 0.0
    return {
        "code": code,
        "career_url": url,
        "career_sales_job_count": count,
        "career_score": score,
        "career_titles": " / ".join(unique_titles[:8]),
    }


def add_career_scores(scores: pd.DataFrame, career_results: pd.DataFrame) -> pd.DataFrame:
    if scores.empty and career_results.empty:
        return scores
    if scores.empty:
        out = career_results.copy()
        out["company_name"] = ""
        out["direct_score"] = 0.0
        out["nlp_score"] = 0.0
        out["org_score"] = 0.0
        out["watch_score"] = 0.0
        out["hit_count"] = 0
        out["main_evidence"] = out["career_titles"]
        out["main_title"] = "公式採用ページ"
        out["main_url"] = out["career_url"]
        out["sources"] = "career"
        out["score"] = out["career_score"]
        out["rank"] = out["score"].map(rank_from_score)
        return out
    out = scores.copy()
    for _, c in career_results.iterrows():
        code = normalize_code(c.get("code"))
        if not code:
            continue
        mask = out["code"].astype(str).map(normalize_code) == code
        if mask.any():
            idx = out.index[mask][0]
            out.loc[idx, "career_score"] = max(float(out.loc[idx, "career_score"]), float(c.get("career_score") or 0))
            extra = str(c.get("career_titles") or "")
            if extra:
                out.loc[idx, "main_evidence"] = str(out.loc[idx, "main_evidence"] or "") + " / 採用: " + extra[:300]
            out.loc[idx, "sources"] = str(out.loc[idx, "sources"] or "") + ",career"
        else:
            new_row = {
                "code": code,
                "company_name": "",
                "direct_score": 0.0,
                "nlp_score": 0.0,
                "org_score": 0.0,
                "watch_score": 0.0,
                "career_score": float(c.get("career_score") or 0),
                "hit_count": 0,
                "latest_pubdate": "",
                "main_evidence": str(c.get("career_titles") or ""),
                "main_title": "公式採用ページ",
                "main_url": c.get("career_url") or "",
                "sources": "career",
            }
            out = pd.concat([out, pd.DataFrame([new_row])], ignore_index=True)
    for col in ["direct_score", "nlp_score", "org_score", "watch_score", "career_score"]:
        if col not in out.columns:
            out[col] = 0.0
    out["score"] = out[["direct_score", "nlp_score", "org_score", "watch_score", "career_score"]].fillna(0).sum(axis=1)
    out["rank"] = out["score"].map(rank_from_score)
    return out.sort_values(["score", "hit_count"], ascending=[False, False]).reset_index(drop=True)


def compare_previous(current: pd.DataFrame, previous: pd.DataFrame) -> pd.DataFrame:
    if current.empty or previous.empty or "code" not in current.columns or "code" not in previous.columns:
        return current
    cur = current.copy()
    prev = previous.copy()
    cur["code_norm"] = cur["code"].astype(str).map(normalize_code)
    prev["code_norm"] = prev["code"].astype(str).map(normalize_code)
    prev_cols = ["code_norm"]
    rename = {}
    for col in ["score", "rank", "career_score", "hit_count"]:
        if col in prev.columns:
            prev_cols.append(col)
            rename[col] = f"previous_{col}"
    merged = cur.merge(prev[prev_cols].rename(columns=rename), on="code_norm", how="left")
    if "previous_score" in merged.columns:
        merged["score_delta"] = merged["score"] - merged["previous_score"].fillna(0)
        merged = merged.sort_values(["score_delta", "score"], ascending=[False, False]).reset_index(drop=True)
    return merged.drop(columns=["code_norm"], errors="ignore")


def csv_download_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")



def sample_disclosures() -> list[dict[str, Any]]:
    """画面表示とスコア計算が動くかを確認するためのサンプル。実在企業データではありません。"""
    now = now_jst().strftime("%Y-%m-%d %H:%M:%S")
    return [
        {
            "source": "sample",
            "source_id": "sample-1",
            "pubdate": now,
            "company_code": "1234",
            "company_name": "サンプル株式会社A",
            "title": "中期経営計画における営業体制の強化および営業人員の増員に関するお知らせ",
            "document_url": "",
            "xbrl_url": "",
            "markets_string": "",
            "raw": {},
        },
        {
            "source": "sample",
            "source_id": "sample-2",
            "pubdate": now,
            "company_code": "5678",
            "company_name": "サンプル株式会社B",
            "title": "事業計画及び成長可能性に関する事項：エンタープライズ営業とカスタマーサクセス体制を拡充",
            "document_url": "",
            "xbrl_url": "",
            "markets_string": "",
            "raw": {},
        },
        {
            "source": "sample",
            "source_id": "sample-3",
            "pubdate": now,
            "company_code": "9012",
            "company_name": "サンプル株式会社C",
            "title": "2026年3月期 決算説明資料",
            "document_url": "",
            "xbrl_url": "",
            "markets_string": "",
            "raw": {},
        },
    ]


def render_help() -> None:
    with st.expander("ランクの見方と注意点", expanded=False):
        st.markdown(
            """
- **A**: 80点以上。営業人員・営業体制拡大の確度が高い候補。
- **B**: 60〜79点。一次情報を読む価値が高い候補。
- **C**: 40〜59点。弱いが監視候補。
- **D**: 40点未満。現時点では低確度。広め判定では「確認候補」として出ることがあります。

このアプリは候補抽出用です。最終判断は、開示PDF、会社IR、採用ページなどの一次情報で確認してください。
Streamlit無料運用ではサーバー側の保存を前提にしません。結果CSVを保存し、次回アップロードして差分を見る方式です。
"""
        )


def main() -> None:
    st.set_page_config(page_title=APP_TITLE, page_icon="🐘", layout="wide")
    st.title(f"🐘 {APP_TITLE}")
    st.caption(f"営業人員・営業体制の急拡大シグナルを無料API中心でチェックします。表示時刻: {now_jst():%Y-%m-%d %H:%M:%S JST}")

    edinet_api_key = get_secret("EDINET_API_KEY", "")
    jquants_api_key = get_secret("JQUANTS_API_KEY", "")

    with st.sidebar:
        st.header("1. 取得条件")
        mode = st.selectbox("Yanoshin/TDnetの取得対象", ["today", "yesterday", "recent", "日付指定", "期間指定"], index=2)
        today = now_jst().date()
        key = "today"
        if mode == "日付指定":
            one_day = st.date_input("日付", value=today)
            key = f"{one_day:%Y%m%d}"
        elif mode == "期間指定":
            start_day = st.date_input("開始日", value=today - timedelta(days=7))
            end_day = st.date_input("終了日", value=today)
            key = f"{start_day:%Y%m%d}-{end_day:%Y%m%d}"
        else:
            key = mode
        limit = st.number_input("取得件数上限", min_value=10, max_value=1000, value=500, step=50)
        keyword = st.text_input("Yanoshinキーワード絞り込み（空欄で全件）", value="")
        read_pdf = st.checkbox("PDF本文も読む（遅い・最初はOFF推奨）", value=False)
        max_pdf_reads = st.number_input("PDF本文取得の上限件数", min_value=1, max_value=100, value=15, step=1)
        pdf_pages = st.number_input("PDFごとの読むページ数", min_value=1, max_value=30, value=8, step=1)
        include_broad_candidates = st.checkbox("広めに候補を出す（Dランク含む）", value=True)

        st.header("2. 任意：EDINET")
        edinet_date = st.date_input("EDINET提出日", value=today)
        use_edinet = st.checkbox("EDINET書類一覧も見る", value=False)

        st.header("3. 任意：J-Quants")
        use_jquants_master = st.checkbox("J-Quants銘柄名で補正", value=False)
        jquants_date = st.text_input("J-Quants date（空欄可 / 例 20260430）", value="")

    render_help()

    st.subheader("A. 適時開示・EDINETを取得してスコア化")
    col1, col_sample, col2 = st.columns([1, 1, 2])
    with col1:
        run = st.button("取得して判定する", type="primary", use_container_width=True)
    with col_sample:
        sample_run = st.button("サンプルで表示確認", use_container_width=True)
    with col2:
        uploaded_prev = st.file_uploader("前回保存したCSVをアップロードすると、スコア差分も出します", type=["csv"])

    if sample_run:
        disclosures = sample_disclosures()
        st.success("サンプルデータで表示確認しました。これは実在企業データではありません。")
        st.session_state["last_disclosures"] = pd.DataFrame(disclosures)
        scores, evidences = score_disclosures(disclosures, read_pdf=False, include_broad_candidates=True)
        st.session_state["scores"] = scores
        st.session_state["evidences"] = evidences

    if run:
        disclosures: list[dict[str, Any]] = []
        try:
            with st.spinner("Yanoshin/TDnetから取得中..."):
                disclosures.extend(fetch_yanoshin(key=key, limit=int(limit), keyword=keyword.strip()))
            st.success(f"Yanoshin/TDnet: {len(disclosures)}件取得")
            st.session_state["last_disclosures"] = pd.DataFrame(disclosures)
        except Exception as e:
            st.error(f"Yanoshin/TDnetの取得に失敗しました: {e}")

        if use_edinet:
            if not edinet_api_key:
                st.warning("EDINET_API_KEY が Streamlit Secrets に未設定です。EDINETはスキップしました。")
            else:
                try:
                    with st.spinner("EDINET書類一覧を取得中..."):
                        edinet_docs = fetch_edinet_documents(edinet_date, edinet_api_key)
                    disclosures.extend(edinet_docs)
                    st.success(f"EDINET: {len(edinet_docs)}件取得")
                except Exception as e:
                    st.error(f"EDINETの取得に失敗しました: {e}")

        scores, evidences = score_disclosures(
            disclosures,
            read_pdf=read_pdf,
            max_pdf_reads=int(max_pdf_reads),
            pdf_pages=int(pdf_pages),
            include_broad_candidates=include_broad_candidates,
        )

        if use_jquants_master:
            if not jquants_api_key:
                st.warning("JQUANTS_API_KEY が Streamlit Secrets に未設定です。J-Quants補正はスキップしました。")
            else:
                try:
                    with st.spinner("J-Quants銘柄マスタを取得中..."):
                        master = fetch_jquants_master(jquants_api_key, date_str=jquants_date.strip())
                    if not master.empty and not scores.empty and "company_code" in master.columns:
                        name_map = master.drop_duplicates("company_code").set_index("company_code")
                        if "jquants_company_name" in name_map.columns:
                            scores["company_name"] = scores.apply(
                                lambda r: r["company_name"]
                                or name_map["jquants_company_name"].get(normalize_code(r["code"]), ""),
                                axis=1,
                            )
                    st.success(f"J-Quants銘柄マスタ: {len(master)}件取得")
                except Exception as e:
                    st.error(f"J-Quants銘柄マスタの取得に失敗しました: {e}")

        st.session_state["scores"] = scores
        st.session_state["evidences"] = evidences

    st.subheader("B. 任意：公式採用ページを確認")
    st.caption("1行に `証券コード,URL` の形で貼ります。例: `1234,https://example.com/recruit/`")
    career_text = st.text_area("公式採用ページURL", height=120, placeholder="1234,https://example.com/recruit/jobs/\n5678,https://example.co.jp/careers/")
    if st.button("採用ページを確認してスコアに加える", use_container_width=True):
        pairs = parse_career_urls(career_text)
        results = []
        if not pairs:
            st.warning("採用ページURLが読み取れませんでした。`証券コード,URL` の形で入力してください。")
        else:
            progress = st.progress(0, text="採用ページを確認中...")
            for idx, (code, url) in enumerate(pairs):
                try:
                    results.append(crawl_career_page(code, url))
                except Exception as e:
                    results.append({"code": code, "career_url": url, "career_sales_job_count": 0, "career_score": 0.0, "career_titles": f"取得失敗: {e}"})
                progress.progress((idx + 1) / len(pairs), text="採用ページを確認中...")
                time.sleep(0.2)
            progress.empty()
            career_df = pd.DataFrame(results)
            base_scores = st.session_state.get("scores", pd.DataFrame())
            st.session_state["scores"] = add_career_scores(base_scores, career_df)
            st.session_state["career_results"] = career_df
            st.success(f"採用ページ: {len(career_df)}社を確認しました")

    scores = st.session_state.get("scores", pd.DataFrame())
    evidences = st.session_state.get("evidences", pd.DataFrame())
    career_results = st.session_state.get("career_results", pd.DataFrame())

    previous = pd.DataFrame()
    if uploaded_prev is not None:
        try:
            previous = pd.read_csv(uploaded_prev)
        except Exception as e:
            st.error(f"前回CSVの読み込みに失敗しました: {e}")

    last_disclosures = st.session_state.get("last_disclosures", pd.DataFrame())
    if scores.empty and isinstance(last_disclosures, pd.DataFrame) and not last_disclosures.empty:
        st.warning("開示データは取得できていますが、現在の条件では営業拡大スコア対象がありません。PDF本文をONにするか、左メニューの『広めに候補を出す』をONにしてください。")
        with st.expander("取得できた開示一覧を確認する", expanded=True):
            cols = [c for c in ["pubdate", "company_code", "company_name", "title", "document_url"] if c in last_disclosures.columns]
            st.dataframe(last_disclosures[cols].head(200), use_container_width=True, height=360)

    if not scores.empty:
        view_scores = compare_previous(scores, previous) if not previous.empty else scores.copy()
        rank_filter = st.multiselect("表示ランク", options=["A", "B", "C", "D"], default=["A", "B", "C", "D"])
        if rank_filter:
            view_scores = view_scores[view_scores["rank"].isin(rank_filter)]

        st.subheader("C. スコア一覧")
        summary_cols = [
            "rank",
            "score",
            "code",
            "company_name",
            "direct_score",
            "nlp_score",
            "org_score",
            "watch_score",
            "career_score",
            "hit_count",
            "latest_pubdate",
            "main_title",
            "main_evidence",
            "main_url",
        ]
        if "score_delta" in view_scores.columns:
            summary_cols.insert(2, "score_delta")
        existing_cols = [c for c in summary_cols if c in view_scores.columns]
        st.dataframe(view_scores[existing_cols], use_container_width=True, height=520)

        col_a, col_b = st.columns(2)
        with col_a:
            st.download_button(
                "スコアCSVを保存",
                data=csv_download_bytes(view_scores),
                file_name=f"salesman_fueruzo_scores_{now_jst():%Y%m%d_%H%M}.csv",
                mime="text/csv",
                use_container_width=True,
            )
        with col_b:
            if not evidences.empty:
                st.download_button(
                    "根拠CSVを保存",
                    data=csv_download_bytes(evidences),
                    file_name=f"salesman_fueruzo_evidences_{now_jst():%Y%m%d_%H%M}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

    else:
        st.info("まだスコアがありません。まず「取得して判定する」を押してください。表示だけ確認したい場合は「サンプルで表示確認」を押してください。")

    if not evidences.empty:
        st.subheader("D. 根拠一覧")
        st.dataframe(evidences, use_container_width=True, height=360)

    if not career_results.empty:
        st.subheader("E. 採用ページ確認結果")
        st.dataframe(career_results, use_container_width=True, height=240)

    with st.expander("Secrets設定チェック", expanded=False):
        st.write({
            "EDINET_API_KEY": "設定済み" if bool(edinet_api_key) else "未設定",
            "JQUANTS_API_KEY": "設定済み" if bool(jquants_api_key) else "未設定",
            "CRAWL_USER_AGENT": get_secret("CRAWL_USER_AGENT", USER_AGENT),
        })


if __name__ == "__main__":
    main()
