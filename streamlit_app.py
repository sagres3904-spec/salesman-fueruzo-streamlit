from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import secrets
import time
from urllib.parse import urlencode, urljoin, urlparse
import zipfile
import xml.etree.ElementTree as ET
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
IRBANK_CONNECT_NOTICE = "IRBANK_MCP_URL を設定すると、IRBANK Connect MCPへ接続して取得します。未設定または接続失敗時はEDINET APIなどを補助的に使います。"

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
    "営業部",
    "営業拠点",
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

CAUTION_TERMS = ["M&A", "買収", "合併", "連結範囲", "子会社化", "株式取得", "事業譲受"]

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


@dataclass
class IrbankMcpConfig:
    url: str
    auth_type: str
    token: str
    transport: str
    tool_disclosures: str
    tool_edinet_docs: str
    tool_edinet_text: str
    tool_edinet_xbrl: str


def get_irbank_mcp_config() -> IrbankMcpConfig:
    return IrbankMcpConfig(
        url=get_secret("IRBANK_MCP_URL", "").strip(),
        auth_type=get_secret("IRBANK_MCP_AUTH_TYPE", "none").strip().lower() or "none",
        token=get_secret("IRBANK_MCP_TOKEN", "").strip(),
        transport=get_secret("IRBANK_MCP_TRANSPORT", "http").strip().lower() or "http",
        tool_disclosures=get_secret("IRBANK_TOOL_DISCLOSURES", "").strip(),
        tool_edinet_docs=get_secret("IRBANK_TOOL_EDINET_DOCS", "").strip(),
        tool_edinet_text=get_secret("IRBANK_TOOL_EDINET_TEXT", "").strip(),
        tool_edinet_xbrl=get_secret("IRBANK_TOOL_EDINET_XBRL", "").strip(),
    )


def mcp_headers(config: IrbankMcpConfig) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    auth_type = config.auth_type
    if auth_type == "none":
        return headers
    if auth_type == "bearer":
        if not config.token:
            raise ValueError("IRBANK_MCP_AUTH_TYPE が bearer ですが、IRBANK_MCP_TOKEN が空です。Streamlit Secretsを確認してください。")
        headers["Authorization"] = f"Bearer {config.token}"
        return headers
    if auth_type == "oauth":
        if not config.token:
            raise ValueError("IRBANK ConnectはOAuthログインが必要です。画面の『IRBANKにログイン』からログインしてください。")
        headers["Authorization"] = f"Bearer {config.token}"
        return headers
    raise ValueError("IRBANK_MCP_AUTH_TYPE は none / bearer / oauth のいずれかで設定してください。")


def mcp_rpc(config: IrbankMcpConfig, method: str, params: dict[str, Any] | None = None, rpc_id: int = 1) -> dict[str, Any]:
    if not config.url:
        raise ValueError("Streamlit SecretsにIRBANK_MCP_URLが設定されていません。")
    if config.transport not in {"http", "streamable_http", "jsonrpc"}:
        raise ValueError("現在このアプリが直接対応しているIRBANK_MCP_TRANSPORTは http / streamable_http / jsonrpc です。")
    payload = {"jsonrpc": "2.0", "id": rpc_id, "method": method}
    if params is not None:
        payload["params"] = params
    response = requests.post(config.url, headers=mcp_headers(config), json=payload, timeout=60)
    response.raise_for_status()
    data = response.json()
    if "error" in data:
        msg = data["error"].get("message") if isinstance(data.get("error"), dict) else str(data["error"])
        raise RuntimeError(msg or f"MCP {method} でエラーが返りました。")
    return data.get("result", data)


@st.cache_data(ttl=300, show_spinner=False)
def mcp_initialize_and_list_tools_cached(url: str, auth_type: str, token: str, transport: str) -> list[dict[str, Any]]:
    config = IrbankMcpConfig(url, auth_type, token, transport, "", "", "", "")
    try:
        mcp_rpc(
            config,
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": APP_TITLE, "version": "0.1"},
            },
            rpc_id=1,
        )
    except Exception:
        # Some HTTP JSON-RPC gateways do not require initialize; tools/list below is authoritative.
        pass
    result = mcp_rpc(config, "tools/list", rpc_id=2)
    tools = result.get("tools", result if isinstance(result, list) else [])
    if not isinstance(tools, list):
        raise RuntimeError("MCPサーバーには接続できましたが、ツール一覧を取得できません。tools/list の返却形式を確認してください。")
    return [t for t in tools if isinstance(t, dict)]


def list_irbank_mcp_tools(config: IrbankMcpConfig) -> list[dict[str, Any]]:
    return mcp_initialize_and_list_tools_cached(config.url, config.auth_type, config.token, config.transport)


def origin_from_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""


def well_known_candidates(base_url: str, suffix: str) -> list[str]:
    parsed = urlparse(base_url)
    origin = origin_from_url(base_url)
    path = parsed.path.rstrip("/")
    candidates = []
    if origin:
        candidates.append(urljoin(origin, f"/.well-known/{suffix}"))
        if path:
            candidates.append(urljoin(origin, f"/.well-known/{suffix}{path}"))
    return list(dict.fromkeys(candidates))


def fetch_json_optional(url: str) -> dict[str, Any]:
    headers = {"Accept": "application/json", "User-Agent": get_secret("CRAWL_USER_AGENT", USER_AGENT)}
    response = requests.get(url, headers=headers, timeout=30)
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


@st.cache_data(ttl=600, show_spinner=False)
def discover_irbank_oauth_metadata(mcp_url: str) -> dict[str, Any]:
    errors: list[str] = []
    protected_resource: dict[str, Any] = {}
    auth_server_url = ""
    for url in well_known_candidates(mcp_url, "oauth-protected-resource"):
        try:
            protected_resource = fetch_json_optional(url)
            servers = protected_resource.get("authorization_servers") or protected_resource.get("authorization_server") or []
            if isinstance(servers, str):
                servers = [servers]
            if servers:
                auth_server_url = str(servers[0]).rstrip("/")
                break
        except Exception as e:
            errors.append(f"{url}: {e}")
    candidates = []
    if auth_server_url:
        candidates.append(urljoin(auth_server_url + "/", ".well-known/oauth-authorization-server"))
        candidates.append(urljoin(auth_server_url + "/", ".well-known/openid-configuration"))
    for url in well_known_candidates(mcp_url, "oauth-authorization-server"):
        candidates.append(url)
    for url in well_known_candidates(mcp_url, "openid-configuration"):
        candidates.append(url)
    for url in list(dict.fromkeys(candidates)):
        try:
            metadata = fetch_json_optional(url)
            if metadata.get("authorization_endpoint") and metadata.get("token_endpoint"):
                metadata["_metadata_url"] = url
                metadata["_protected_resource"] = protected_resource
                return metadata
        except Exception as e:
            errors.append(f"{url}: {e}")
    raise RuntimeError("IRBANKのOAuth metadataを取得できません。IRBANK_MCP_URLが正しいか、MCPサーバーがOAuth metadataを公開しているか確認してください。" + (" / " + " | ".join(errors[:3]) if errors else ""))


