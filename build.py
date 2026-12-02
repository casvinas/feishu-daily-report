#!/usr/bin/env python3
"""拉取飞书多维表格数据，生成日报 index.html。

环境变量：
  FEISHU_APP_ID / FEISHU_APP_SECRET  飞书自建应用凭证

用法：
  python build.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

APP_TOKEN = "EAhPbXgP8aMWujsGzZjclNW6nZz"
TRANSIT_TABLE = "tblOHFdaWILofhDC"

# (页面中的仓库名, 多维表格 table_id)
WAREHOUSE_TABLES = [
    ("巴西仓", "tbl4rKRsVs7pAq3M"),
    ("墨西哥仓", "tblmma95m5YzDvjM"),
    ("马来仓", "tblm90BltJeF268D"),
    ("哈萨克仓", "tbluYjxDNk2a3vut"),
    ("泰国云仓", "tblKzaWhybSl9ycG"),
    ("越南云仓", "tblX1n2QPpaQmphq"),
    ("菲律宾云仓", "tblH5Y2K0orOf4H7"),
    ("中国江门仓", "tblyMFD9dq03HQ1k"),
]

BASE_URL = "https://open.feishu.cn/open-apis"
HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "template.html")
OUTPUT = os.path.join(HERE, "index.html")

COUNTRY_MAP = {
    "BR": "巴西", "KAZ": "哈萨克", "MY": "马来", "VN": "越南",
    "TH": "泰国", "PHL": "菲律宾", "PH": "菲律宾",
}


# ---------- 飞书 API ----------

def _request(path, token=None, body=None, method=None):
    url = BASE_URL + path
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method=method or ("POST" if body is not None else "GET"))
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:500]
        raise SystemExit(f"HTTP {e.code} on {path}: {detail}")
    if payload.get("code") != 0:
        raise SystemExit(f"Feishu API error on {path}: code={payload.get('code')} msg={payload.get('msg')}")
    return payload


def get_tenant_token(app_id, app_secret):
    payload = _request("/auth/v3/tenant_access_token/internal",
                       body={"app_id": app_id, "app_secret": app_secret})
    token = payload.get("tenant_access_token")
    if not token:
        raise SystemExit("Failed to obtain tenant_access_token")
    return token


def search_all(token, table_id):
    """分页拉取表内全部记录（每页最多 500 条）。"""
    items, page_token = [], None
    while True:
        path = f"/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records/search?page_size=500"
        if page_token:
            path += "&page_token=" + page_token
        payload = _request(path, token=token, body={})
        data = payload.get("data") or {}
        items.extend(data.get("items") or [])
        if not data.get("has_more") or not data.get("page_token"):
            break
        page_token = data["page_token"]
    return items


# ---------- 字段解析（兼容多种返回形态） ----------

def as_text(v):
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        parts = []
        for it in v:
            if isinstance(it, dict):
                parts.append(it.get("text") or it.get("name") or "")
            else:
                parts.append(str(it))
        return "".join(parts)
    if isinstance(v, dict):
        # 公式文本字段可能是 {"type":1,"value":[{"text":"异常"}]} 或 {"type":1,"value":"异常"}
        if "value" in v:
            return as_text(v["value"])
        return v.get("text") or v.get("name") or ""
    return str(v)


def as_number(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, list):
        return as_number(v[0]) if v else None
    if isinstance(v, dict):
        if "value" in v:
            return as_number(v["value"])
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def as_ms(v):
    n = as_number(v)
    return int(n) if n else 0


def pick(fields, *names):
    for n in names:
        if n in fields and fields[n] is not None:
            return fields[n]
    return None


def norm_country(country, project):
    c = as_text(country).strip()
    if c in COUNTRY_MAP:
        return COUNTRY_MAP[c]
    if c.startswith("墨西哥"):
        return "墨西哥"
    if c:
        return c
    return as_text(project).strip()


# ---------- 数据转换 ----------

def build_transit(token):
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    rows = []
    for item in search_all(token, TRANSIT_TABLE):
        f = item.get("fields") or {}
        load_ms = as_ms(pick(f, "装柜时间"))
        eta_raw = pick(f, "预计派仓时间")
        eta_ms = as_ms(eta_raw) if not isinstance(eta_raw, str) else 0
        over_raw = as_number(pick(f, "超出日期"))
        if not load_ms:
            over = 9999                      # 未装柜
        elif over_raw is not None:
            over = int(over_raw)
        elif eta_ms:
            over = int((now_ms - eta_ms) / 86400000)
        else:
            over = 9999
        abnormal = as_text(pick(f, "是否正常")).strip() == "异常"
        rows.append([
            as_text(pick(f, "批次")).strip(),
            as_text(pick(f, "项目")).strip(),
            norm_country(pick(f, "国家"), pick(f, "项目")),
            as_text(pick(f, "运输方式")).strip(),
            as_text(pick(f, "物流商")).strip(),
            int(as_number(pick(f, "箱数")) or 0),
            as_number(pick(f, "体积")),
            as_number(pick(f, "货值")),
            load_ms,
            eta_ms,
            over,
            abnormal,
            as_text(pick(f, "特殊备注")).strip(),
        ])
    rows.sort(key=lambda r: (not r[11], -r[10] if r[10] != 9999 else -1e9))
    return rows


def build_warehouses(token):
    warehouses = []
    for name, table_id in WAREHOUSE_TABLES:
        rows = []
        for item in search_all(token, table_id):
            f = item.get("fields") or {}
            project = as_text(pick(f, "项目")).strip()
            if not project or project == "#N/A":
                continue
            qty = as_number(pick(f, "在仓数量", "在墨西哥仓数量", "在马来仓数量", "在中国仓数量"))
            vol = as_number(pick(f, "在仓体积M3", "在墨西哥仓体积", "在马来仓体积M3", "在中国仓体积"))
            sv = as_number(pick(f, "在仓货值", "在墨西哥仓货值", "在马来仓货值", "在中国仓货值"))
            tv = as_number(pick(f, "在途货值", "未发货货值"))
            daily = as_number(pick(f, "7日日均消耗体积"))
            turn = as_number(pick(f, "周转天数", "周转天数1", "周转天数-体积", "周转天数-件数"))
            if not any([qty, vol, sv, tv]):
                continue                      # 跳过全零行
            rows.append({
                "p": project,
                "qty": int(qty or 0),
                "vol": round(vol or 0, 2),
                "sv": round(sv or 0, 2),
                "tv": round(tv or 0, 2),
                "daily": daily,
                "turn": int(turn) if turn is not None else None,
            })
        warehouses.append({"name": name, "rows": rows})
    return warehouses


# ---------- 模板注入 ----------

def render(transit, warehouses):
    """把数据注入模板。

    模板中已有 `const TRANSIT = [` 外层括号，因此这里只注入
    逗号分隔的行/对象元素，不能再包一层完整的 [...]，
    否则会变成双层数组，页面把整行数据当成一个值。
    """
    with open(TEMPLATE, "r", encoding="utf-8") as fh:
        html = fh.read()

    transit_js = ",\n".join(
        json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in transit)
    wh_js = ",\n".join(
        json.dumps(w, ensure_ascii=False, separators=(",", ":")) for w in warehouses)

    html, n1 = re.subn(
        r"// @DATA:TRANSIT\n.*?// @DATA:TRANSIT_END",
        "// @DATA:TRANSIT\n" + transit_js + "\n// @DATA:TRANSIT_END",
        html, count=1, flags=re.S)
    html, n2 = re.subn(
        r"// @DATA:WAREHOUSES\n.*?// @DATA:WAREHOUSES_END",
        "// @DATA:WAREHOUSES\n" + wh_js + "\n// @DATA:WAREHOUSES_END",
        html, count=1, flags=re.S)
    if n1 != 1 or n2 != 1:
        raise SystemExit(f"Template markers not found (transit={n1}, warehouses={n2})")

    with open(OUTPUT, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(html)


def main():
    app_id = os.environ.get("FEISHU_APP_ID")
    app_secret = os.environ.get("FEISHU_APP_SECRET")
    if not app_id or not app_secret:
        raise SystemExit("Missing FEISHU_APP_ID / FEISHU_APP_SECRET environment variables")

    token = get_tenant_token(app_id, app_secret)
    transit = build_transit(token)
    warehouses = build_warehouses(token)
    render(transit, warehouses)

    abnormal = sum(1 for r in transit if r[11])
    wh_total = sum(len(w["rows"]) for w in warehouses)
    bj = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    print(f"[{bj} CST] Generated {OUTPUT}")
    print(f"  transit batches: {len(transit)} (abnormal: {abnormal})")
    print(f"  warehouses: {len(warehouses)}, category rows: {wh_total}")


if __name__ == "__main__":
    main()
