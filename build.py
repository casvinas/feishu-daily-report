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

# (项目名, 采购下单表 table_id, 批次字段, 金额字段, 体积字段, 项目细分字段 or None, 采购批次字段)
# 注意：部分字段名内含换行符（如 "批次\n（运输）"、"财务序号\n（采购）"），必须与表内字段完全一致；
# 体积字段各表写法不一（总体积m³ / 总体积m3 / 总体积 m3），按表逐一配置。
# 项目细分字段：字段值含「俏贝丽」时，该项目归为「墨西哥俏贝丽」（与「墨西哥」分列）。
# 采购批次字段：各表取值不同（财务序号CW / 财务序号（采购） / 采购批次 / 财务序号KAZ）。
# 采购表不做字段投影（全量拉取）：入仓时间/下单时间等字段各表不一，投影会漏字段导致取不到值。
PURCHASE_TABLES = [
    ("马来", "tblqqeOkP1KHPXHV", "批次P", "人民币总价", "总体积m³", None, "财务序号CW"),
    ("马来俏贝丽", "tblr7DGojaokfJ3Q", "批次\n（运输）", "总价", "总体积m³", None, "财务序号\n（采购）"),
    ("越南俏贝丽", "tbli0jKvhEAn4QOf", "批次\n（运输）", "总价", "总体积m³", None, "财务序号\n（采购）"),
    ("泰国俏贝丽", "tblQnH6b8NSJicjr", "批次\n（运输）", "总价", "总体积m³", None, "财务序号\n（采购）"),
    ("菲律宾俏贝丽", "tblbcYT2O179ek5c", "批次\n（运输）", "总价", "总体积m³", None, "财务序号\n（采购）"),
    ("菲律宾尔木萄", "tbl223ato0BKTDCw", "发货批次\n/状态", "总金额", "总体积m3", None, "采购批次"),
    ("哈萨克", "tblZUSmBVptF4diV", "批次", "总价", "总体积m3", None, "财务序号KAZ"),
    ("俄罗斯", "tbl3ZM5IsfjuhO8j", "发货批次|状态", "总价", "总体积m3", None, "采购批次"),
    ("墨西哥", "tblvGhFkQcWwiItL", "发货批次/状态", "总金额", "总体积m3", "墨西哥项目", "采购批次"),
    ("智利", "tblCodK0tLXqkRXF", "发货批次/状态", "总金额", "总体积m3", None, "采购批次"),
    ("巴西", "tblD6YDAfTgppb8x", "发货批次 /状态", "总金额", "总体积 m3", None, "采购批次"),
    ("新顺顺", "tbljR7DhSX2Q9juW", "发货批次", "总金额", "总体积m3", None, "采购批次"),
]

# 下单时间候选字段（各表写法不一，全量拉取后按序取第一个存在的）
ORDER_DATE_FIELDS = ("采购日期", "下单日期", "下单时间", "提交采购申请", "时间", "提交审批时间")

BASE_URL = "https://open.feishu.cn/open-apis"
HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "template.html")
OUTPUT = os.path.join(HERE, "index.html")

COUNTRY_MAP = {
    "BR": "巴西", "KAZ": "哈萨克", "MY": "马来", "VN": "越南",
    "TH": "泰国", "PHL": "菲律宾", "PH": "菲律宾",
}


# ---------- 飞书 API ----------

class FeishuError(Exception):
    pass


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
        raise FeishuError(f"HTTP {e.code} on {path}: {detail}")
    if payload.get("code") != 0:
        raise FeishuError(f"Feishu API error on {path}: code={payload.get('code')} msg={payload.get('msg')}")
    return payload


def get_tenant_token(app_id, app_secret):
    payload = _request("/auth/v3/tenant_access_token/internal",
                       body={"app_id": app_id, "app_secret": app_secret})
    token = payload.get("tenant_access_token")
    if not token:
        raise FeishuError("Failed to obtain tenant_access_token")
    return token


