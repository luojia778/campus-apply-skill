"""Deterministic, network-free walkthrough of the built-in synthetic queue."""
from html import escape
import os

import ledger as store

STYLE = """
*{box-sizing:border-box}
:root {--ink:#163537;--teal:#007c6b;--sub:#506964;--line:#dce4df}
body{margin:0;background:#f4f6f2;color:var(--ink);font:16px/1.65 system-ui,"Microsoft YaHei",sans-serif}
main{margin:auto;max-width:1150px;padding:26px clamp(16px,4vw,48px) 42px}
header,.brand,footer,.title,.stats,.metric,summary,.row{display:flex;align-items:center;justify-content:space-between;gap:12px}
header{padding-bottom:22px;border-bottom:1px solid var(--line)}
.brand{font-weight:760;font-size:21px;letter-spacing:-.6px}
svg{width:34px;height:34px}
small,footer,dt{font-size:13px;color:var(--sub)}
small{font-weight:500;letter-spacing:.02em}
.pill{font-size:13px;color:#075d50;background:#d8f1e6;padding:5px 13px;border-radius:60px;white-space:nowrap}
.pill:before{content:"";display:inline-block;width:7px;height:7px;background:#118a74;border-radius:50%;margin-right:8px}
.title{margin:30px 0 23px}
h1,h2,p,h3,dl,dd{margin:0}
h1{font-size:clamp(26px,3vw,36px);letter-spacing:-.04em;line-height:1.4}
p{color:var(--sub);margin-top:6px;font-size:15px}
.stats{padding:19px 0;background:#143d3b;color:white;border-radius:16px;gap:0}
.metric{justify-content:start;padding:0 3%;flex:1;border-left:1px solid #456863}
.metric:first-child{border:0}
.metric strong{font-size:32px;line-height:1.45;font-variant-numeric:tabular-nums;font-weight:550}
.metric span{font-size:14px;color:#d4e6de}
.metric:nth-child(2) strong{color:#92edcc}
.metric:nth-child(3) strong{color:#ffe3a6}
.work{display:grid;grid-template-columns:36% 1fr;align-items:start;gap:22px;margin:30px 0}
section{min-width:0}
h2{font-size:17px;margin-bottom:13px}
button{width:100%;border:1px solid var(--line);padding:18px;border-radius:14px;margin:0 0 12px;
font:inherit;color:inherit;text-align:left;background:white;cursor:pointer}
button:hover{border-color:var(--teal)}
button:focus-visible,summary:focus-visible{outline:3px solid #008477;outline-offset:3px}
button[aria-pressed=true]{background:#e8f6ef;border-color:var(--teal);box-shadow:inset 0 0 0 1px var(--teal)}
button b{font-size:17px}
button small{display:block;margin-top:7px}
em{font-style:normal;font-size:12px;padding:3px 9px;font-weight:650;border-radius:6px;white-space:nowrap}
.simulated{color:#075d50;background:#cef0df}
.review{color:#865409;background:#fff0cc}
.rejected{color:#734638;background:#f9e6dd}
article{padding:24px;background:white;border:1px solid var(--line);border-radius:16px}
h3{font-size:22px;letter-spacing:-.02em}
h4{font-size:14px;font-weight:700;margin:18px 0 3px}
.note{background:#f4f7f5;padding:14px 17px;border-radius:10px;font-size:14px;margin:16px 0}
details{margin-top:18px;border-top:1px solid var(--line);padding-top:12px}
summary{color:var(--teal);font-size:15px;font-weight:650;list-style:none;cursor:pointer}
summary:after{content:"＋";font-size:19px}
details[open] summary:after{content:"−"}
dl{display:grid;grid-template-columns:82px 1fr;gap:9px;margin-top:16px}
dd{font-size:14px;white-space:pre-line;overflow-wrap:anywhere}
footer{border-top:1px solid var(--line);padding-top:18px}
@media(max-width:720px){
 .work{grid-template-columns:1fr;gap:12px;margin:22px auto}
 .brand small{display:none}
 header{padding-bottom:16px}
 .title{margin:23px 0 18px}
 .stats{padding:14px 0}
 .metric{flex-direction:column;gap:0;padding:0 4px}
 .metric span{font-size:12px}
 .metric strong{font-size:25px}
 button{padding:10px 15px;margin-bottom:8px}
 button small{margin-top:3px}
 article{padding:17px}
 footer{align-items:start;flex-direction:column}
 .brand{font-size:18px;gap:7px}
}
@media(max-width:370px){.pill{font-size:11px;padding:5px 9px}svg{width:26px}}
@media print{article[hidden]{display:block}button{display:none}.work{display:block}}
"""
STYLE += """
.lookup{margin-top:22px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.lookup label{font-weight:bold}
.lookup input{font:inherit;color:var(--ink);padding:8px 12px;background:white;border:1px solid #95b6aa;
 border-radius:10px;flex:1 1 275px;min-width:0}
.lookup input:focus{outline:2px solid var(--teal)}
#reply{margin:6px 0;color:var(--teal);font-size:14px;overflow-wrap:anywhere}
"""
SCRIPT = """
const buttons = document.querySelectorAll('button');
const panels = document.querySelectorAll('article');
function select(index) {
  buttons.forEach((b, n) => b.setAttribute('aria-pressed', String(n === index)));
  panels.forEach((p, n) => p.hidden = n !== index);
}
buttons.forEach((b, n) => b.addEventListener('click', () => select(n)));
select(0);
const lookup = document.querySelector('#lookup');
const reply = document.querySelector('#reply');
const shortcuts = [
  [/待核|待办|不确定/, '.review'],
  [/拒绝|不符合|筛除|硕士/, '.rejected'],
  [/表单|预演|填写|匹配/, '.simulated']
];
lookup.addEventListener('input', () => {
  const text = lookup.value.trim();
  const rule = shortcuts.find(([pattern]) => pattern.test(text));
  const title = Array.from(buttons).findIndex(b => text.includes(b.querySelector('b').textContent));
  const i = title >= 0 ? title : rule ? Array.from(buttons).findIndex(b => b.querySelector(rule[1])) : -1;
  if (i < 0) {
    reply.textContent = text ? '仅能查找下方示例。试试“哪些待核实”或“查看预填表单”。' : '';
    return;
  }
  select(i);
  const details = panels[i].querySelector('details');
  if (details) details.open = /填写|表单/.test(text);
  reply.textContent = buttons[i].querySelector('b').textContent + ' · ' +
    panels[i].querySelector('.note').textContent;
});
"""
TIPS = {
    "simulated": ("已预演", "本科、专业、届别和英语四级均满足。六级是优先项，保留资料中已确认的四级。",
                  "已按岗位描述优先排列数据分析项目。展开表单，检查填写内容和证书。"),
    "review": ("待核实", "职位摘要缺少完整的硬性条件，暂时无法判断资格。",
               "请核对企业官网的岗位详情、有效期和专业要求。未核实前不会填写。"),
    "rejected": ("已筛除", "最低学历要求为硕士，示例资料为本科。",
                 "本岗已跳过。队列会继续处理下一条，学历信息保持原样。"),
}


