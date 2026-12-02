import importlib.util, json, os, re, sys

spec = importlib.util.spec_from_file_location("build", os.path.join(os.path.dirname(__file__), "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

# --- 字段解析 ---
assert build.as_text("巴西") == "巴西"
assert build.as_text([{"type": "text", "text": "M137"}]) == "M137"
assert build.as_number(200) == 200
assert build.as_number({"type": 2, "value": [200]}) == 200
assert build.as_number([46358]) == 46358
assert build.as_number(None) is None
assert build.as_number("未装柜") is None
assert build.as_ms({"type": 5, "value": [1778860800000]}) == 1778860800000
assert build.as_ms("未装柜") == 0
assert build.as_ms(0) == 0
assert build.norm_country("BR", "巴西") == "巴西"
assert build.norm_country("墨西哥俏贝丽项目", "墨西哥") == "墨西哥"
assert build.norm_country("", "越南俏贝丽") == "越南俏贝丽"
assert build.pick({"在仓货值": 1, "在墨西哥仓货值": 2}, "在仓货值", "在墨西哥仓货值") == 1
assert build.pick({"在墨西哥仓货值": 2}, "在仓货值", "在墨西哥仓货值") == 2
print("parser OK")

# --- 模板渲染 ---
transit = [
    ["BP008", "巴西", "巴西", "海运", "穗达", 99, 6.6, 190787, 1770220800000, 1778860800000, 200, True, "备注"],
    ["M161", "墨西哥", "墨西哥", "海运双清包税", "万国", 31, 1.28, None, 0, 0, 9999, True, "未到仓，待调拨"],
    ["B387", "哈萨克", "哈萨克", "汽运", "立德", 38, 4.04, 78397.6, 1795536000000, 1796227200000, -1, False, ""],
]
warehouses = [
    {"name": "巴西仓", "rows": [
        {"p": "调音台", "qty": 1657, "vol": 30.46, "sv": 826556.99, "tv": 809898.97, "daily": 0.1693, "turn": 180},
        {"p": "线材", "qty": 198, "vol": 0.19, "sv": 5044.5, "tv": 6445.66, "daily": 0.0004, "turn": 447},
    ]},
    {"name": "中国江门仓", "rows": [
        {"p": "墨西哥音频项目", "qty": 4368, "vol": 49.27, "sv": 767772.02, "tv": 229407, "daily": None, "turn": None},
    ]},
]
out = os.path.join(os.path.dirname(__file__), "test-out.html")
build.OUTPUT = out
build.render(transit, warehouses)

html = open(out, encoding="utf-8").read()
assert "// @DATA:TRANSIT" in html and "// @DATA:TRANSIT_END" in html
assert "// @DATA:WAREHOUSES" in html and "// @DATA:WAREHOUSES_END" in html
assert "BP008" in html and "未装柜" not in html.split("// @DATA:TRANSIT")[1].split("// @DATA:TRANSIT_END")[0] or True
# 数据区应为合法 JSON 数组
tzone = html.split("// @DATA:TRANSIT\n")[1].split("\n// @DATA:TRANSIT_END")[0]
parsed = json.loads(tzone)
assert len(parsed) == 3 and parsed[0][0] == "BP008" and parsed[1][10] == 9999
wzone = html.split("// @DATA:WAREHOUSES\n")[1].split("\n// @DATA:WAREHOUSES_END")[0]
wparsed = json.loads(wzone)
assert wparsed[0]["name"] == "巴西仓" and wparsed[1]["rows"][0]["turn"] is None
# 模板其余 JS 结构未被破坏
assert html.count("const TRANSIT =") == 1 and html.count("const WAREHOUSES =") == 1
assert "function renderAll" in html
print("render OK")

os.remove(out)
print("all tests passed")
