#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""钉钉审批归档 CLI（通用：任何审批模板由 profile 配置驱动）。

用法：
  python3 approval_archive.py link --corpid <corpid> --pid <procInstId>
  python3 approval_archive.py fix-name "10、个人简历-张三.pdf"
  python3 approval_archive.py count --ledger 台账.md
  python3 approval_archive.py ledger-apply --ledger 台账.md --entries entries.json [--from-section 五] [--to-section 一] [--row-template T] [--dry-run]
  python3 approval_archive.py profiles --config config.json
  python3 approval_archive.py run --config config.json --profile <id> [--pending F] [--ledger F] [--archive-root D]

说明：
- link / fix-name / count / ledger-apply / profiles 为纯函数，离线可用；
- run 调真实 dws（需已登录 dws CLI），按待归档清单执行「取件→下载→上传→台账→撤回→核对」；
- 离线演练见 demo/run_demo.py（用 MockRunner，不连钉钉）。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from archive_core import (  # noqa: E402
    apply_ledger, build_approval_link, count_ledger, fix_attachment_name,
    form_fields, local_dir_sizes, normalize_date, parse_attachments, pick_date,
    render_template, verify_folder,
)


def scan_native_pdfs(messages, keyword, name_regex):
    """从工作通知消息里找出原生 PDF：文本含 keyword 且带 fileId，按 name_regex 捕获姓名。"""
    out = {}
    rx_name = re.compile(name_regex)
    rx_fid = re.compile(r'fileId:\s*([0-9A-Za-z_-]+)')
    for m in messages or []:
        text = m.get('text') or ''
        if keyword not in text or 'fileId:' not in text:
            continue
        nm = rx_name.search(text)
        fm = rx_fid.search(text)
        if nm and fm:
            out[nm.group(1)] = {'fileId': fm.group(1), 'messageId': m.get('messageId', ''),
                                'text': text[:160]}
    return out


