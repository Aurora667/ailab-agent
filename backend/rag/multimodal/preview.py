"""Static, local inspection UI for the parser manifest and visual evidence."""

from html import escape
from pathlib import Path
import re


LABELS = {"text": "文字", "figure": "图片", "table": "表格", "formula": "公式"}


def h(value):
    return escape(re.sub(r"[\x00-\x08\x0b-\x1f]", "�", str(value or "")), quote=True)


def render_table(rows):
    if not rows:
        return ""
    return '<div class="table-scroll"><table>' + "".join(
        '<tr>' + ''.join(f'<td>{h(cell)}</td>' for cell in row) + '</tr>' for row in rows
    ) + '</table></div>'


def render_chunk(chunk, ordinal, embedding=None):
    kind = chunk["kind"]
    label = chunk.get("label") or LABELS[kind]
    page = chunk["page"]
    box = ", ".join(str(point) for point in chunk["bbox"])
    parts = [f'<article id="{h(chunk["chunk_id"])}" data-kind="{kind}" data-page="{page}">',
             f'<div class="card-header"><span class="number">{ordinal:02d}</span><span class="badge {kind}">{LABELS[kind]}</span><h2>{h(label)}</h2><a class="page-link" href="pages/page-{page:03d}.png" target="_blank">第 {page} 页 ↗</a></div>',
             f'<p class="meta">{h(chunk["section"])} · bbox [{h(box)}]</p>']
    if chunk.get("caption"):
        parts.append(f'<p class="caption">{h(chunk["caption"])}</p>')
    if chunk.get("asset"):
        asset = h(chunk["asset"])
        parts.append(f'<a class="asset" href="{asset}" target="_blank"><img src="{asset}" alt="{h(label)} 原文裁剪图" loading="lazy"></a>')
    if kind == "table":
        parts.append('<h3>提取的原始单元格</h3>' + render_table(chunk.get("rows", [])))
        if chunk.get("raw_html"):
            parts.append(f'<details><summary>MinerU 表格 HTML（含合并单元格）</summary><pre class="raw">{h(chunk["raw_html"])}</pre></details>')
    elif chunk.get("text") and kind != "figure":
        heading = "正文" if kind == "text" else "公式 LaTeX / 提取文本"
        parts.append(f'<h3>{heading}</h3><div class="text-content">{h(chunk["text"])}</div>')
    if chunk.get("context"):
        parts.append(f'<details><summary>相邻正文（检索上下文）</summary><div class="raw">{h(chunk["context"])}</div></details>')
    if chunk.get("raw_text"):
        parts.append(f'<details><summary>原始文本提取</summary><pre class="raw">{h(chunk["raw_text"])}</pre></details>')
    for warning in chunk.get("warnings", []):
        parts.append(f'<div class="warning">{h(warning)}</div>')
    route = "图文融合" if (embedding and embedding.get("space") == "multimodal" and chunk.get("asset")) or chunk.get("embedding_route") == "multimodal" else "文本输入"
    info = f' · {h(embedding["model"])} · {embedding["dimension"]} 维' if embedding else ""
    parts.append(f'<div class="chunk-id">{h(chunk["chunk_id"])} · {route}{info}</div></article>')
    return "".join(parts)


def write_preview(manifest: dict, output: Path, embedding_result: dict | None = None):
    counts = manifest["counts"]
    chunks = manifest["chunks"]
    filters = '<button class="active" data-filter="all">全部 <b>' + str(len(chunks)) + '</b></button>' + "".join(
        f'<button data-filter="{kind}">{label} <b>{counts.get(kind, 0)}</b></button>' for kind, label in LABELS.items()
    )
    options = '<option value="all">所有页面</option>' + "".join(f'<option value="{p["page"]}">第 {p["page"]} 页</option>' for p in manifest["pages"])
    embeddings = {item["chunk_id"]: item for item in embedding_result["embeddings"]} if embedding_result else {}
    cards = "".join(render_chunk(chunk, i, embeddings.get(chunk["chunk_id"])) for i, chunk in enumerate(chunks, 1))
    warnings = "".join(f'<p>第 {p["page"]} 页：{h(w)}</p>' for p in manifest["pages"] for w in p.get("warnings", []))
    diagnostics = f'<details class="diagnostic"><summary>页面解析提示</summary>{warnings}</details>' if warnings else ""
    html = f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>PDF Chunk 预览</title>
