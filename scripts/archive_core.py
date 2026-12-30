#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""钉钉审批归档 · 纯函数核心（通用、无网络、无第三方依赖）。

不绑定任何审批类型：模板差异（字段名、日期字段、目录布局、命名模板、台账节）
全部由 profile 字典描述（见 config.example.json / references/profiles.md）。

1. fix_attachment_name      附件原名 → 两位编号前缀（可关闭）
2. build_approval_link      审批协议链接（PC 客户端可点）
3. normalize_date / pick_date / render_template / form_fields  表单取值与命名模板
4. count_ledger / apply_ledger  台账「待归档节 → 已归档节」批量移动（幂等、fail-closed）
5. verify_folder            本地与云端逐文件核对（文件名 + 字节数）
"""
from __future__ import annotations

import datetime
import json
import os
import re
from urllib.parse import quote

SECTION_KEYS = '一二三四五六七'
ATTACH_PREFIX_RE = re.compile(r'^(\d+)\s*[、.．]\s*(.*)$')
_HEADING_RE = re.compile(r'^##\s*([%s])、' % SECTION_KEYS)
_SEP_ROW_RE = re.compile(r'^\|\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)+\|\s*$')
_HEADER_ROW_RE = re.compile(r'^\|\s*姓名\s*\|')
_STAT_ROW_RE = r'^(\|\s*%s\s*\|[^|\n]*\|\s*)(\d+)(\s*\|)'
_TITLE_COUNT_RE = r'^(##\s*%s、[^\n]*?)（(\d+)\s*人）'
_PLACEHOLDER_RE = re.compile(r'\{(\w+)\}')

DEFAULT_ROW_TEMPLATE = '| {name} | {post} | {date} | COMPLETED | ✅ 云端已归档 | {pid} | 是 |'


# ---------------------------------------------------------------- 附件命名
def fix_attachment_name(orig, renumber=True):
    """把附件原名规范为两位编号前缀（renumber=False 时原样返回）。

    '1、身份证-张三.pdf'  -> '01.身份证-张三.pdf'
    '1.身份证-张三.pdf'   -> '01.身份证-张三.pdf'
    '10、个人简历-李四.pdf' -> '10.个人简历-李四.pdf'（沿用原序号，不重排）
    '3.CAD四级绘图证.pdf' -> '03.CAD四级绘图证.pdf'
    '12.个人简历-示例..pdf' -> '12.个人简历-示例..pdf'（原名双点保留）
    """
    if not renumber:
        return orig
    m = ATTACH_PREFIX_RE.match((orig or '').strip())
    if m:
        return '%02d.%s' % (int(m.group(1)), m.group(2))
    return orig


# ---------------------------------------------------------------- 协议链接
PC_URL_TEMPLATE = (
    'https://aflow.dingtalk.com/dingtalk/pc/query/pchomepage.htm'
    '?corpid={corpid}&dd_share=false&showmenu=false&dd_progress=false'
    '&back=native&procInstId={pid}&taskId=&swfrom=oa&dinghash=approval'
    '&dtaction=os#/approval'
)


def build_pc_url(corpid, proc_inst_id):
    return PC_URL_TEMPLATE.format(corpid=corpid, pid=proc_inst_id)


def build_approval_link(corpid, proc_inst_id):
    """生成协议链接（纯文本发送，不要用 Markdown [text](url) 包裹）。"""
    return ('dingtalk://dingtalkclient/action/open_platform_link?pcLink='
            + quote(build_pc_url(corpid, proc_inst_id), safe=''))


# ---------------------------------------------------------------- 表单与命名
def form_fields(result):
    """审批 detail 的 result → {表单字段名: 值}。"""
    out = {}
    for f in (result or {}).get('formValueVOS') or []:
        out[f.get('name')] = f.get('value', '')
    return out


def parse_attachments(raw):
    """附件字段值（JSON 字符串或 list）→ list。"""
    if raw is None or raw == '':
        return []
    if isinstance(raw, list):
        return raw
    try:
        v = json.loads(raw)
    except Exception:  # noqa: BLE001
        return []
    return v if isinstance(v, list) else []


def normalize_date(value):
    """规范成 'YYYY-MM-DD'；解析不了返回 ''。

    支持：'2026-2-1'、'2026/2/1'、'2026.2.1'、'2026年2月1日'、'20260201'、毫秒时间戳。
    """
    if value is None or value == '':
        return ''
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            ts = value / 1000.0 if value > 1e11 else float(value)
            return datetime.datetime.fromtimestamp(ts).strftime('%Y-%m-%d')
        except Exception:  # noqa: BLE001
            return ''
    s = str(value).strip()
    m = re.match(r'^(\d{4})\s*[-/.年]\s*(\d{1,2})\s*[-/.月]\s*(\d{1,2})', s)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime('%Y-%m-%d')
        except ValueError:
            return ''
    m = re.match(r'^(\d{4})(\d{2})(\d{2})$', s)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime('%Y-%m-%d')
        except ValueError:
            return ''
    return ''


def pick_date(form, date_fields):
    """按 date_fields 顺序取第一个能解析的日期字段；都取不到返回 ''。"""
    for name in date_fields or []:
        d = normalize_date((form or {}).get(name))
        if d:
            return d
    return ''


def render_template(tpl, ctx):
    """把 '{name}' 这类占位符替换为 ctx 里的值；缺的占位符替换为空串。"""
    def rep(m):
        v = (ctx or {}).get(m.group(1), '')
        return '' if v is None else str(v)
    return _PLACEHOLDER_RE.sub(rep, tpl or '')


# ---------------------------------------------------------------- 台账解析
def _is_sep_row(line):
    return bool(_SEP_ROW_RE.match(line.strip()))


def _is_table_row(line):
    s = line.strip()
    return s.startswith('|') and s.endswith('|')


def _is_data_row(line):
    return _is_table_row(line) and not _is_sep_row(line) and not _HEADER_ROW_RE.match(line)


def _row_cells(line):
    return [c.strip() for c in line.strip().strip('|').split('|')]


def _row_name(line):
    cells = _row_cells(line)
    return cells[0] if cells else ''


def _section_bounds(lines):
    idx = {}
    for i, ln in enumerate(lines):
        m = _HEADING_RE.match(ln)
        if m:
            idx[m.group(1)] = i
    order = sorted(idx.items(), key=lambda kv: kv[1])
    out = {}
    for j, (k, st) in enumerate(order):
        en = order[j + 1][1] if j + 1 < len(order) else len(lines)
        out[k] = (st, en)
    return out


def count_ledger(text):
    """返回 {'sections': {节: 数据行数}, 'stats': {节: 统计表人数}}。"""
    lines = text.split('\n')
    bounds = _section_bounds(lines)
    sections = {}
    for k, (st, en) in bounds.items():
        sections[k] = sum(1 for ln in lines[st:en] if _is_data_row(ln))
    stats = {}
    stat_re = re.compile(r'^\|\s*([%s])\s*\|[^|\n]*\|\s*(\d+)\s*\|' % SECTION_KEYS)
    for ln in lines:
        m = stat_re.match(ln)
        if m and m.group(1) not in stats:
            stats[m.group(1)] = int(m.group(2))
    return {'sections': sections, 'stats': stats}


def render_archived_row(name, post, date, pid, archived_mark='✅ 云端已归档'):
    return '| ' + ' | '.join(str(c).replace('|', '｜').strip()
                             for c in [name, post, date, 'COMPLETED', archived_mark, pid, '是']) + ' |'


def _build_row(entry, row_template):
    ctx = dict(entry)
    if not ctx.get('date') and ctx.get('arrive'):
        ctx['date'] = ctx['arrive']
    ctx['date8'] = str(ctx.get('date', '')).replace('-', '')
    # 主路径同样把字段值里的 | 替换为全角 ｜，防止表格错列（与 render_archived_row 一致）
    for k, v in list(ctx.items()):
        if isinstance(v, str):
            ctx[k] = v.replace('|', '｜')
    return render_template(row_template or DEFAULT_ROW_TEMPLATE, ctx)


def apply_ledger(text, entries, *, done_key='一', pending_key='五', row_template=None, row_builder=None):
    """把 entries 从「pending_key」节移到「done_key」节（默认 五 → 一）。

    - entries: [{name, post, date, pid, ...}]，顺序即新行顺序；
    - 只移动确实还在待归档节的数据行；不在的记入 skipped（幂等）；
    - 同步更新统计表与节标题「（N 人）」；
    - 自检不过（节内行数/统计增量/尾部顺序不符）抛 RuntimeError，不写半成品。
    返回 (new_text, report)。
    """
    if done_key not in SECTION_KEYS or pending_key not in SECTION_KEYS or done_key == pending_key:
        raise ValueError('done_key/pending_key 必须是不同的中文节号（一~七）：%r / %r' % (done_key, pending_key))
    before = count_ledger(text)
    lines = text.split('\n')
    bounds = _section_bounds(lines)
    if done_key not in bounds or pending_key not in bounds:
        raise ValueError('台账缺少「%s」或「%s」节标题，无法更新' % (done_key, pending_key))
    st_d, en_d = bounds[done_key]
    st_p, en_p = bounds[pending_key]
    if not (st_d < en_d <= st_p):
        raise ValueError('台账节顺序异常：已归档节「%s」应在待归档节「%s」之前' % (done_key, pending_key))

    sec_p = lines[st_p:en_p]
    names_p = {_row_name(ln) for ln in sec_p if _is_data_row(ln)}

    moved, skipped, new_rows, seen = [], [], [], set()
    for e in entries:
        nm = e.get('name')
        if not nm or nm in seen:
            continue
        seen.add(nm)
        if nm in names_p:
            moved.append(nm)
            new_rows.append(row_builder(e) if row_builder else _build_row(e, row_template))
        else:
            skipped.append(nm)

    if not moved:
        return text, {
            'moved': [], 'skipped': skipped,
            'stats_before': dict(before['stats']), 'stats_after': dict(before['stats']),
            'counts_before': dict(before['sections']), 'counts_after': dict(before['sections']),
        }

    moved_set = set(moved)
    new_sec_p = [ln for ln in sec_p if not (_is_data_row(ln) and _row_name(ln) in moved_set)]
    sec_d = lines[st_d:en_d]
    data_idx = [i for i, ln in enumerate(sec_d) if _is_data_row(ln)]
    if data_idx:
        anchor = data_idx[-1]
    else:
        sep_idx = [i for i, ln in enumerate(sec_d) if _is_sep_row(ln)]
        anchor = sep_idx[-1] if sep_idx else len(sec_d) - 1
    new_sec_d = sec_d[:anchor + 1] + new_rows + sec_d[anchor + 1:]

    lines2 = lines[:st_d] + new_sec_d + lines[en_d:st_p] + new_sec_p + lines[en_p:]
    text2 = '\n'.join(lines2)

    n = len(moved)
    text2 = re.sub(_STAT_ROW_RE % done_key, lambda m: m.group(1) + str(int(m.group(2)) + n) + m.group(3),
                   text2, count=1, flags=re.M)
    text2 = re.sub(_STAT_ROW_RE % pending_key, lambda m: m.group(1) + str(int(m.group(2)) - n) + m.group(3),
                   text2, count=1, flags=re.M)
    text2 = re.sub(_TITLE_COUNT_RE % done_key, lambda m: m.group(1) + '（%d 人）' % (int(m.group(2)) + n),
                   text2, count=1, flags=re.M)
    text2 = re.sub(_TITLE_COUNT_RE % pending_key, lambda m: m.group(1) + '（%d 人）' % (int(m.group(2)) - n),
                   text2, count=1, flags=re.M)

    after = count_ledger(text2)
    problems = []
    if after['sections'].get(done_key) != before['sections'].get(done_key, 0) + n:
        problems.append('「%s」节行数 %s -> %s，预期 +%d'
                        % (done_key, before['sections'].get(done_key), after['sections'].get(done_key), n))
    if after['sections'].get(pending_key) != before['sections'].get(pending_key, 0) - n:
        problems.append('「%s」节行数 %s -> %s，预期 -%d'
                        % (pending_key, before['sections'].get(pending_key), after['sections'].get(pending_key), n))
    if before['stats'].get(done_key) is not None and after['stats'].get(done_key) != before['stats'][done_key] + n:
        problems.append('统计「%s」未按 +%d 更新' % (done_key, n))
    if before['stats'].get(pending_key) is not None and after['stats'].get(pending_key) != before['stats'][pending_key] - n:
        problems.append('统计「%s」未按 -%d 更新' % (pending_key, n))
    lines_after = text2.split('\n')
    b2 = _section_bounds(lines_after)
    sec_d_after = [ln for ln in lines_after[b2[done_key][0]:b2[done_key][1]] if _is_data_row(ln)]
    tail_names = [_row_name(ln) for ln in sec_d_after[-n:]]
    if tail_names != moved:
        problems.append('「%s」节新增行顺序不符：%s != %s' % (done_key, tail_names, moved))
    if problems:
        raise RuntimeError('台账自检失败：' + '；'.join(problems))

    return text2, {
        'moved': moved, 'skipped': skipped,
        'stats_before': dict(before['stats']), 'stats_after': dict(after['stats']),
        'counts_before': dict(before['sections']), 'counts_after': dict(after['sections']),
    }


# ---------------------------------------------------------------- 文件核对
def verify_folder(local_sizes, cloud_sizes):
    """local_sizes: {文件名: 字节数}；cloud_sizes: {文件名: 字节数或 None}。
    返回问题列表（空列表 = 一致）。"""
    problems = []
    for fn in sorted(local_sizes):
        if fn not in cloud_sizes:
            problems.append({'file': fn, 'problem': 'missing_on_cloud'})
            continue
        c = cloud_sizes[fn]
        if c is not None and int(c) != int(local_sizes[fn]):
            problems.append({'file': fn, 'problem': 'size_mismatch',
                             'local': int(local_sizes[fn]), 'cloud': int(c)})
    for fn in sorted(set(cloud_sizes) - set(local_sizes)):
        problems.append({'file': fn, 'problem': 'extra_on_cloud'})
    return problems


def local_dir_sizes(path):
    return {fn: os.path.getsize(os.path.join(path, fn))
            for fn in sorted(os.listdir(path)) if os.path.isfile(os.path.join(path, fn))}