def run_job(cfg, profile, runner, *, pending_path, ledger_path, archive_root, log=print):
    """按 profile 执行一轮归档。

    返回 {'profile': id, 'done': [...], 'skipped': [...], 'recalled': [...],
          'problems': [...], 'ledger_report': {...}}。
    """
    with open(pending_path, encoding='utf-8') as f:
        pend = json.load(f)
    items = pend.get('items', [])
    cid = pend.get('cid') or profile.get('link_chat_cid', '')
    result = {'profile': profile.get('id'), 'done': [], 'skipped': [], 'recalled': [],
              'problems': [], 'ledger_report': None}
    if not items:
        log('待归档清单为空，退出')
        return result

    now = datetime.datetime.now()
    start = (now - datetime.timedelta(days=3)).strftime('%Y-%m-%dT00:00:00+08:00')
    end = (now + datetime.timedelta(days=1)).strftime('%Y-%m-%dT00:00:00+08:00')
    messages = runner.chat_messages(profile['work_notice_cid'], start, end)
    natives = scan_native_pdfs(messages, profile.get('native_keyword', ''),
                               profile['native_name_regex'])
    cloud_children = runner.cloud_list(profile['archive_parent_dentry'])
    log('profile=%s 云端父目录现有 %d 项；工作通知命中原生 PDF：%s'
        % (profile.get('id'), len(cloud_children), ','.join(natives.keys()) or '无'))

    layout = profile.get('layout', 'folder')
    if layout not in ('folder', 'flat'):
        raise ValueError('profile.layout 只能是 folder 或 flat：%r' % layout)
    sub_dir = profile.get('sub_dir') or ''
    base_dir = os.path.join(archive_root, sub_dir) if sub_dir else archive_root
    label = profile.get('label') or profile.get('id') or ''
    accept_status = profile.get('accept_status') or ['COMPLETED']
    accept_result = profile.get('accept_result') or ['agree']
    date_fields = profile.get('date_fields') or []

    done_records = []
    for it in items:
        name = it['name']
        if name not in natives:
            log('[%s] 工作通知尚无原生 PDF（未点下载），保留待办' % name)
            result['skipped'].append(name)
            continue
        det = runner.approval_detail(it['pid'])
        r = det.get('result') or det
        if r.get('status') not in accept_status or r.get('processInstanceResult') not in accept_result:
            log('[%s] 状态 %s/%s 不符合归档条件，跳过'
                % (name, r.get('status'), r.get('processInstanceResult')))
            result['skipped'].append(name)
            continue

        form = form_fields(r)
        date = pick_date(form, date_fields) or normalize_date(it.get('date') or it.get('arrive') or '')
        if not date:
            log('[%s] 取不到日期字段 %s（待办里也没带 date），跳过' % (name, date_fields))
            result['skipped'].append(name)
            continue
        ctx = {'name': name, 'post': it.get('post') or '', 'date': date,
               'date8': date.replace('-', ''), 'pid': it['pid'], 'label': label,
               'profile': profile.get('id', '')}

        if layout == 'folder':
            folder = render_template(profile.get('folder_template') or '{date8}-{name}', ctx)
            ctx['folder'] = folder
            rec_dir = os.path.join(base_dir, folder)
            native_name = render_template(profile.get('native_file_template') or '{folder}_{name}.pdf', ctx)
        else:
            folder = ''
            rec_dir = base_dir
            native_name = render_template(profile.get('flat_file_template') or '{date8}-{name}_{label}.pdf', ctx)
        os.makedirs(rec_dir, exist_ok=True)
        runner.download_native(natives[name]['fileId'], profile['native_space_id'],
                               os.path.join(rec_dir, native_name))
        rec_files = [native_name]

        if profile.get('download_attachments', True):
            atts = parse_attachments(form.get(profile.get('attach_field', '附件')))
            for a in atts:
                tname = fix_attachment_name(a.get('fileName') or '', profile.get('renumber_attachments', True))
                if not tname or not a.get('fileId'):
                    continue
                if layout == 'folder':
                    dest_name = tname
                else:
                    dest_name = render_template(
                        profile.get('flat_attachment_template') or '{date8}-{name}_附件_{att}',
                        dict(ctx, att=tname))
                runner.download_attachment(it['pid'], a['fileId'], os.path.join(rec_dir, dest_name))
                rec_files.append(dest_name)

        if layout == 'folder':
            if folder in cloud_children:
                node = cloud_children[folder].get('nodeId')
            else:
                node = runner.cloud_create_folder(folder, profile['archive_parent_dentry'])
                cloud_children[folder] = {'nodeId': node}
            for fn in sorted(os.listdir(rec_dir)):
                fp = os.path.join(rec_dir, fn)
                if os.path.isfile(fp):
                    runner.cloud_upload(fp, node, fn)
            cloud_target = node
        else:
            for fn in rec_files:
                runner.cloud_upload(os.path.join(rec_dir, fn), profile['archive_parent_dentry'], fn)
            cloud_target = profile['archive_parent_dentry']

        done_records.append({'item': it, 'ctx': ctx, 'dir': rec_dir, 'files': rec_files,
                             'cloud': cloud_target})
        log('[%s] 已下载并上传 %d 个文件 -> %s' % (name, len(rec_files), folder or native_name))

    if done_records:
        with open(ledger_path, encoding='utf-8', newline='') as f:
            text = f.read()
        new_text, rep = apply_ledger(
            text, [rec['ctx'] for rec in done_records],
            done_key=profile.get('done_section', '一'),
            pending_key=profile.get('pending_section', '五'),
            row_template=profile.get('row_template'))
        with open(ledger_path, 'w', encoding='utf-8', newline='') as f:
            f.write(new_text)
        runner.overwrite_ledger(ledger_path, profile['ledger_node_id'])
        result['ledger_report'] = rep
        log('台账已更新：%s %s->%s，%s %s->%s' % (
            profile.get('done_section', '一'), rep['stats_before'].get(profile.get('done_section', '一')),
            rep['stats_after'].get(profile.get('done_section', '一')),
            profile.get('pending_section', '五'), rep['stats_before'].get(profile.get('pending_section', '五')),
            rep['stats_after'].get(profile.get('pending_section', '五'))))

        done_names = {rec['item']['name'] for rec in done_records}
        for rec in done_records:
            try:
                runner.recall(cid, rec['item']['msgId'])
                result['recalled'].append(rec['item']['name'])
            except Exception as e:  # noqa: BLE001
                log('[%s] 撤回链接失败（不影响归档）：%s' % (rec['item']['name'], e))
        pend['items'] = [x for x in items if x['name'] not in done_names]
        with open(pending_path, 'w', encoding='utf-8') as f:
            json.dump(pend, f, ensure_ascii=False, indent=2)
        log('待归档清单剩余 %d 人' % len(pend['items']))

    cloud_now = runner.cloud_list(profile['archive_parent_dentry'])
    for rec in done_records:
        if layout == 'folder':
            node = (cloud_now.get(rec['ctx']['folder']) or {}).get('nodeId')
            cloud_sizes = ({n: v.get('size') for n, v in runner.cloud_list(node).items()}
                           if node else {})
            local_sizes = local_dir_sizes(rec['dir'])
            tag = rec['ctx']['folder']
        else:
            cloud_sizes = {fn: (cloud_now.get(fn) or {}).get('size') for fn in rec['files']}
            local_sizes = {fn: os.path.getsize(os.path.join(rec['dir'], fn)) for fn in rec['files']}
            tag = rec['ctx']['name']
        probs = verify_folder(local_sizes, cloud_sizes)
        if probs:
            result['problems'].extend([dict(p, record=tag) for p in probs])
            log('一致性核对 [%s]：不一致 %s' % (tag, probs))
        else:
            log('一致性核对 [%s]：本地 %d / 云端 %d -> 一致' % (tag, len(local_sizes), len(cloud_sizes)))
    result['done'] = [rec['item']['name'] for rec in done_records]
    return result