<style>
:root{{--ink:#172436;--muted:#667487;--line:#e5eaf0;--bg:#f5f7fa}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:15px/1.65 Inter,"Microsoft YaHei UI",system-ui,sans-serif}}header{{background:white;border-bottom:1px solid var(--line)}}.wrap{{width:min(1100px,calc(100% - 40px));margin:auto}}.head{{padding:32px 0 20px}}h1{{font-size:27px;line-height:1.3;margin:0 0 8px;font-weight:650}}.source{{color:var(--muted);font-size:13px}}.toolbar{{position:sticky;top:0;z-index:1;background:var(--bg);padding:16px 0 12px;display:flex;flex-wrap:wrap;gap:10px;align-items:center}}.filters{{display:flex;flex-wrap:wrap;gap:6px}}button,select,input{{font:inherit;border:1px solid #d7dee7;border-radius:7px;background:white;color:#42526a;padding:7px 13px}}button{{cursor:pointer}}button.active{{background:#162c43;color:white;border-color:#162c43}}button b{{font-size:12px;margin-left:3px}}input{{flex:1;min-width:160px}}a{{color:#2567a4;text-decoration:none}}a:hover{{text-decoration:underline}}.result{{font-size:13px;color:var(--muted);margin:0 0 10px}}article{{background:white;border:1px solid var(--line);border-radius:10px;padding:20px 24px;margin-bottom:12px;min-width:0}}.card-header{{display:flex;align-items:center;gap:10px}}.number{{color:#9aa7b5;font-size:12px;font-variant-numeric:tabular-nums}}.badge{{font-size:12px;font-weight:650;padding:3px 9px;border-radius:5px;white-space:nowrap}}.badge.text{{background:#e9f0f9;color:#315d95}}.badge.figure{{background:#e5f3ef;color:#21735e}}.badge.table{{background:#fff0d8;color:#98611a}}.badge.formula{{background:#efe7fa;color:#7653a8}}h2{{font-size:16px;line-height:1.4;margin:0;flex:1}}.page-link{{font-size:13px;white-space:nowrap}}.meta,.chunk-id{{font:12px/1.5 ui-monospace,Consolas,monospace;color:#8190a1;overflow-wrap:anywhere}}.meta{{margin:8px 0 12px}}.chunk-id{{margin-top:12px}}.caption{{font-weight:550;margin:9px 0}}.asset{{display:block;width:fit-content;max-width:100%;margin:8px 0 14px;border:1px solid var(--line);background:white;border-radius:6px;padding:8px}}.asset img{{display:block;max-width:100%;max-height:570px;object-fit:contain}}h3{{font-size:12px;letter-spacing:.03em;color:var(--muted);margin:12px 0 5px}}.text-content{{white-space:pre-wrap;overflow-wrap:anywhere}}details{{margin-top:9px}}summary{{color:#526781;cursor:pointer;font-size:13px}}.raw{{background:#f6f8fa;padding:12px;border-radius:6px;font:12px/1.6 ui-monospace,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;max-height:380px;overflow:auto}}.warning{{margin-top:9px;background:#fff8e9;border-radius:5px;font-size:12px;padding:7px 10px;color:#916415}}.table-scroll{{overflow-x:auto}}table{{border-collapse:collapse;min-width:60%;font-size:13px}}td{{border:1px solid #dfe6ec;padding:7px 10px;white-space:pre-line;vertical-align:top}}tr:nth-child(1){{background:#f1f5f8;font-weight:600}}.diagnostic{{padding:10px;background:white;border-radius:6px;margin-bottom:15px}}[hidden]{{display:none!important}}@media(max-width:600px){{.wrap{{width:calc(100% - 20px)}}article{{padding:14px}}.head{{padding:20px 0}}h1{{font-size:21px}}}}
</style></head><body><header><div class="wrap head"><h1>PDF Chunk 预览</h1><div>{h(manifest['title'])}</div><div class="source">{h(manifest['source_file'])} · {len(manifest['pages'])} 页 · {len(chunks)} 个 Chunk · <a href="chunks.json" target="_blank">完整 JSON</a></div></div></header><main class="wrap"><div class="toolbar"><div class="filters">{filters}</div><select id="page" aria-label="筛选页码">{options}</select><input id="search" placeholder="查找内容、图表或公式编号" aria-label="搜索 Chunk"></div><p class="result" id="result"></p>{diagnostics}{cards}</main>
<script>const cards=[...document.querySelectorAll('article')];let type='all';const page=document.querySelector('#page'),search=document.querySelector('#search');function update(){{let n=0;const q=search.value.trim().toLowerCase();for(const c of cards){{const show=(type==='all'||c.dataset.kind===type)&&(page.value==='all'||c.dataset.page===page.value)&&(!q||c.textContent.toLowerCase().includes(q));c.hidden=!show;if(show)n++;}}document.querySelector('#result').textContent='显示 '+n+' / '+cards.length+' 个 Chunk';}}for(const b of document.querySelectorAll('[data-filter]')){{b.addEventListener('click',()=>{{type=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.classList.toggle('active',x===b));update();}})}}page.addEventListener('change',update);search.addEventListener('input',update);update();</script></body></html>'''
    path = output / "index.html"
    path.write_text(html, encoding="utf-8")
    return path