def search_all(token, table_id, field_names=None):
    """分页拉取表内全部记录（每页最多 500 条）。"""
    items, page_token = [], None
    body = {"field_names": field_names} if field_names else {}
    while True:
        path = f"/bitable/v1/apps/{APP_TOKEN}/tables/{table_id}/records/search?page_size=500"
        if page_token:
            path += "&page_token=" + page_token
        payload = _request(path, token=token, body=body)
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
        return v if v == v and abs(v) != float("inf") else None   # 拒绝 NaN/Inf
    if isinstance(v, list):
        return as_number(v[0]) if v else None
    if isinstance(v, dict):
        if "value" in v:
            return as_number(v["value"])
        return None
    try:
        f = float(v)
        return f if f == f and abs(f) != float("inf") else None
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


# 各采购表体积字段写法不一（总体积m³ / 总体积m3 / 总体积 m3），按表配置优先，此处兜底
TOTAL_VOL_FIELDS = ("总体积m³", "总体积m3", "总体积 m3", "总体积")
UNIT_VOL_FIELDS = ("单件体积m³", "单件体积m3", "单件体积 m3")
# 入仓/收货时间字段写法不一
ARRIVAL_FIELDS = ("入库时间", "到中国仓时间", "到仓日期", "收货日期/取消日期",
                  "收货日期|取消日期", "到仓日期 (1)", "收货日期")


def record_volume(fields, qty, primary=None):
    names = []
    if primary:
        names.append(primary)
    names.extend(n for n in TOTAL_VOL_FIELDS if n not in names)
    v = as_number(pick(fields, *names))
    if v is None:
        u = as_number(pick(fields, *UNIT_VOL_FIELDS))
        if u is not None:
            v = u * (qty or 0)
    return v or 0


def record_arrival(fields):
    return as_ms(pick(fields, *ARRIVAL_FIELDS))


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


# 批次字段的这些取值统一归入「未发货」组（已下单未发货）：
# 空 = 未填；「未发货」「在中国仓」「未交货」= 尚未发往目的国的状态标注
# （墨西哥采购下单表为单选字段：空=0条、无「未发货」选项；俏贝丽未发货行标「未交货」16条、
#   「在中国仓」201条主要为墨西哥音频等项目）
PENDING_BATCH_VALUES = {"未发货", "在中国仓", "未交货"}


def build_orders(token):
    """拉取 12 张采购下单表，按 (项目, 批次, SKU, 名称) 聚合数量与金额。

    单表失败（如应用未被授权该表）不中断整体构建，只告警。
    返回 [[项目, 批次, SKU, 产品名称, 数量, 金额], ...]
    """
    agg = {}
    failed = []
    for proj, table_id, batch_field, amount_field, vol_field, split_field, pbatch_field in PURCHASE_TABLES:
        try:
            # 全量拉取（不做字段投影）：体积/入仓/下单时间等字段各表不一，投影会漏掉导致取不到值
            items = search_all(token, table_id)
        except FeishuError as e:
            failed.append(proj)
            print(f"  [skip] {proj}: {e}", file=sys.stderr)
            continue
        for item in items:
            f = item.get("fields") or {}
            batch = as_text(f.get(batch_field)).strip()
            if not batch or batch in PENDING_BATCH_VALUES:
                batch = "未发货"        # 空/未发货/在中国仓/未交货 = 已下单未发货，仍需统计
            sku = as_text(f.get("SKU号")).strip()
            name = as_text(f.get("产品名称")).strip()
            if not sku and not name:
                continue
            # 项目细分：如墨西哥表内「墨西哥项目」标注俏贝丽 → 归为墨西哥俏贝丽
            proj_label = proj
            if split_field and "俏贝丽" in as_text(f.get(split_field)):
                proj_label = "墨西哥俏贝丽"
            qty = as_number(f.get("数量")) or 0
            amt = as_number(f.get(amount_field)) or 0
            vol = record_volume(f, qty, vol_field)
            arrive = record_arrival(f)
            order_date = as_ms(pick(f, *ORDER_DATE_FIELDS))
            pbatch = as_text(f.get(pbatch_field)).strip()
            key = (proj_label, batch, sku, name)
            if key in agg:
                e = agg[key]
                e[0] += qty
                e[1] += amt
                e[2] += vol
                e[3] = max(e[3], arrive)
                if order_date and (e[4] == 0 or order_date < e[4]):
                    e[4] = order_date          # 下单时间取最早
                if pbatch and pbatch not in e[5]:
                    e[5].append(pbatch)        # 采购批次去重并列
            else:
                agg[key] = [qty, amt, vol, arrive, order_date, [pbatch] if pbatch else []]
    if failed:
        print(f"WARNING: {len(failed)}/{len(PURCHASE_TABLES)} 张采购表拉取失败: {', '.join(failed)}",
              file=sys.stderr)
        if len(failed) == len(PURCHASE_TABLES):
            print("HINT: 应用无权访问采购下单表 — 请在多维表格「分享 → 文档应用」中为应用勾选全部数据表后重试。",
                  file=sys.stderr)
    rows = [[p, b, s, n, round(q, 2), round(a, 2), round(v, 4), arr, od, "、".join(pbs[:3])]
            for (p, b, s, n), (q, a, v, arr, od, pbs) in agg.items()]
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    return rows