def pkce_pair() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).decode().rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def current_query_value(name: str) -> str:
    try:
        value = st.query_params.get(name, "")
        if isinstance(value, list):
            return str(value[0]) if value else ""
        return str(value or "")
    except Exception:
        return ""


def register_oauth_client(metadata: dict[str, Any], redirect_uri: str) -> dict[str, Any]:
    endpoint = metadata.get("registration_endpoint")
    if not endpoint:
        raise RuntimeError("dynamic client registrationが使えません。IRBANK側でこのStreamlitアプリのcallback URLを許可する必要があります。")
    payload = {
        "client_name": APP_TITLE,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
    }
    response = requests.post(endpoint, json=payload, headers={"Content-Type": "application/json", "Accept": "application/json"}, timeout=30)
    if response.status_code >= 400:
        raise RuntimeError(f"dynamic client registrationに失敗しました。IRBANK側でcallback URL {redirect_uri} を許可する必要がある可能性があります。")
    data = response.json()
    if not data.get("client_id"):
        raise RuntimeError("dynamic client registrationに失敗しました。client_idが返りませんでした。")
    return data


def get_oauth_client(metadata: dict[str, Any], redirect_uri: str) -> dict[str, Any]:
    existing = st.session_state.get("irbank_oauth_client")
    if isinstance(existing, dict) and existing.get("client_id"):
        return existing
    client = register_oauth_client(metadata, redirect_uri)
    st.session_state["irbank_oauth_client"] = client
    return client


def build_oauth_authorization_url(metadata: dict[str, Any], client: dict[str, Any], redirect_uri: str) -> str:
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(24)
    st.session_state["irbank_oauth_state"] = state
    st.session_state["irbank_oauth_verifier"] = verifier
    scope = " ".join(metadata.get("scopes_supported", [])) if isinstance(metadata.get("scopes_supported"), list) else ""
    params = {
        "response_type": "code",
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if scope:
        params["scope"] = scope
    return str(metadata["authorization_endpoint"]) + "?" + urlencode(params)


def exchange_oauth_code(metadata: dict[str, Any], client: dict[str, Any], redirect_uri: str, code: str) -> dict[str, Any]:
    verifier = st.session_state.get("irbank_oauth_verifier", "")
    if not verifier:
        raise RuntimeError("IRBANKログインの状態情報が見つかりません。もう一度『IRBANKにログイン』からやり直してください。")
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client["client_id"],
        "code_verifier": verifier,
    }
    headers = {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}
    response = requests.post(str(metadata["token_endpoint"]), data=data, headers=headers, timeout=30)
    if response.status_code >= 400:
        raise RuntimeError(f"IRBANKログインは完了しましたが、token取得に失敗しました。callback URLやIRBANK側の許可設定を確認してください。HTTP {response.status_code}")
    token = response.json()
    if not token.get("access_token"):
        raise RuntimeError("IRBANKログインは完了しましたが、access tokenが返りませんでした。")
    st.session_state["irbank_oauth_access_token"] = token.get("access_token")
    if token.get("refresh_token"):
        st.session_state["irbank_oauth_refresh_token"] = token.get("refresh_token")
    st.session_state["irbank_oauth_token"] = token
    try:
        st.query_params.clear()
    except Exception:
        pass
    return token


def attach_oauth_token(config: IrbankMcpConfig) -> IrbankMcpConfig:
    if config.auth_type == "oauth":
        config.token = str(st.session_state.get("irbank_oauth_access_token", "") or "")
    return config

def tool_text(tool: dict[str, Any]) -> str:
    return " ".join(str(tool.get(k, "")) for k in ["name", "description", "title"]).lower()


def auto_detect_tool(tools: list[dict[str, Any]], kind: str, manual: str = "") -> str:
    names = {str(t.get("name", "")): t for t in tools if t.get("name")}
    if manual and manual in names:
        return manual
    keywords = {
        "disclosures": ["tdnet", "disclosure", "適時", "開示"],
        "edinet_docs": ["edinet", "documents", "docs", "書類", "一覧"],
        "edinet_text": ["edinet", "text", "本文", "content", "html"],
        "edinet_xbrl": ["edinet", "xbrl", "fact", "facts"],
    }.get(kind, [])
    scored: list[tuple[int, str]] = []
    for t in tools:
        name = str(t.get("name", ""))
        text = tool_text(t)
        score = sum(1 for kw in keywords if kw.lower() in text)
        if kind == "edinet_docs" and ("text" in text or "xbrl" in text or "fact" in text or "本文" in text):
            score -= 2
        if kind == "disclosures" and "edinet" in text:
            score -= 2
        if score > 0 and name:
            scored.append((score, name))
    if scored:
        return sorted(scored, reverse=True)[0][1]
    return manual if manual else ""


def tool_choice(label: str, tools: list[dict[str, Any]], detected: str, key: str) -> str:
    names = [str(t.get("name")) for t in tools if t.get("name")]
    options = [""] + names
    index = options.index(detected) if detected in options else 0
    return st.selectbox(label, options=options, index=index, key=key, format_func=lambda x: "未選択" if not x else x)


def mcp_args_from_schema(tool: dict[str, Any], start_day: date | None = None, end_day: date | None = None, limit: int | None = None, doc_id: str = "", url: str = "") -> dict[str, Any]:
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if not props:
        args: dict[str, Any] = {}
        if start_day:
            args.update({"start_date": start_day.isoformat(), "from": start_day.isoformat()})
        if end_day:
            args.update({"end_date": end_day.isoformat(), "to": end_day.isoformat()})
        if limit is not None:
            args["limit"] = int(limit)
        if doc_id:
            args["doc_id"] = doc_id
            args["docID"] = doc_id
        if url:
            args["url"] = url
        return args
    args = {}
    for name in props:
        n = str(name).lower()
        if doc_id and n in {"doc_id", "docid", "document_id", "documentid"}:
            args[name] = doc_id
        elif url and "url" in n:
            args[name] = url
        elif start_day and ("start" in n or "from" in n or n in {"date", "target_date"}):
            args[name] = start_day.isoformat()
        elif end_day and ("end" in n or "to" in n):
            args[name] = end_day.isoformat()
        elif limit is not None and ("limit" in n or "max" in n or "count" in n):
            args[name] = int(limit)
    return args