def load_profile(cfg, profile_id=None, pending_path=None):
    profiles = cfg.get('profiles') or []
    if not profiles:
        raise ValueError('config 里没有 profiles')
    if not profile_id and pending_path and os.path.exists(pending_path):
        with open(pending_path, encoding='utf-8') as f:
            profile_id = json.load(f).get('profile')
    if not profile_id:
        if len(profiles) == 1:
            return profiles[0]
        raise ValueError('config 有 %d 个 profile，请用 --profile 指定（%s）'
                         % (len(profiles), ', '.join(p.get('id', '?') for p in profiles)))
    for p in profiles:
        if p.get('id') == profile_id:
            return p
    raise ValueError('找不到 profile：%r（可选：%s）'
                     % (profile_id, ', '.join(p.get('id', '?') for p in profiles)))


def resolve_pending_path(args_pending, cfg, profile):
    """待归档清单路径优先级：--pending > profile.pending_file > 顶层 pending_file > 默认值。"""
    if args_pending:
        return args_pending
    if profile and profile.get('pending_file'):
        return profile['pending_file']
    if cfg.get('pending_file'):
        return cfg['pending_file']
    return '_pending_archive.json'


def require_space_id(cfg):
    """云盘 space_id 缺失时给出可操作的错误信息，而不是裸 KeyError。"""
    sid = cfg.get('space_id')
    if not sid or (isinstance(sid, str) and sid.strip().startswith('<')):
        raise ValueError(
            'config 顶部缺少有效的 space_id：请在 config.json 顶层填写钉钉云盘 spaceId'
            '（不能留空、也不能用 <...> 占位符）。若从 config.example.json 复制，'
            '请替换所有 <...> 占位符后再运行 run。')
    return sid