def render(result):
    if not (result["temporary"] and result["dry_run"] and len(result["queue"]) == 3
            and result["example"]["account"] == "demo@example.invalid"
            and not result["summary"]["applications"]):
        raise ValueError("仅供内置虚构演示使用")
    jobs = store.read(store.ASSETS/"jobs.json")
    queue = sorted(result["queue"], key=lambda row: row["job_id"])
    counters = result["summary"]["queue"]
    metrics = "".join(f'<div class="metric"><strong>{n}</strong><span>{label}</span></div>'
                      for n, label in [(len(queue), "已检查"), (counters["simulated"], "已预演"),
                                       (counters["review"], "待核实"), (counters["rejected"], "已筛除"),
                                       (0, "实际投递")])
    buttons, panels = [], []
    for n, row in enumerate(queue):
        state = row["state"]
        label, reason, tip = TIPS[state]
        title = escape(row["title"])
        badge = f'<em class="{state}">{label}</em>'
        company = escape(row["company"] + " · " + row["city"])
        buttons.append(f"""<button aria-controls="p{n}" aria-pressed="false">
            <span class="row"><b>{title}</b>{badge}</span><small>{company}</small></button>""")
        form = ""
        if state == "simulated":
            fields = result["example"]["values"]
            content = "".join(f"<dt>{escape(k)}</dt><dd>{escape(str(v))}</dd>" for k, v in
                              sorted(fields.items(), key=lambda pair: pair[0] == "个人介绍"))
            form = f"<details><summary>查看预填表单 · {len(fields)} 项</summary><dl>{content}</dl></details>"
        panels.append(f"""<article id="p{n}"><div class="row"><h3>{title}</h3>{badge}</div>
            <small>{company}</small><h4>岗位要求</h4><p>{escape(jobs[n]['jd'])}</p>
            <div class="note">{reason}</div><h4>接下来</h4><p>{tip}</p>{form}</article>""")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Campus Apply · 校招预演</title><style>{STYLE}</style></head>
<body><main><header><div class="brand">
<svg viewBox="0 0 34 34" aria-hidden="true"><rect width="34" height="34" rx="10" fill="#087867"/>
<path d="M6 14L17 8L28 14L17 20Z M10 18V23L17 26L24 23V18 M28 14V21" stroke="#f7faf3" stroke-width="2" stroke-linejoin="round" fill="none"/></svg>
Campus Apply <small>v{store.VERSION}</small></div><span class="pill">离线演示</span></header>
<div class="title"><div><h1>我的校招预演</h1>
<p>虚构资料 · 2027 届 · 计算机科学与技术 · 本科 · 上海</p></div></div>
<div class="stats">{metrics}</div>
<div class="lookup"><label for="lookup">查找示例</label>
<input id="lookup" maxlength="60" autocomplete="off" placeholder="试试“哪些待核实”或“查看预填表单”"></div>
<p id="reply" role="status">本页只按关键词切换示例，不连接模型。请勿输入个人资料。</p>
<div class="work">
<section><h2>选择岗位</h2>{''.join(buttons)}</section>
<section aria-live="polite"><h2>筛选依据与下一步</h2>{''.join(panels)}</section>
</div><footer><span>仅展示内置示例。未登录招聘网站，未保存授权或提交申请。</span>
<span>Campus Apply · AI 校招自动投递助手</span></footer></main>
<script>{SCRIPT}</script></body></html>
"""


def write(path, result):
    html = render(result)
    path = store.private_path(path)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
        out.write(html)
    return str(path)