def call_irbank_mcp_tool(config: IrbankMcpConfig, tool_name: str, arguments: dict[str, Any]) -> Any:
    if not tool_name:
        raise ValueError("IRBANK MCPのツールが未選択です。画面のプルダウンでツールを選択してください。")
    return mcp_rpc(config, "tools/call", {"name": tool_name, "arguments": arguments}, rpc_id=3)


def parse_mcp_payload(payload: Any) -> Any:
    if isinstance(payload, dict) and "content" in payload:
        content = payload.get("content")
        if isinstance(content, list):
            values = []
            for item in content:
                if not isinstance(item, dict):
                    values.append(item)
                    continue
                if "json" in item:
                    values.append(item["json"])
                elif "text" in item:
                    txt = item.get("text") or ""
                    try:
                        values.append(json.loads(txt))
                    except Exception:
                        values.append(txt)
            if len(values) == 1:
                return values[0]
            return values
    if isinstance(payload, dict) and "structuredContent" in payload:
        return payload["structuredContent"]
    if isinstance(payload, str):
        try:
            return json.loads(payload)
        except Exception:
            return payload
    return payload


def flatten_records(data: Any) -> list[dict[str, Any]]:
    data = parse_mcp_payload(data)
    if isinstance(data, dict):
        for key in ["items", "results", "documents", "disclosures", "data", "rows"]:
            if isinstance(data.get(key), list):
                return [r for r in data[key] if isinstance(r, dict)]
        return [data]
    if isinstance(data, list):
        rows: list[dict[str, Any]] = []
        for item in data:
            parsed = parse_mcp_payload(item)
            if isinstance(parsed, list):
                rows.extend([r for r in parsed if isinstance(r, dict)])
            elif isinstance(parsed, dict):
                rows.append(parsed)
        return rows
    return []


def first_value(row: dict[str, Any], keys: list[str]) -> Any:
    lower_map = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key in row and row[key] not in [None, ""]:
            return row[key]
        v = lower_map.get(key.lower())
        if v not in [None, ""]:
            return v
    return ""


def normalize_mcp_disclosures(payload: Any) -> list[dict[str, Any]]:
    rows = []
    for r in flatten_records(payload):
        rows.append({
            "source": "irbank_mcp_disclosure",
            "source_id": str(first_value(r, ["id", "source_id", "disclosure_id", "document_id"])),
            "pubdate": first_value(r, ["date", "pubdate", "published_at", "datetime", "time"]),
            "company_code": normalize_code(first_value(r, ["code", "company_code", "secCode", "security_code"])),
            "company_name": first_value(r, ["company_name", "company", "filerName", "name"]),
            "title": first_value(r, ["title", "subject", "document_type", "category"]),
            "document_url": first_value(r, ["url", "pdf_url", "document_url", "link"]),
            "xbrl_url": first_value(r, ["xbrl_url", "url_xbrl"]),
            "markets_string": first_value(r, ["market", "markets_string", "exchange"]),
            "category": first_value(r, ["category", "type"]),
            "raw": r,
        })
    return rows


def normalize_mcp_edinet_docs(payload: Any) -> list[dict[str, Any]]:
    rows = []
    for r in flatten_records(payload):
        doc_id = str(first_value(r, ["doc_id", "docID", "docId", "document_id", "id"]))
        rows.append({
            "source": "irbank_mcp_edinet_docs",
            "source_id": doc_id,
            "doc_id": doc_id,
            "pubdate": first_value(r, ["submit_date", "submitDateTime", "date", "pubdate"]),
            "company_code": normalize_code(first_value(r, ["code", "company_code", "secCode", "security_code"])),
            "company_name": first_value(r, ["company_name", "filerName", "filer", "name"]),
            "title": first_value(r, ["document_type", "docDescription", "title", "description"]),
            "document_url": first_value(r, ["url", "document_url", "pdf_url"]),
            "xbrl_url": first_value(r, ["xbrl_url", "url_xbrl"]),
            "markets_string": "",
            "raw": r,
        })
    return rows


def normalize_mcp_text(payload: Any) -> str:
    data = parse_mcp_payload(payload)
    if isinstance(data, str):
        return normalize_text(data)
    if isinstance(data, dict):
        return normalize_text(str(first_value(data, ["text", "body", "content", "document_text", "html"])))
    if isinstance(data, list):
        return normalize_text("\n".join(str(x) for x in data))
    return ""


def normalize_mcp_xbrl_facts(payload: Any, doc_id: str) -> list[dict[str, Any]]:
    facts = []
    for r in flatten_records(payload):
        element = str(first_value(r, ["element_name", "element", "name", "concept", "qname"]))
        label = str(first_value(r, ["label_ja", "label", "ja_label", "name_ja"] ))
        text = element + " " + label
        if not any(h.lower() in text.lower() for h in XBRL_EMPLOYEE_HINTS):
            continue
        facts.append({
            "source_id": doc_id,
            "element_name": element,
            "label_ja": label,
            "context": first_value(r, ["context", "contextRef", "context_ref"]),
            "period": first_value(r, ["period", "instant", "endDate", "end_date"]),
            "value": first_value(r, ["value", "amount", "numeric_value"]),
            "unit": first_value(r, ["unit", "unitRef", "unit_ref"]),
            "decimals": first_value(r, ["decimals"]),
        })
    return facts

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
                "edinet_text_score": 0.0,
                "org_score": 0.0,
                "watch_score": 0.0,
                "xbrl_employee_score": 0.0,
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
        current["edinet_text_score"] = max(float(current["edinet_text_score"]), nlp)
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
                "edinet_text_score": nlp,
                "org_score": org,
                "watch_score": broad_score,
                "role_hits": ", ".join(signal.role_hits),
                "expansion_hits": ", ".join(signal.expansion_hits),
                "org_hits": ", ".join(signal.org_hits),
                "pdf_status": pdf_status,
                "source": d.get("source"),
            }
        )
        if not current["main_evidence"] or direct + nlp + org + broad_score >= float(current["direct_score"]) + float(current["edinet_text_score"]) + float(current["org_score"]) + float(current.get("watch_score", 0.0)):
            current["main_evidence"] = evidence_text
            current["main_title"] = title
            current["main_url"] = doc_url

        if progress:
            progress.progress(min(1.0, (idx + 1) / max(1, len(disclosures))), text="適時開示を判定しています...")

    if progress:
        progress.empty()

    rows = []
    for row in grouped.values():
        row["score"] = float(row["direct_score"]) + float(row["edinet_text_score"]) + float(row.get("xbrl_employee_score", 0.0)) + float(row["org_score"]) + float(row.get("watch_score", 0.0)) + float(row["career_score"])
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
        out["edinet_text_score"] = 0.0
        out["org_score"] = 0.0
        out["watch_score"] = 0.0
        out["xbrl_employee_score"] = 0.0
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
                "edinet_text_score": 0.0,
                "org_score": 0.0,
                "watch_score": 0.0,
                "xbrl_employee_score": 0.0,
                "career_score": float(c.get("career_score") or 0),
                "hit_count": 0,
                "latest_pubdate": "",
                "main_evidence": str(c.get("career_titles") or ""),
                "main_title": "公式採用ページ",
                "main_url": c.get("career_url") or "",
                "sources": "career",
            }
            out = pd.concat([out, pd.DataFrame([new_row])], ignore_index=True)
    for col in ["direct_score", "edinet_text_score", "xbrl_employee_score", "org_score", "watch_score", "career_score"]:
        if col not in out.columns:
            out[col] = 0.0
    out["score"] = out[["direct_score", "edinet_text_score", "xbrl_employee_score", "org_score", "watch_score", "career_score"]].fillna(0).sum(axis=1)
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