def _cmd_run(args):
    from runners import DwsRunner
    with open(args.config, encoding='utf-8') as f:
        cfg = json.load(f)
    archive_root = args.archive_root or cfg.get('archive_root') or 'archive'
    # pending 选择：显式 --pending 优先，其次按所选 profile 的 pending_file，
    # 最后才回退顶层 pending_file / 默认值 —— 保证多 profile 的清单隔离生效。
    # 注意 load_profile 需要先知道候选 pending 文件才能按其 profile 字段反推；
    # 这里先按 --pending / 顶层 / 默认（及尝试的 profile 文件）探测，再解析最终路径。
    hint = args.pending or cfg.get('pending_file') or '_pending_archive.json'
    profile = load_profile(cfg, args.profile, hint)
    if not args.profile and not args.pending:
        # 无显式 profile 且 pending 里也没指定时，可能需要按 profile 自身文件反推；load_profile 已处理单 profile 情况
        pass
    pending = resolve_pending_path(args.pending, cfg, profile)
    ledger = args.ledger or profile.get('ledger_file') or cfg.get('ledger_file') or '台账.md'
    dws_cwd = cfg.get('dws_cwd') or os.path.dirname(os.path.abspath(archive_root))
    runner = DwsRunner(dws_path=cfg.get('dws_path', 'dws'), curl_path=cfg.get('curl_path', 'curl'),
                       space_id=require_space_id(cfg), rel_base=dws_cwd, cwd=dws_cwd)
    res = run_job(cfg, profile, runner, pending_path=pending, ledger_path=ledger,
                  archive_root=archive_root)
    print(json.dumps(res, ensure_ascii=False, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description='钉钉审批归档工具（通用 profile 驱动版）')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('link', help='生成审批协议链接')
    p.add_argument('--corpid', required=True)
    p.add_argument('--pid', required=True)

    p = sub.add_parser('fix-name', help='附件文件名补齐两位编号')
    p.add_argument('name')

    p = sub.add_parser('count', help='打印台账各节行数与统计表人数')
    p.add_argument('--ledger', required=True)

    p = sub.add_parser('ledger-apply', help='把 entries 从待归档节移到已归档节')
    p.add_argument('--ledger', required=True)
    p.add_argument('--entries', required=True, help='JSON 数组：[{name,post,date,pid}]')
    p.add_argument('--from-section', default='五', help='待归档节号，默认 五')
    p.add_argument('--to-section', default='一', help='已归档节号，默认 一')
    p.add_argument('--row-template', default=None, help='台账行模板，如 "| {name} | {post} | {date} | COMPLETED | ✅ 云端已归档 | {pid} |"')
    p.add_argument('--dry-run', action='store_true')

    p = sub.add_parser('profiles', help='列出 config 里的 profile')
    p.add_argument('--config', required=True)

    p = sub.add_parser('run', help='按待归档清单执行一轮真实归档（需 dws 已登录）')
    p.add_argument('--config', required=True)
    p.add_argument('--profile', help='profile id（config 只有一个时可省略）')
    p.add_argument('--pending')
    p.add_argument('--ledger')
    p.add_argument('--archive-root')

    args = ap.parse_args(argv)
    if args.cmd == 'link':
        print(build_approval_link(args.corpid, args.pid))
    elif args.cmd == 'fix-name':
        print(fix_attachment_name(args.name))
    elif args.cmd == 'count':
        with open(args.ledger, encoding='utf-8', newline='') as f:
            print(json.dumps(count_ledger(f.read()), ensure_ascii=False, indent=1))
    elif args.cmd == 'ledger-apply':
        with open(args.ledger, encoding='utf-8', newline='') as f:
            text = f.read()
        with open(args.entries, encoding='utf-8') as f:
            entries = json.load(f)
        new_text, rep = apply_ledger(text, entries, done_key=args.to_section,
                                     pending_key=args.from_section,
                                     row_template=args.row_template)
        if not args.dry_run:
            with open(args.ledger, 'w', encoding='utf-8', newline='') as f:
                f.write(new_text)
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    elif args.cmd == 'profiles':
        with open(args.config, encoding='utf-8') as f:
            cfg = json.load(f)
        for p in cfg.get('profiles') or []:
            print('%s\t%s\t%s\tlayout=%s' % (p.get('id'), p.get('label'),
                                             p.get('process_code'), p.get('layout', 'folder')))
    elif args.cmd == 'run':
        try:
            _cmd_run(args)
        except ValueError as e:
            print('错误：%s' % e, file=sys.stderr)
            return 2


if __name__ == '__main__':
    raise SystemExit(main())