# ---------- 模板注入 ----------

def _sanitize(o):
    """把非有限浮点数（NaN/Inf）换成 None，避免输出无效的 JS 字面量。"""
    if isinstance(o, float) and (o != o or abs(o) == float("inf")):
        return None
    if isinstance(o, list):
        return [_sanitize(x) for x in o]
    if isinstance(o, dict):
        return {k: _sanitize(v) for k, v in o.items()}
    return o


def _json_block(rows):
    r"""把数据行序列化为 JS 数组元素（逗号分隔，不含外层括号）。

    1. `</` 转义为 `<\/`，防止数据中的 `</script>` 提前闭合脚本块；
    2. 自检 JSON 严格可解析（拒绝 NaN），保证注入后不是坏数据。
    """
    rows = _sanitize(rows)
    txt = ",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows)
    txt = txt.replace("</", "<\\/")
    if rows:
        def _reject(name):
            raise ValueError(f"non-finite number: {name}")
        try:
            json.loads("[" + txt + "]", parse_constant=_reject)
        except ValueError as e:
            raise SystemExit(f"Generated block is not valid JSON: {e}")
    return txt


def _inject(html, start_marker, end_marker, payload):
    """在标记之间注入数据。

    必须用字符串切片而不是 re.sub 的替换串：替换串会把 JSON 里的
    `\\n`、`\\t`、`\\uXXXX` 等转义序列还原成真实字符，从而把 JS
    字符串拆断，导致整段脚本解析失败（页面全空）。
    """
    try:
        s = html.index(start_marker) + len(start_marker)
        e = html.index(end_marker, s)
    except ValueError:
        raise SystemExit(f"Template markers not found: {start_marker}")
    return html[:s] + "\n" + payload + "\n" + html[e:]


def render(transit, warehouses, orders):
    """把数据注入模板。

    模板中已有 `const TRANSIT = [` 外层括号，因此这里只注入
    逗号分隔的行/对象元素，不能再包一层完整的 [...]，
    否则会变成双层数组，页面把整行数据当成一个值。
    """
    with open(TEMPLATE, "r", encoding="utf-8") as fh:
        html = fh.read()

    html = _inject(html, "// @DATA:TRANSIT\n", "// @DATA:TRANSIT_END", _json_block(transit))
    html = _inject(html, "// @DATA:WAREHOUSES\n", "// @DATA:WAREHOUSES_END", _json_block(warehouses))
    html = _inject(html, "// @DATA:ORDERS\n", "// @DATA:ORDERS_END", _json_block(orders))

    stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    token = 'const GENERATED_AT = "PENDING";'
    if token not in html:
        raise SystemExit("GENERATED_AT placeholder not found in template")
    html = html.replace(token, f'const GENERATED_AT = "{stamp}";', 1)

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
    orders = build_orders(token)
    render(transit, warehouses, orders)

    abnormal = sum(1 for r in transit if r[11])
    wh_total = sum(len(w["rows"]) for w in warehouses)
    bj = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d %H:%M")
    print(f"[{bj} CST] Generated {OUTPUT}")
    print(f"  transit batches: {len(transit)} (abnormal: {abnormal})")
    print(f"  warehouses: {len(warehouses)}, category rows: {wh_total}")
    print(f"  order SKU rows: {len(orders)}")


if __name__ == "__main__":
    try:
        main()
    except FeishuError as e:
        raise SystemExit(str(e))