def clamp_to_yesterday(d: date) -> date:
    yesterday = now_jst().date() - timedelta(days=1)
    return min(d, yesterday)


def date_range_days(start: date, end: date) -> list[date]:
    start = clamp_to_yesterday(start)
    end = clamp_to_yesterday(end)
    if end < start:
        start = end
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def resolve_target_dates(mode: str, start_day: date | None = None, end_day: date | None = None) -> tuple[date, date, str]:
    today = now_jst().date()
    yesterday = today - timedelta(days=1)
    if mode == "最新反映日":
        return yesterday, yesterday, "最新反映日（IRBANK適時開示は翌日反映想定）"
    if mode == "前日":
        return yesterday, yesterday, "前日"
    if mode == "期間指定":
        s = start_day or yesterday
        e = clamp_to_yesterday(end_day or yesterday)
        return min(s, e), e, "期間指定"
    d = clamp_to_yesterday(start_day or yesterday)
    return d, d, "日付指定"


def has_caution(text: str) -> str:
    hits = [t for t in CAUTION_TERMS if t.lower() in (text or "").lower()]
    return ", ".join(hits[:5])


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_irbank_connect_disclosures(start_day: date, end_day: date, limit: int = 300) -> list[dict[str, Any]]:
    """IRBANK Connect MCP用の受け口。Community Cloudでは直接MCPを呼べないため空で返す。"""
    return []


@st.cache_data(ttl=1800, show_spinner=False)
def fetch_irbank_connect_edinet_documents(start_day: date, end_day: date, api_key: str, limit: int = 300) -> list[dict[str, Any]]:
    """IRBANK Connect MCPがない環境ではEDINET APIを書類一覧の補助取得に使う。"""
    rows: list[dict[str, Any]] = []
    for d in date_range_days(start_day, end_day):
        if len(rows) >= limit:
            break
        rows.extend(fetch_edinet_documents(d, api_key)[: max(0, limit - len(rows))])
    return rows[:limit]


def edinet_document_bytes(doc_id: str, api_key: str, doc_type: int = 1) -> bytes:
    url = f"https://api.edinet-fsa.go.jp/api/v2/documents/{doc_id}"
    params = {"type": doc_type, "Subscription-Key": api_key}
    headers = {"User-Agent": get_secret("CRAWL_USER_AGENT", USER_AGENT)}
    response = requests.get(url, params=params, timeout=60, headers=headers)
    response.raise_for_status()
    return response.content


def text_from_edinet_zip(content: bytes, max_chars: int = 120_000) -> str:
    texts: list[str] = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = [n for n in zf.namelist() if n.lower().endswith((".htm", ".html", ".txt", ".xhtml"))]
        for name in names[:20]:
            data = zf.read(name)
            soup = BeautifulSoup(data, "html.parser")
            for tag in soup(["script", "style"]):
                tag.extract()
            t = normalize_text(soup.get_text("\n"))
            if t:
                texts.append(t)
            if sum(len(x) for x in texts) >= max_chars:
                break
    return "\n".join(texts)[:max_chars]


XBRL_EMPLOYEE_HINTS = ["従業員", "社員", "平均年間給与", "平均年齢", "平均勤続", "臨時雇用", "Employee", "Employees", "AverageAnnualSalary", "AverageAge", "AverageLengthOfService"]


def parse_contexts(root: ET.Element) -> dict[str, str]:
    contexts: dict[str, str] = {}
    for ctx in root.iter():
        if ctx.tag.split('}')[-1] != 'context':
            continue
        cid = ctx.attrib.get('id', '')
        parts = []
        for child in ctx.iter():
            local = child.tag.split('}')[-1]
            if local in {"instant", "startDate", "endDate", "identifier"} and child.text:
                parts.append(f"{local}:{child.text}")
        if cid:
            contexts[cid] = "; ".join(parts)
    return contexts


def facts_from_edinet_zip(content: bytes, doc_id: str, max_facts: int = 500) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        xbrls = [n for n in zf.namelist() if n.lower().endswith((".xbrl", ".xml"))]
        label_map: dict[str, str] = {}
        for name in [n for n in zf.namelist() if "label" in n.lower() and n.lower().endswith(".xml")][:20]:
            try:
                txt = zf.read(name).decode("utf-8", errors="ignore")
                for m in re.finditer(r'<label[^>]*(?:xlink:label|label)="([^"]+)"[^>]*>(.*?)</', txt, re.S):
                    label_map[m.group(1)] = BeautifulSoup(m.group(2), "html.parser").get_text(" ")
            except Exception:
                continue
        for name in xbrls[:10]:
            try:
                root = ET.fromstring(zf.read(name))
            except Exception:
                continue
            contexts = parse_contexts(root)
            for el in root.iter():
                if len(facts) >= max_facts:
                    return facts
                val = (el.text or "").strip()
                if not val or len(val) > 80:
                    continue
                elem = el.tag.split('}')[-1]
                hay = elem + " " + label_map.get(elem, "")
                if not any(h.lower() in hay.lower() for h in XBRL_EMPLOYEE_HINTS):
                    continue
                ctx = el.attrib.get("contextRef", "")
                facts.append({
                    "source_id": doc_id,
                    "element_name": elem,
                    "label_ja": label_map.get(elem, ""),
                    "context": ctx,
                    "period": contexts.get(ctx, ""),
                    "value": val,
                    "unit": el.attrib.get("unitRef", ""),
                    "decimals": el.attrib.get("decimals", ""),
                })
    return facts


def score_xbrl_facts(facts: list[dict[str, Any]]) -> dict[str, Any]:
    nums = []
    for f in facts:
        text = f.get("element_name", "") + f.get("label_ja", "")
        if "従業" in text or "Employee" in text:
            try:
                nums.append(float(str(f.get("value", "")).replace(',', '')))
            except Exception:
                pass
    delta = nums[0] - nums[-1] if len(nums) >= 2 else 0.0
    yoy = (delta / nums[-1] * 100.0) if len(nums) >= 2 and nums[-1] else 0.0
    score = 0.0
    if delta >= 100 or yoy >= 20:
        score = 18.0
    elif delta >= 30 or yoy >= 10:
        score = 10.0
    elif delta > 0:
        score = 4.0
    return {"xbrl_employee_score": score, "employee_delta": delta, "employee_yoy": yoy}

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
    st.caption(f"JST現在時刻: {now_jst():%Y-%m-%d %H:%M:%S JST} / データソース: IRBANK Connect")

    edinet_api_key = get_secret("EDINET_API_KEY", "")
    jquants_api_key = get_secret("JQUANTS_API_KEY", "")
    irbank_config = attach_oauth_token(get_irbank_mcp_config())
    default_redirect_uri = st.session_state.get("irbank_redirect_uri", "")
    if irbank_config.auth_type == "oauth" and not default_redirect_uri:
        default_redirect_uri = "https://salesman-fueruzo-app.streamlit.app/"

    if not irbank_config.url:
        st.info("IRBANK Connect: 未設定（Streamlit SecretsにIRBANK_MCP_URLが設定されていません）")
    elif st.session_state.get("irbank_mcp_connected"):
        st.success("IRBANK Connect: 接続済み")
    elif irbank_config.auth_type == "oauth" and st.session_state.get("irbank_oauth_access_token"):
        st.success("IRBANK Connect: OAuthログイン済み")
    elif irbank_config.auth_type == "oauth":
        st.warning("IRBANK Connect: 未ログイン")
    elif st.session_state.get("irbank_mcp_failed"):
        st.error("IRBANK Connect: 接続失敗")
    else:
        st.warning("IRBANK Connect: 未接続。下の接続テストを押すと tools/list を確認できます。")
    st.caption(IRBANK_CONNECT_NOTICE)

    if irbank_config.auth_type == "oauth":
        with st.expander("IRBANK OAuthログイン", expanded=not bool(st.session_state.get("irbank_oauth_access_token"))):
            redirect_uri = st.text_input("このStreamlitアプリのcallback URL", value=default_redirect_uri, help="Streamlit Community Cloudで公開されているアプリURLを入力してください。例: https://salesman-fueruzo-app.streamlit.app/")
            st.session_state["irbank_redirect_uri"] = redirect_uri
            code = current_query_value("code")
            state = current_query_value("state")
            if code:
                try:
                    if state != st.session_state.get("irbank_oauth_state"):
                        raise RuntimeError("IRBANKログインのstateが一致しません。もう一度『IRBANKにログイン』からやり直してください。")
                    metadata = discover_irbank_oauth_metadata(irbank_config.url)
                    client = get_oauth_client(metadata, redirect_uri)
                    exchange_oauth_code(metadata, client, redirect_uri, code)
                    irbank_config = attach_oauth_token(irbank_config)
                    st.success("IRBANK Connect: OAuthログイン済み")
                except Exception as e:
                    st.error(f"IRBANKログインは完了しましたが、token取得に失敗しました。詳細: {e}")
            if st.session_state.get("irbank_oauth_access_token"):
                st.success("IRBANK Connect: OAuthログイン済み")
                if st.button("IRBANKログイン状態をクリア", use_container_width=True):
                    for key in ["irbank_oauth_access_token", "irbank_oauth_refresh_token", "irbank_oauth_token", "irbank_oauth_state", "irbank_oauth_verifier", "irbank_mcp_tools", "irbank_mcp_connected"]:
                        st.session_state.pop(key, None)
                    st.rerun()
            else:
                try:
                    if not irbank_config.url:
                        raise ValueError("IRBANK_MCP_URLが設定されていません。")
                    if not redirect_uri:
                        raise ValueError("callback URLを入力してください。")
                    metadata = discover_irbank_oauth_metadata(irbank_config.url)
                    client = get_oauth_client(metadata, redirect_uri)
                    auth_url = build_oauth_authorization_url(metadata, client, redirect_uri)
                    st.link_button("IRBANKにログイン", auth_url, use_container_width=True)
                except Exception as e:
                    st.warning(f"IRBANK OAuthログインを開始できません。{e}")

    with st.expander("IRBANK MCP接続テスト", expanded=not bool(st.session_state.get("irbank_mcp_connected"))):
        st.write("Streamlit Secrets の IRBANK_MCP_URL / 認証設定を使って、MCPサーバーの tools/list を取得します。OAuthの場合は先にIRBANKへログインしてください。")
        if st.button("IRBANK MCP接続テスト", use_container_width=True):
            try:
                if not irbank_config.url:
                    raise ValueError("Streamlit SecretsにIRBANK_MCP_URLが設定されていません。")
                if irbank_config.auth_type == "oauth" and not irbank_config.token:
                    raise ValueError("IRBANK Connectは未ログインです。先に『IRBANKにログイン』を押してください。")
                tools = list_irbank_mcp_tools(irbank_config)
                st.session_state["irbank_mcp_tools"] = tools
                st.session_state["irbank_mcp_connected"] = True
                st.session_state["irbank_mcp_failed"] = False
                st.success("IRBANK Connect: 接続済み")
                st.dataframe(pd.DataFrame([{"name": t.get("name"), "description": t.get("description"), "inputSchema": json.dumps(t.get("inputSchema", {}), ensure_ascii=False)} for t in tools]), use_container_width=True)
            except Exception as e:
                st.session_state["irbank_mcp_connected"] = False
                st.session_state["irbank_mcp_failed"] = True
                st.error("IRBANK Connect: 接続失敗")
                st.warning(f"初心者向けヒント: Streamlit SecretsのIRBANK_MCP_URL、IRBANK_MCP_AUTH_TYPE、OAuthログイン状態を確認してください。詳細: {e}")

    today = now_jst().date()
    yesterday = today - timedelta(days=1)

    with st.sidebar:
        st.header("対象日")
        target_mode = st.selectbox("対象日", ["最新反映日", "前日", "日付指定", "期間指定"], index=0)
        if target_mode == "期間指定":
            start_in = st.date_input("開始日", value=yesterday - timedelta(days=7))
            end_in = st.date_input("終了日", value=yesterday)
        else:
            start_in = st.date_input("日付", value=yesterday) if target_mode == "日付指定" else yesterday
            end_in = start_in
        start_day, end_day, target_label = resolve_target_dates(target_mode, start_in, end_in)
        if end_in >= today if isinstance(end_in, date) else False:
            st.info(f"終了日が今日以降のため、{yesterday:%Y-%m-%d} に丸めました。")

        st.header("取得メニュー")
        get_disclosures = st.checkbox("適時開示を取得", value=True)
        get_edinet = st.checkbox("EDINETを取得", value=True)
        read_edinet_text = st.checkbox("EDINET本文を読む", value=True)
        read_edinet_xbrl = st.checkbox("EDINET XBRLを読む", value=True)
        read_pdf = st.checkbox("PDF本文を読む", value=False)
        use_jquants_master = st.checkbox("J-Quants銘柄名補正", value=False)
        use_career = st.checkbox("公式採用ページ", value=True)
        legacy_yanoshin = st.checkbox("旧データソース（Yanoshin/TDnet）を補助的に使う", value=False)

        st.header("上限（過剰アクセス防止）")
        limit = st.number_input("取得件数上限", min_value=10, max_value=1000, value=300, step=50)
        max_text_reads = st.number_input("本文取得上限", min_value=0, max_value=100, value=20, step=1)
        max_xbrl_reads = st.number_input("XBRL取得上限", min_value=0, max_value=100, value=20, step=1)
        max_pdf_reads = st.number_input("PDF本文取得上限", min_value=0, max_value=100, value=10, step=1)
        pdf_pages = st.number_input("PDFごとの読むページ数", min_value=1, max_value=30, value=8, step=1)
        include_broad_candidates = st.checkbox("広めに候補を出す（Dランク含む）", value=True)
        jquants_date = st.text_input("J-Quants date（空欄可 / 例 20260430）", value="")

        st.header("IRBANK MCPツール選択")
        tools = st.session_state.get("irbank_mcp_tools", [])
        if irbank_config.url and not tools:
            st.caption("接続テスト後、または取得実行時に tools/list の結果から選択できます。")
        detected_disclosures = auto_detect_tool(tools, "disclosures", irbank_config.tool_disclosures)
        detected_edinet_docs = auto_detect_tool(tools, "edinet_docs", irbank_config.tool_edinet_docs)
        detected_edinet_text = auto_detect_tool(tools, "edinet_text", irbank_config.tool_edinet_text)
        detected_edinet_xbrl = auto_detect_tool(tools, "edinet_xbrl", irbank_config.tool_edinet_xbrl)
        selected_tool_disclosures = tool_choice("適時開示一覧ツール", tools, detected_disclosures, "tool_disclosures") if tools else irbank_config.tool_disclosures
        selected_tool_edinet_docs = tool_choice("EDINET書類一覧ツール", tools, detected_edinet_docs, "tool_edinet_docs") if tools else irbank_config.tool_edinet_docs
        selected_tool_edinet_text = tool_choice("EDINET本文取得ツール", tools, detected_edinet_text, "tool_edinet_text") if tools else irbank_config.tool_edinet_text
        selected_tool_edinet_xbrl = tool_choice("EDINET XBRL facts取得ツール", tools, detected_edinet_xbrl, "tool_edinet_xbrl") if tools else irbank_config.tool_edinet_xbrl

    render_help()
    st.info(f"対象期間: {start_day:%Y-%m-%d} 〜 {end_day:%Y-%m-%d}（{target_label}）。適時開示は当日分を取得しません。")

    st.subheader("スコアと根拠の一覧")
    col1, col_sample, col2 = st.columns([1, 1, 2])
    with col1:
        run = st.button("取得して判定する", type="primary", use_container_width=True)
    with col_sample:
        sample_run = st.button("サンプルで表示確認", use_container_width=True)
    with col2:
        uploaded_prev = st.file_uploader("前回保存したCSVをアップロードすると、スコア差分も出します", type=["csv"])

    diagnostics = {
        "IRBANK MCP接続状態": "接続済み" if st.session_state.get("irbank_mcp_connected") else ("未設定" if not irbank_config.url else "未接続"),
        "MCP tools/list取得件数": len(st.session_state.get("irbank_mcp_tools", [])),
        "適時開示取得件数": 0,
        "EDINET書類取得件数": 0,
        "EDINET本文取得件数": 0,
        "XBRL facts取得件数": 0,
        "スコア対象件数": 0,
    }

    if sample_run:
        disclosures = sample_disclosures()
        scores, evidences = score_disclosures(disclosures, read_pdf=False, include_broad_candidates=True)
        st.session_state.update({"scores": scores, "evidences": evidences, "last_disclosures": pd.DataFrame(disclosures), "diagnostics": {**diagnostics, "適時開示取得件数": len(disclosures), "スコア対象件数": len(scores)}})
        st.success("サンプルデータで表示確認しました。これは実在企業データではありません。")

    if run:
        disclosures: list[dict[str, Any]] = []
        edinet_docs: list[dict[str, Any]] = []
        edinet_text_count = 0
        xbrl_fact_count = 0
        try:
            mcp_tools = st.session_state.get("irbank_mcp_tools", [])
            mcp_connected = False
            if irbank_config.url:
                try:
                    if not mcp_tools:
                        with st.spinner("IRBANK MCP tools/list を取得中..."):
                            mcp_tools = list_irbank_mcp_tools(irbank_config)
                        st.session_state["irbank_mcp_tools"] = mcp_tools
                    st.session_state["irbank_mcp_connected"] = True
                    st.session_state["irbank_mcp_failed"] = False
                    mcp_connected = True
                    diagnostics["IRBANK MCP接続状態"] = "接続済み"
                    diagnostics["MCP tools/list取得件数"] = len(mcp_tools)
                except Exception as e:
                    st.session_state["irbank_mcp_connected"] = False
                    st.session_state["irbank_mcp_failed"] = True
                    diagnostics["IRBANK MCP接続状態"] = "接続失敗"
                    st.error(f"IRBANK Connect: 接続失敗。Streamlit Secretsの設定を確認してください。詳細: {e}")
            tools_by_name = {str(t.get("name")): t for t in mcp_tools if t.get("name")}
            disclosure_tool = selected_tool_disclosures or auto_detect_tool(mcp_tools, "disclosures", irbank_config.tool_disclosures)
            edinet_docs_tool = selected_tool_edinet_docs or auto_detect_tool(mcp_tools, "edinet_docs", irbank_config.tool_edinet_docs)
            edinet_text_tool = selected_tool_edinet_text or auto_detect_tool(mcp_tools, "edinet_text", irbank_config.tool_edinet_text)
            edinet_xbrl_tool = selected_tool_edinet_xbrl or auto_detect_tool(mcp_tools, "edinet_xbrl", irbank_config.tool_edinet_xbrl)

            if get_disclosures:
                if mcp_connected and disclosure_tool:
                    with st.spinner("IRBANK Connectから適時開示を取得中..."):
                        args = mcp_args_from_schema(tools_by_name.get(disclosure_tool, {}), start_day, end_day, int(limit))
                        irbank_rows = normalize_mcp_disclosures(call_irbank_mcp_tool(irbank_config, disclosure_tool, args))
                    disclosures.extend(irbank_rows)
                    diagnostics["適時開示取得件数"] = len(irbank_rows)
                    st.success(f"IRBANK Connect 適時開示: {len(irbank_rows)}件取得")
                elif mcp_connected:
                    st.warning("適時開示ツールが自動判定できません。画面のプルダウンで選択してください。")
                else:
                    st.warning("IRBANK Connectに接続していないため、IRBANKから適時開示を取得済みとは表示しません。")
            if legacy_yanoshin:
                key = f"{start_day:%Y%m%d}" if start_day == end_day else f"{start_day:%Y%m%d}-{end_day:%Y%m%d}"
                with st.spinner("旧データソース（Yanoshin/TDnet）から補助取得中..."):
                    disclosures.extend(fetch_yanoshin(key=key, limit=int(limit)))
                diagnostics["適時開示取得件数"] = len(disclosures)
            if get_edinet:
                if mcp_connected and edinet_docs_tool:
                    with st.spinner("IRBANK ConnectからEDINET書類一覧を取得中..."):
                        args = mcp_args_from_schema(tools_by_name.get(edinet_docs_tool, {}), start_day, end_day, int(limit))
                        edinet_docs = normalize_mcp_edinet_docs(call_irbank_mcp_tool(irbank_config, edinet_docs_tool, args))
                    diagnostics["EDINET書類取得件数"] = len(edinet_docs)
                    disclosures.extend(edinet_docs)
                    st.success(f"IRBANK Connect EDINET書類: {len(edinet_docs)}件取得")
                elif mcp_connected:
                    st.warning("EDINET書類一覧ツールが自動判定できません。画面のプルダウンで選択してください。")
                elif edinet_api_key:
                    with st.spinner("補助ソースのEDINET APIから書類一覧を取得中..."):
                        edinet_docs = fetch_irbank_connect_edinet_documents(start_day, end_day, edinet_api_key, int(limit))
                    diagnostics["EDINET書類取得件数"] = len(edinet_docs)
                    disclosures.extend(edinet_docs)
                    st.info(f"補助ソース EDINET API: {len(edinet_docs)}件取得")
                else:
                    st.warning("EDINET_API_KEY が未設定で、IRBANK MCPにも接続できていないため、EDINETはスキップしました。")
            xbrl_rows: list[dict[str, Any]] = []
            if edinet_docs and (read_edinet_text or read_edinet_xbrl):
                progress = st.progress(0, text="EDINET本文/XBRLを解析中...")
                for idx, doc in enumerate(edinet_docs[: max(int(max_text_reads), int(max_xbrl_reads))]):
                    doc_id = str(doc.get("doc_id") or doc.get("source_id") or "")
                    doc_url = str(doc.get("document_url") or "")
                    if not doc_id and not doc_url:
                        continue
                    try:
                        if mcp_connected:
                            if read_edinet_text and idx < int(max_text_reads):
                                if not edinet_text_tool:
                                    st.warning("EDINET本文取得ツールが自動判定できません。画面のプルダウンで選択してください。")
                                else:
                                    args = mcp_args_from_schema(tools_by_name.get(edinet_text_tool, {}), doc_id=doc_id, url=doc_url)
                                    text = normalize_mcp_text(call_irbank_mcp_tool(irbank_config, edinet_text_tool, args))
                                    if text:
                                        edinet_text_count += 1
                                        doc["title"] = str(doc.get("title") or "") + "\n" + text
                                        doc["source"] = "irbank_mcp_edinet_text"
                            if read_edinet_xbrl and idx < int(max_xbrl_reads):
                                if not edinet_xbrl_tool:
                                    st.warning("EDINET XBRL facts取得ツールが自動判定できません。画面のプルダウンで選択してください。")
                                else:
                                    args = mcp_args_from_schema(tools_by_name.get(edinet_xbrl_tool, {}), doc_id=doc_id, url=doc_url)
                                    facts = normalize_mcp_xbrl_facts(call_irbank_mcp_tool(irbank_config, edinet_xbrl_tool, args), doc_id)
                                    xbrl_rows.extend(facts)
                                    doc.update(score_xbrl_facts(facts))
                                    doc["xbrl_source"] = "irbank_mcp_xbrl"
                        elif edinet_api_key:
                            content = edinet_document_bytes(doc_id, edinet_api_key, doc_type=1)
                            if read_edinet_text and idx < int(max_text_reads):
                                text = text_from_edinet_zip(content)
                                if text:
                                    edinet_text_count += 1
                                    doc["title"] = str(doc.get("title") or "") + "\n" + text
                                    doc["document_url"] = f"https://disclosure2.edinet-fsa.go.jp/WEEK0010.aspx?docID={doc_id}"
                            if read_edinet_xbrl and idx < int(max_xbrl_reads):
                                facts = facts_from_edinet_zip(content, doc_id)
                                xbrl_rows.extend(facts)
                                doc.update(score_xbrl_facts(facts))
                                doc["xbrl_source"] = "edinet_api_xbrl"
                    except Exception as e:
                        st.warning(f"EDINET書類 {doc_id or doc_url} の本文/XBRL取得に失敗しました。時間をおいて再実行してください。詳細: {str(e)[:120]}")
                    progress.progress((idx + 1) / max(1, min(len(edinet_docs), max(int(max_text_reads), int(max_xbrl_reads)))), text="EDINET本文/XBRLを解析中...")
                    time.sleep(0.2)
                progress.empty()
            diagnostics["EDINET本文取得件数"] = edinet_text_count
            diagnostics["XBRL facts取得件数"] = len(xbrl_rows)

            scores, evidences = score_disclosures(disclosures, read_pdf=read_pdf, max_pdf_reads=int(max_pdf_reads), pdf_pages=int(pdf_pages), include_broad_candidates=include_broad_candidates)
            if (not scores.empty) or edinet_docs:
                if scores.empty:
                    scores = pd.DataFrame(columns=["code", "company_name", "direct_score", "edinet_text_score", "xbrl_employee_score", "org_score", "career_score", "watch_score", "hit_count", "latest_pubdate", "main_evidence", "main_title", "main_url", "sources", "employee_delta", "employee_yoy"])
                for col in ["xbrl_employee_score", "employee_delta", "employee_yoy"]:
                    if col not in scores.columns:
                        scores[col] = 0.0
                extra_xbrl_rows = []
                for d in edinet_docs:
                    code = normalize_code(d.get("company_code"))
                    xscore = float(d.get("xbrl_employee_score") or 0)
                    if code and xscore > 0:
                        mask = scores["code"].astype(str).map(normalize_code) == code
                        if mask.any():
                            scores.loc[mask, "xbrl_employee_score"] = scores.loc[mask, "xbrl_employee_score"].clip(lower=xscore)
                            scores.loc[mask, "employee_delta"] = d.get("employee_delta", 0)
                            scores.loc[mask, "employee_yoy"] = d.get("employee_yoy", 0)
                        else:
                            extra_xbrl_rows.append({
                                "code": code,
                                "company_name": d.get("company_name") or "",
                                "direct_score": 0.0,
                                "edinet_text_score": 0.0,
                                "xbrl_employee_score": min(xscore, 18.0),
                                "org_score": 0.0,
                                "career_score": 0.0,
                                "watch_score": 0.0,
                                "hit_count": 1,
                                "latest_pubdate": d.get("pubdate") or "",
                                "main_evidence": "EDINET XBRLで従業員数の増加を検出（本文シグナルなしのため単独A判定にはしません）",
                                "main_title": d.get("title") or "EDINET XBRL",
                                "main_url": d.get("document_url") or "",
                                "sources": d.get("xbrl_source") or "irbank_mcp_xbrl",
                                "employee_delta": d.get("employee_delta", 0),
                                "employee_yoy": d.get("employee_yoy", 0),
                            })
                if extra_xbrl_rows:
                    scores = pd.concat([scores, pd.DataFrame(extra_xbrl_rows)], ignore_index=True)
                scores["caution_flags"] = scores["main_evidence"].astype(str).map(has_caution)
                scores["score"] = scores[["direct_score", "edinet_text_score", "xbrl_employee_score", "org_score", "career_score", "watch_score"]].fillna(0).sum(axis=1)
                scores["rank"] = scores["score"].map(rank_from_score)
            diagnostics["スコア対象件数"] = len(scores)
            st.session_state.update({"scores": scores, "evidences": evidences, "last_disclosures": pd.DataFrame(disclosures), "xbrl_facts": pd.DataFrame(xbrl_rows), "diagnostics": diagnostics})
        except Exception as e:
            st.error(f"取得処理でエラーが起きました。設定や通信状況を確認して、少し時間をおいて再実行してください。詳細: {e}")

        if use_jquants_master and jquants_api_key and not st.session_state.get("scores", pd.DataFrame()).empty:
            try:
                master = fetch_jquants_master(jquants_api_key, date_str=jquants_date.strip())
                scores = st.session_state["scores"]
                if not master.empty and "company_code" in master.columns and "jquants_company_name" in master.columns:
                    name_map = master.drop_duplicates("company_code").set_index("company_code")["jquants_company_name"].to_dict()
                    scores["company_name"] = scores.apply(lambda r: r["company_name"] or name_map.get(normalize_code(r["code"]), ""), axis=1)
                    st.session_state["scores"] = scores
            except Exception as e:
                st.warning(f"J-Quants銘柄名補正に失敗しました。詳細: {e}")

    if use_career:
        st.subheader("公式採用ページ")
        career_text = st.text_area("公式採用ページURL（1行に 証券コード,URL）", height=100)
        if st.button("採用ページを確認してスコアに加える", use_container_width=True):
            pairs = parse_career_urls(career_text)
            results = []
            for code, url in pairs[:50]:
                try:
                    results.append(crawl_career_page(code, url))
                except Exception as e:
                    results.append({"code": code, "career_url": url, "career_sales_job_count": 0, "career_score": 0.0, "career_titles": f"取得失敗: {e}"})
                time.sleep(0.2)
            st.session_state["career_results"] = pd.DataFrame(results)
            st.session_state["scores"] = add_career_scores(st.session_state.get("scores", pd.DataFrame()), st.session_state["career_results"])

    scores = st.session_state.get("scores", pd.DataFrame())
    evidences = st.session_state.get("evidences", pd.DataFrame())
    diagnostics = st.session_state.get("diagnostics", diagnostics)
    st.subheader("取得診断")
    st.json(diagnostics)

    previous = pd.DataFrame()
    if uploaded_prev is not None:
        try:
            previous = pd.read_csv(uploaded_prev)
        except Exception as e:
            st.error(f"前回CSVの読み込みに失敗しました。CSV形式を確認してください。詳細: {e}")

    if not scores.empty:
        view_scores = compare_previous(scores, previous) if not previous.empty else scores.copy()
        display_cols = ["score", "rank", "code", "company_name", "direct_score", "edinet_text_score", "xbrl_employee_score", "org_score", "career_score", "watch_score", "main_evidence", "evidence_source", "evidence_date", "evidence_document_type", "evidence_url", "employee_yoy", "employee_delta", "caution_flags"]
        rename_map = {"latest_pubdate": "evidence_date", "main_title": "evidence_document_type", "main_url": "evidence_url", "sources": "evidence_source"}
        view_scores = view_scores.rename(columns=rename_map)
        for c in display_cols:
            if c not in view_scores.columns:
                view_scores[c] = "" if c.startswith("evidence") or c in {"code", "company_name", "rank", "main_evidence"} else 0
        st.dataframe(view_scores[display_cols], use_container_width=True, height=520)
        st.download_button("スコアCSVを保存", data=csv_download_bytes(view_scores[display_cols]), file_name=f"salesman_fueruzo_scores_{now_jst():%Y%m%d_%H%M}.csv", mime="text/csv", use_container_width=True)
    else:
        st.info("まだスコアがありません。まず「取得して判定する」を押してください。")

    if not evidences.empty:
        st.subheader("根拠一覧")
        st.dataframe(evidences, use_container_width=True, height=320)
        st.download_button("根拠CSVを保存", data=csv_download_bytes(evidences), file_name=f"salesman_fueruzo_evidences_{now_jst():%Y%m%d_%H%M}.csv", mime="text/csv", use_container_width=True)
    xbrl_facts = st.session_state.get("xbrl_facts", pd.DataFrame())
    if not xbrl_facts.empty:
        st.subheader("EDINET XBRL facts")
        st.dataframe(xbrl_facts, use_container_width=True, height=260)

    with st.expander("Secrets設定チェック", expanded=False):
        st.write({
            "IRBANK_MCP_URL": "設定済み" if bool(irbank_config.url) else "未設定",
            "IRBANK_MCP_AUTH_TYPE": irbank_config.auth_type or "none",
            "IRBANK_MCP_TOKEN": "設定済み" if bool(irbank_config.token) else "未設定",
            "IRBANK_MCP_TRANSPORT": irbank_config.transport or "http",
            "IRBANK_TOOL_DISCLOSURES": selected_tool_disclosures or "未設定",
            "IRBANK_TOOL_EDINET_DOCS": selected_tool_edinet_docs or "未設定",
            "IRBANK_TOOL_EDINET_TEXT": selected_tool_edinet_text or "未設定",
            "IRBANK_TOOL_EDINET_XBRL": selected_tool_edinet_xbrl or "未設定",
            "EDINET_API_KEY": "設定済み" if bool(edinet_api_key) else "未設定",
            "JQUANTS_API_KEY": "設定済み" if bool(jquants_api_key) else "未設定",
        })


if __name__ == "__main__":
    main()
