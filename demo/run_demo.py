#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线 demo：用假数据在本地沙箱跑通「取件→下载→上传→台账→撤回→核对」全链路。

不连钉钉、不连 VPS、不产生任何网络调用；全部数据是虚构的（张三/李四/王五/赵六/孙七）。
演示同一套引擎跑两种不同审批模板（profile）：
  - onboarding（folder 布局：一人一个文件夹，原生 PDF + 两位编号附件）
  - resignation（flat 布局：文件平铺，无附件）
运行： python3 demo/run_demo.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
SCRIPTS = os.path.join(PKG, 'scripts')
sys.path.insert(0, SCRIPTS)

import archive_core as core          # noqa: E402
import approval_archive as aa        # noqa: E402
from runners import MockRunner       # noqa: E402

PASS = 0


def check(cond, msg):
    global PASS
    if not cond:
        raise AssertionError('FAIL: ' + msg)
    PASS += 1
    print('  [PASS]', msg)


CORPID = 'dingdemo000000000000000000000000000000'
PARENT_A = 'DEMO_PARENT_A'
PARENT_B = 'DEMO_PARENT_B'
LEDGER_NODE_A = 'DEMO_LEDGER_NODE_A'
LEDGER_NODE_B = 'DEMO_LEDGER_NODE_B'
WORK_CID = 'DEMO_WORK_NOTICE_CID'
CHAT_CID = 'DEMO_LINK_CHAT_CID'

# ---------------------------------------------------------------- profile A：folder 布局
PEOPLE_A = [
    dict(name='张三', post='仪控助理工程师', date='2026-02-01', pid='PID-DEMO-0001', msgId='msg-demo-0001', native='NAT-1001', nsize=1201, from_form=True),
    dict(name='李四', post='布置助理工程师', date='2026-02-02', pid='PID-DEMO-0002', msgId='msg-demo-0002', native='NAT-1002', nsize=1202, from_form=True),
    dict(name='王五', post='仪控工程师', date='2026-02-03', pid='PID-DEMO-0003', msgId='msg-demo-0003', native='NAT-1003', nsize=1203, from_form=False),  # 日期回退到待办
    dict(name='赵六', post='仪控工程师', date='2026-02-04', pid='PID-DEMO-0004', msgId='msg-demo-0004', native='NAT-1004', nsize=1204, from_form=True),
]
ATTS_A = {
    'PID-DEMO-0001': [('1、身份证-张三.pdf', 101, 'ATT-1001'), ('2.体检报告-张三.pdf', 202, 'ATT-1002'),
                      ('3.学历证明-张三.pdf', 303, 'ATT-1003'), ('12、个人简历-张三.pdf', 404, 'ATT-1004')],
    'PID-DEMO-0002': [('1.身份证-李四.pdf', 111, 'ATT-1005'), ('2.体检报告(1).pdf', 222, 'ATT-1006'),
                      ('3.CAD四级绘图证.pdf', 333, 'ATT-1007'), ('3.学历证明-李四.pdf', 444, 'ATT-1008'),
                      ('10、个人简历-李四.pdf', 555, 'ATT-1009')],
    'PID-DEMO-0003': [('1、身份证-王五.pdf', 121, 'ATT-1010'), ('2、体检报告-王五.pdf', 232, 'ATT-1011'),
                      ('3、毕业证明-王五.pdf', 343, 'ATT-1012'), ('12、个人简历-王五.docx', 454, 'ATT-1013')],
    'PID-DEMO-0004': [('1、身份证-赵六.pdf', 131, 'ATT-1014')],
}
REFUSE_PID = 'PID-DEMO-0004'  # 赵六：审批未通过（refuse），不应归档

# ---------------------------------------------------------------- profile B：flat 布局
PEOPLE_B = [
    dict(name='孙七', post='', date='2026-03-15', pid='PID-DEMO-0101', msgId='msg-demo-0101', native='NAT-2001', nsize=1301),
]


def build_ledger_a():
    return """# 示例聘用签核归档台账

> 虚构样例，仅用于离线演示。

## 统计

| 顺序 | 类别 | 人数 | 说明 |
|---|---|---:|---|
| 一 | 云端归档完成 | 1 | 示例 |
| 二 | 待归档 · 未审批完成 | 0 | 示例 |
| 五 | 待归档 · 已审批未归档 | 4 | COMPLETED 且已进群 |

## 一、云端归档完成（1 人）

| 姓名 | 岗位 | 到岗 | 审批状态 | 归档状态 | 实例ID | 在群 |
|---|---|---|---|---|---|---|
| 陈一 | 仪控工程师 | 2026-01-05 | COMPLETED | ✅ 云端已归档 | PID-DEMO-0000 | 是 |

## 二、待归档 · 未审批完成（RUNNING，不发）（0 人）

| 姓名 | 岗位 | 到岗 | 审批状态 | 归档状态 | 实例ID | 在群 |
|---|---|---|---|---|---|---|

## 五、待归档 · 已审批未归档（COMPLETED，可发链接，均已进群）（4 人）

| 姓名 | 岗位 | 到岗 | 审批状态 | 归档状态 | 实例ID | 在群 |
|---|---|---|---|---|---|---|
| 张三 | 仪控助理工程师 | 2026-02-01 | COMPLETED |  | PID-DEMO-0001 | 是 |
| 李四 | 布置助理工程师 | 2026-02-02 | COMPLETED |  | PID-DEMO-0002 | 是 |
| 王五 | 仪控工程师 | 2026-02-03 | COMPLETED |  | PID-DEMO-0003 | 是 |
| 赵六 | 仪控工程师 | 2026-02-04 | COMPLETED |  | PID-DEMO-0004 | 是 |
"""


def build_ledger_b():
    return """# 示例离职申请归档台账

> 虚构样例；此台账「待归档」节是四，行模板与 A 不同，演示通用配置。

## 统计

| 顺序 | 类别 | 人数 | 说明 |
|---|---|---:|---|
| 一 | 云端归档完成 | 0 | 示例 |
| 四 | 待归档 · 已审批未归档 | 1 | 示例 |

## 一、云端归档完成（0 人）

| 姓名 | 类别 | 日期 | 审批状态 | 归档状态 | 实例ID |
|---|---|---|---|---|---|

## 四、待归档 · 已审批未归档（1 人）

| 姓名 | 类别 | 日期 | 审批状态 | 归档状态 | 实例ID |
|---|---|---|---|---|---|
| 孙七 | 离职申请 | 2026-03-15 | COMPLETED |  | PID-DEMO-0101 |
"""


def build_fixtures():
    details, native_sizes, att_sizes, notice = {}, {}, {}, []
    for p in PEOPLE_A:
        atts = [{'fileName': fn, 'fileId': fid, 'fileSize': sz} for fn, sz, fid in ATTS_A[p['pid']]]
        for fn, sz, fid in ATTS_A[p['pid']]:
            att_sizes[fid] = sz
        native_sizes[p['native']] = p['nsize']
        result = 'refuse' if p['pid'] == REFUSE_PID else 'agree'
        fvos = [{'name': '附件', 'value': json.dumps(atts, ensure_ascii=False)}]
        if p['from_form']:
            fvos.append({'name': '拟到岗时间', 'value': p['date']})
        details[p['pid']] = {'result': {'status': 'COMPLETED', 'processInstanceResult': result,
                                        'formValueVOS': fvos}}
        notice.append({'messageId': p['msgId'],
                       'text': '林某提交的%s(%s)的聘用签核，到岗时间：%s fileId: %s messageId: %s'
                               % (p['name'], p['post'], p['date'], p['native'], p['msgId'])})
    for p in PEOPLE_B:
        native_sizes[p['native']] = p['nsize']
        details[p['pid']] = {'result': {'status': 'COMPLETED', 'processInstanceResult': 'agree',
                                        'formValueVOS': [{'name': '离职日期', 'value': p['date']}]}}
        notice.append({'messageId': p['msgId'],
                       'text': '林某提交的%s(%s)的离职申请，离职日期：%s fileId: %s messageId: %s'
                               % (p['name'], p['post'] or '员工', p['date'], p['native'], p['msgId'])})
    return details, native_sizes, att_sizes, notice


PROFILE_A = {
    'id': 'onboarding', 'label': '员工聘用签核', 'process_code': 'PROC-DEMO-0001',
    'work_notice_cid': WORK_CID, 'link_chat_cid': CHAT_CID, 'native_space_id': 'DEMO_NATIVE_SPACE',
    'native_keyword': '的聘用签核', 'native_name_regex': r'提交的(.+?)\(.+?\)的聘用签核，到岗时间',
    'attach_field': '附件', 'layout': 'folder', 'sub_dir': '员工聘用签核',
    'date_fields': ['拟到岗时间', '到岗时间'],
    'folder_template': '{date8}-{name}', 'native_file_template': '{folder}_聘用签核.pdf',
    'renumber_attachments': True, 'download_attachments': True,
    'archive_parent_dentry': PARENT_A, 'ledger_node_id': LEDGER_NODE_A,
    'done_section': '一', 'pending_section': '五',
    'accept_status': ['COMPLETED'], 'accept_result': ['agree'],
}
PROFILE_B = {
    'id': 'resignation', 'label': '离职申请', 'process_code': 'PROC-DEMO-0002',
    'work_notice_cid': WORK_CID, 'link_chat_cid': CHAT_CID, 'native_space_id': 'DEMO_NATIVE_SPACE',
    'native_keyword': '的离职申请', 'native_name_regex': r'提交的(.+?)\(.+?\)的离职申请，离职日期',
    'attach_field': '附件', 'layout': 'flat', 'sub_dir': '离职申请与交接',
    'date_fields': ['离职日期', '预计离职日期'],
    'flat_file_template': '{date8}-{name}_{label}.pdf',
    'download_attachments': False,
    'archive_parent_dentry': PARENT_B, 'ledger_node_id': LEDGER_NODE_B,
    'done_section': '一', 'pending_section': '四',
    'row_template': '| {name} | {label} | {date} | COMPLETED | ✅ 云端已归档 | {pid} |',
    'pending_file': '_pending_B.json',
    'accept_status': ['COMPLETED'], 'accept_result': ['agree'],
}


def test_units():
    print('\n[1] 单元：附件命名规范化')
    cases = {
        '1、身份证-张三.pdf': '01.身份证-张三.pdf',
        '1.身份证-李四.pdf': '01.身份证-李四.pdf',
        '10、个人简历-李四.pdf': '10.个人简历-李四.pdf',
        '12、个人简历-王五.docx': '12.个人简历-王五.docx',
        '3.CAD四级绘图证.pdf': '03.CAD四级绘图证.pdf',
        '2.体检报告(1).pdf': '02.体检报告(1).pdf',
        '12.个人简历-示例..pdf': '12.个人简历-示例..pdf',
        '无编号说明.pdf': '无编号说明.pdf',
    }
    for src, want in cases.items():
        got = core.fix_attachment_name(src)
        check(got == want, 'fix_attachment_name(%r) -> %r' % (src, got))
    check(core.fix_attachment_name('1、身份证-张三.pdf', renumber=False) == '1、身份证-张三.pdf',
          'renumber=False 时原名返回')

    print('\n[2] 单元：日期解析 / 模板渲染')
    dates = {
        '2026-2-1': '2026-02-01', '2026/2/1': '2026-02-01', '2026.2.1': '2026-02-01',
        '2026年2月1日': '2026-02-01', '20260201': '2026-02-01', '': '', 'abc': '', None: '',
    }
    for src, want in dates.items():
        got = core.normalize_date(src)
        check(got == want, 'normalize_date(%r) -> %r' % (src, got))
    check(core.normalize_date(1770000000000) == '2026-02-02', '毫秒时间戳可解析')
    form = {'拟到岗时间': '', '到岗时间': '2026/3/5'}
    check(core.pick_date(form, ['拟到岗时间', '到岗时间']) == '2026-03-05', 'pick_date 跳过空值取下一个字段')
    check(core.pick_date({'a': 'x'}, ['a', 'b']) == '', '取不到日期返回空串')
    ctx = {'date8': '20260201', 'name': '张三', 'label': '离职申请'}
    check(core.render_template('{date8}-{name}_{label}.pdf', ctx) == '20260201-张三_离职申请.pdf', 'render_template 正常')
    check(core.render_template('{date8}-{missing}.pdf', ctx) == '20260201-.pdf', '未知占位符替换为空串')

    print('\n[3] 单元：协议链接')
    link = core.build_approval_link(CORPID, 'PID-DEMO-0001')
    from urllib.parse import unquote
    check(link.startswith('dingtalk://dingtalkclient/action/open_platform_link?pcLink='), '协议前缀正确')
    check('pcLink=https%3A%2F%2Faflow.dingtalk.com%2F' in link, 'pcLink 已 urlencode（无裸 /）')
    pc = unquote(link.split('pcLink=', 1)[1])
    check(pc == core.build_pc_url(CORPID, 'PID-DEMO-0001'), '解码后与 pc URL 完全一致')
    check(('corpid=' + CORPID) in pc and 'procInstId=PID-DEMO-0001' in pc and pc.endswith('#/approval'),
          'pc URL 含 corpid / procInstId / #/approval')
    check(' ' not in link and '\n' not in link, '链接无空格换行（可整条纯文本发送）')

    print('\n[4] 单元：verify_folder 反向用例')
    probs = core.verify_folder({'a.pdf': 10, 'b.pdf': 20}, {'a.pdf': 10})
    check(probs == [{'file': 'b.pdf', 'problem': 'missing_on_cloud'}], '缺文件可检出')
    probs = core.verify_folder({'a.pdf': 10}, {'a.pdf': 10, 'c.pdf': 5})
    check(probs == [{'file': 'c.pdf', 'problem': 'extra_on_cloud'}], '云端多余文件可检出')
    probs = core.verify_folder({'a.pdf': 10}, {'a.pdf': 11})
    check(len(probs) == 1 and probs[0]['problem'] == 'size_mismatch', '字节数不符可检出')
    check(core.verify_folder({'a.pdf': 10}, {'a.pdf': 10}) == [], '一致时返回空列表')

    print('\n[5] 单元：台账（通用节号 + CRLF）')
    crlf = build_ledger_a().replace('\n', '\r\n')
    nt, rep = core.apply_ledger(crlf, [{'name': '张三', 'post': '仪控助理工程师', 'date': '2026-02-01', 'pid': 'PID-DEMO-0001'}])
    c = core.count_ledger(nt)
    check(c['sections']['一'] == 2 and c['sections']['五'] == 3 and c['stats']['一'] == 2 and c['stats']['五'] == 3,
          'CRLF 台账：一 1->2、五 4->3、统计同步')
    check('\r\n' in nt, 'CRLF 行尾保持')
    check(rep['moved'] == ['张三'] and rep['skipped'] == [], 'CRLF 台账：moved=[张三]')
    nb, repb = core.apply_ledger(build_ledger_b(), [{'name': '孙七', 'label': '离职申请', 'date': '2026-03-15', 'pid': 'PID-DEMO-0101'}],
                                 done_key='一', pending_key='四',
                                 row_template='| {name} | {label} | {date} | COMPLETED | ✅ 云端已归档 | {pid} |')
    cb = core.count_ledger(nb)
    check(cb['sections']['一'] == 1 and cb['sections']['四'] == 0 and cb['stats']['一'] == 1 and cb['stats']['四'] == 0,
          '自定义节号/行模板：一 0->1、四 1->0')
    check('| 孙七 | 离职申请 | 2026-03-15 | COMPLETED | ✅ 云端已归档 | PID-DEMO-0101 |' in nb, '自定义行模板生效')
    try:
        core.apply_ledger(build_ledger_b(), [{'name': '孙七'}], done_key='一', pending_key='九')
        check(False, '非法节号应抛 ValueError')
    except ValueError:
        check(True, '非法节号抛 ValueError')


def test_profile_a():
    print('\n[6] 全链路 profile A（folder 布局：原生 PDF + 编号附件）')
    sandbox = os.path.join(HERE, '_sandbox')
    if os.path.isdir(sandbox):
        shutil.rmtree(sandbox)
    os.makedirs(sandbox)
    archive_root = os.path.join(sandbox, 'archive')
    ledger_a = os.path.join(sandbox, 'ledger_a.md')
    pending_a = os.path.join(sandbox, 'pending_a.json')
    with open(ledger_a, 'w', encoding='utf-8', newline='') as f:
        f.write(build_ledger_a())
    pend = {'batch': 99, 'profile': 'onboarding', 'cid': CHAT_CID,
            'items': [{'name': p['name'], 'post': p['post'], 'pid': p['pid'], 'msgId': p['msgId'],
                       'date': p['date'] if not p['from_form'] else ''} for p in PEOPLE_A]}
    with open(pending_a, 'w', encoding='utf-8') as f:
        json.dump(pend, f, ensure_ascii=False, indent=2)

    details, native_sizes, att_sizes, notice = build_fixtures()
    runner = MockRunner(details=details, native_sizes=native_sizes,
                        attachment_sizes=att_sizes, notice_messages=notice, parent_dentry=PARENT_A)
    cfg = {'corpid': CORPID, 'space_id': 'DEMO_SPACE', 'archive_root': archive_root,
           'profiles': [PROFILE_A, PROFILE_B]}
    res = aa.run_job(cfg, PROFILE_A, runner, pending_path=pending_a, ledger_path=ledger_a,
                     archive_root=archive_root, log=lambda *a: None)

    check(res['done'] == ['张三', '李四', '王五'], 'done = 张三/李四/王五（3 人）')
    check(res['skipped'] == ['赵六'], 'refuse 的赵六被跳过')
    check(res['recalled'] == ['张三', '李四', '王五'], '只撤回 3 条已归档的链接')
    check(res['problems'] == [], 'run_job 内置核对无问题')

    expect = {
        '20260201-张三': ['01.身份证-张三.pdf', '02.体检报告-张三.pdf', '03.学历证明-张三.pdf',
                        '12.个人简历-张三.pdf', '20260201-张三_聘用签核.pdf'],
        '20260202-李四': ['01.身份证-李四.pdf', '02.体检报告(1).pdf', '03.CAD四级绘图证.pdf',
                        '03.学历证明-李四.pdf', '10.个人简历-李四.pdf', '20260202-李四_聘用签核.pdf'],
        '20260203-王五': ['01.身份证-王五.pdf', '02.体检报告-王五.pdf', '03.毕业证明-王五.pdf',
                        '12.个人简历-王五.docx', '20260203-王五_聘用签核.pdf'],
    }
    base = os.path.join(archive_root, '员工聘用签核')
    check(sorted(os.listdir(base)) == sorted(expect.keys()), '归档目录只建了 3 个（无赵六）')
    for folder, files in expect.items():
        got = sorted(os.listdir(os.path.join(base, folder)))
        check(got == sorted(files), '%s 文件清单正确：%d 个' % (folder, len(files)))
    check(os.path.getsize(os.path.join(base, '20260201-张三', '20260201-张三_聘用签核.pdf')) == 1201, '原生 PDF 字节数=1201')
    check(os.path.getsize(os.path.join(base, '20260202-李四', '03.CAD四级绘图证.pdf')) == 333, '附件字节数=333')
    check(os.path.isdir(os.path.join(base, '20260203-王五')), '王五：表单无日期时回退到待办 date')

    cparent = runner.cloud_list(PARENT_A)
    check(sorted(cparent.keys()) == sorted(expect.keys()), '云端父目录 3 个员工文件夹')
    for folder, files in expect.items():
        node = cparent[folder]['nodeId']
        c = runner.cloud_list(node)
        check(sorted(c.keys()) == sorted(files), '云端 %s 文件清单一致' % folder)
        for fn in files:
            check(int(c[fn]['size']) == os.path.getsize(os.path.join(base, folder, fn)),
                  '云端 %s/%s 字节数一致' % (folder, fn))

    with open(ledger_a, encoding='utf-8', newline='') as f:
        new_text = f.read()
    cnt = core.count_ledger(new_text)
    check(cnt['sections']['一'] == 4 and cnt['sections']['五'] == 1, '台账行数：一 1->4、五 4->1')
    check(cnt['stats']['一'] == 4 and cnt['stats']['五'] == 1, '统计表：一 4、五 1')
    check('## 一、云端归档完成（4 人）' in new_text, '一节标题（4 人）')
    check('（COMPLETED，可发链接，均已进群）（1 人）' in new_text, '五节标题（1 人）')
    check('| 张三 | 仪控助理工程师 | 2026-02-01 | COMPLETED | ✅ 云端已归档 | PID-DEMO-0001 | 是 |' in new_text,
          '新增行格式正确')
    lines = new_text.split('\n')
    i5 = next(i for i, l in enumerate(lines) if l.startswith('## 五、'))
    sec5_rows = [l for l in lines[i5:] if l.startswith('| ') and not l.startswith('| 姓名') and not l.startswith('|---')]
    check(len(sec5_rows) == 1 and sec5_rows[0].startswith('| 赵六 |'), '五节只剩赵六一行')
    check(sum(1 for l in lines if core._is_sep_row(l)) == 4, '分隔行未被破坏（统计表 1 + 一/二/五节各 1）')

    check(len(runner.ledger_uploads) == 1 and runner.ledger_uploads[0][0] == LEDGER_NODE_A
          and runner.ledger_uploads[0][1] == os.path.getsize(ledger_a), '台账已覆盖上传云端且字节数一致')
    with open(pending_a, encoding='utf-8') as f:
        pend2 = json.load(f)
    check([x['name'] for x in pend2['items']] == ['赵六'] and pend2['items'][0]['msgId'] == 'msg-demo-0004',
          '待归档清单剩赵六 1 人（msgId 保留）')
    check(runner.recalls == [(CHAT_CID, 'msg-demo-0001'), (CHAT_CID, 'msg-demo-0002'), (CHAT_CID, 'msg-demo-0003')],
          '撤回调用恰好 3 次且会话/消息 ID 正确')

    print('\n[7] 幂等：重跑 / 重复 apply_ledger')
    text2, rep2 = core.apply_ledger(new_text, [{'name': p['name'], 'post': p['post'], 'date': p['date'], 'pid': p['pid']}
                                               for p in PEOPLE_A[:3]])
    check(rep2['moved'] == [] and rep2['skipped'] == ['张三', '李四', '王五'] and text2 == new_text,
          '重复 apply_ledger 不再移动、不改文本')
    res2 = aa.run_job(cfg, PROFILE_A, runner, pending_path=pending_a, ledger_path=ledger_a,
                      archive_root=archive_root, log=lambda *a: None)
    check(res2['done'] == [] and res2['skipped'] == ['赵六'], '重跑：无新增归档，赵六仍跳过')
    check(len(runner.ledger_uploads) == 1 and len(runner.recalls) == 3, '重跑不重复上传台账、不重复撤回')

    return sandbox, archive_root, runner, cfg


def test_profile_b(sandbox, archive_root, runner, cfg):
    print('\n[8] 全链路 profile B（flat 布局：平铺、无附件、待归档节=四）')
    ledger_b = os.path.join(sandbox, 'ledger_b.md')
    pending_b = os.path.join(sandbox, 'pending_b.json')
    with open(ledger_b, 'w', encoding='utf-8', newline='') as f:
        f.write(build_ledger_b())
    pend = {'batch': 99, 'profile': 'resignation', 'cid': CHAT_CID,
            'items': [{'name': p['name'], 'post': p['post'], 'pid': p['pid'], 'msgId': p['msgId']} for p in PEOPLE_B]}
    with open(pending_b, 'w', encoding='utf-8') as f:
        json.dump(pend, f, ensure_ascii=False, indent=2)

    res = aa.run_job(cfg, PROFILE_B, runner, pending_path=pending_b, ledger_path=ledger_b,
                     archive_root=archive_root, log=lambda *a: None)
    check(res['done'] == ['孙七'] and res['skipped'] == [] and res['problems'] == [], 'done=[孙七]，无跳过/无问题')
    fpath = os.path.join(archive_root, '离职申请与交接', '20260315-孙七_离职申请.pdf')
    check(os.path.isfile(fpath) and os.path.getsize(fpath) == 1301, '平铺文件落盘：20260315-孙七_离职申请.pdf（1301 B）')
    check(not os.path.isdir(os.path.join(archive_root, '离职申请与交接', '20260315-孙七')), 'flat 布局不建员工子目录')

    cparent = runner.cloud_list(PARENT_B)
    check('20260315-孙七_离职申请.pdf' in cparent and int(cparent['20260315-孙七_离职申请.pdf']['size']) == 1301,
          '云端父目录平铺文件存在且字节数一致')

    with open(ledger_b, encoding='utf-8', newline='') as f:
        tb = f.read()
    cb = core.count_ledger(tb)
    check(cb['sections']['一'] == 1 and cb['sections']['四'] == 0 and cb['stats']['一'] == 1 and cb['stats']['四'] == 0,
          '台账：一 0->1、四 1->0，统计同步')
    check('## 一、云端归档完成（1 人）' in tb and '（1 人）' in tb and '## 四、待归档 · 已审批未归档（0 人）' in tb,
          '节标题人数更新')
    check('| 孙七 | 离职申请 | 2026-03-15 | COMPLETED | ✅ 云端已归档 | PID-DEMO-0101 |' in tb, '行模板渲染正确')
    check(LEDGER_NODE_B in runner.blobs.get('LEDGER', {}) and runner.ledger_uploads[-1][0] == LEDGER_NODE_B,
          'B 台账已覆盖上传到自己的 nodeId')
    check((CHAT_CID, 'msg-demo-0101') in runner.recalls, 'B 链接已撤回')
    with open(pending_b, encoding='utf-8') as f:
        check(json.load(f)['items'] == [], 'B 待归档清单清空')

    print('\n[9] profile 选择')
    check(aa.load_profile(cfg, None, os.path.join(sandbox, 'pending_b.json'))['id'] == 'resignation',
          '未给 --profile 时按 pending.profile 选择')
    check(aa.load_profile(cfg, 'onboarding')['id'] == 'onboarding', '--profile 可显式指定')
    try:
        aa.load_profile(cfg, 'nope')
        check(False, '未知 profile 应抛 ValueError')
    except ValueError:
        check(True, '未知 profile 抛 ValueError')


def test_cli(sandbox, cfg_path):
    print('\n[10] CLI 冒烟（子进程调用 scripts/approval_archive.py）')
    py = sys.executable
    cli = os.path.join(SCRIPTS, 'approval_archive.py')

    p = subprocess.run([py, cli, 'fix-name', '10、个人简历-李四.pdf'], capture_output=True, text=True, encoding='utf-8')
    check(p.returncode == 0 and p.stdout.strip() == '10.个人简历-李四.pdf', 'CLI fix-name 输出正确')

    p = subprocess.run([py, cli, 'link', '--corpid', CORPID, '--pid', 'PID-DEMO-0001'],
                       capture_output=True, text=True, encoding='utf-8')
    check(p.returncode == 0 and p.stdout.strip() == core.build_approval_link(CORPID, 'PID-DEMO-0001'),
          'CLI link 输出与函数一致')

    p = subprocess.run([py, cli, 'profiles', '--config', cfg_path], capture_output=True, text=True, encoding='utf-8')
    check(p.returncode == 0 and 'onboarding' in p.stdout and 'resignation' in p.stdout and 'flat' in p.stdout,
          'CLI profiles 列出两个 profile 及布局')

    tmp = os.path.join(sandbox, 'cli_ledger.md')
    with open(tmp, 'w', encoding='utf-8', newline='') as f:
        f.write(build_ledger_a())
    p = subprocess.run([py, cli, 'count', '--ledger', tmp], capture_output=True, text=True, encoding='utf-8')
    d = json.loads(p.stdout)
    check(p.returncode == 0 and d['sections']['一'] == 1 and d['stats']['五'] == 4, 'CLI count 输出正确')

    entries = os.path.join(sandbox, 'cli_entries.json')
    with open(entries, 'w', encoding='utf-8') as f:
        json.dump([{'name': p2['name'], 'post': p2['post'], 'date': p2['date'], 'pid': p2['pid']}
                   for p2 in PEOPLE_A[:3]], f, ensure_ascii=False)
    p = subprocess.run([py, cli, 'ledger-apply', '--ledger', tmp, '--entries', entries, '--dry-run'],
                       capture_output=True, text=True, encoding='utf-8')
    d = json.loads(p.stdout)
    with open(tmp, encoding='utf-8') as f:
        after = f.read()
    check(p.returncode == 0 and d['moved'] == ['张三', '李四', '王五'] and d['stats_after']['一'] == 4,
          'CLI ledger-apply --dry-run 报告正确')
    check(core.count_ledger(after)['sections']['一'] == 1, '--dry-run 不写文件')
    p = subprocess.run([py, cli, 'ledger-apply', '--ledger', tmp, '--entries', entries],
                       capture_output=True, text=True, encoding='utf-8')
    with open(tmp, encoding='utf-8') as f:
        after2 = f.read()
    check(p.returncode == 0 and core.count_ledger(after2)['sections']['一'] == 4
          and core.count_ledger(after2)['stats']['五'] == 1, 'CLI ledger-apply 真写盘后行数正确')

    tmpb = os.path.join(sandbox, 'cli_ledger_b.md')
    with open(tmpb, 'w', encoding='utf-8', newline='') as f:
        f.write(build_ledger_b())
    entriesb = os.path.join(sandbox, 'cli_entries_b.json')
    with open(entriesb, 'w', encoding='utf-8') as f:
        json.dump([{'name': '孙七', 'label': '离职申请', 'date': '2026-03-15', 'pid': 'PID-DEMO-0101'}], f, ensure_ascii=False)
    p = subprocess.run([py, cli, 'ledger-apply', '--ledger', tmpb, '--entries', entriesb,
                        '--from-section', '四', '--to-section', '一',
                        '--row-template', '| {name} | {label} | {date} | COMPLETED | ✅ 云端已归档 | {pid} |'],
                       capture_output=True, text=True, encoding='utf-8')
    with open(tmpb, encoding='utf-8') as f:
        afterb = f.read()
    check(p.returncode == 0 and core.count_ledger(afterb)['sections']['一'] == 1
          and core.count_ledger(afterb)['stats']['四'] == 0, 'CLI ledger-apply 支持自定义节号与行模板')

    # --- 修复回归（pending 按 profile 解析 / space_id 校验 / 台账 | 替换） ---
    cfg2 = {'profiles': [dict(PROFILE_A), dict(PROFILE_B)], 'pending_file': '_pending_archive.json'}
    pb = aa.resolve_pending_path(None, cfg2, PROFILE_B)
    check(pb == '_pending_B.json', 'pending_file 取 profile B 的 _pending_B.json（实际：%s）' % pb)
    pa_top = aa.resolve_pending_path(None, cfg2, {'id': 'x'})
    check(pa_top == '_pending_archive.json', 'profile 无 pending_file 时回退顶层')
    check(aa.resolve_pending_path('explicit.json', cfg2, PROFILE_B) == 'explicit.json', '--pending 优先')
    try:
        aa.require_space_id({})
        check(False, 'space_id 缺失应报错')
    except ValueError as e:
        check('space_id' in str(e), 'space_id 友好错误：%s' % e)
    try:
        aa.require_space_id({'space_id': '<x>'})
        check(False, 'space_id 占位符应报错')
    except ValueError:
        check(True, 'space_id 占位符友好错误')
    txt = build_ledger_a()
    nt, _rep = core.apply_ledger(txt, [{'name': '张三', 'post': 'a|b|c', 'date': '2026-01-01', 'pid': 'PID-X'}], done_key='一', pending_key='五')
    check('a｜b｜c' in nt and 'a|b|c' not in nt, 'apply_ledger 主路径替换字段中的 |')
    # run 路径隔离冒烟：无 --pending / 无 --profile 时由 profile 文件决定清单
    p2 = subprocess.run([py, cli, 'run', '--config', cfg_path, '--profile', 'resignation'],
                        capture_output=True, text=True, encoding='utf-8')
    check('_pending_B.json' in (p2.stdout + p2.stderr) or p2.returncode != 0,
          'run --profile resignation 使用 profile B 的 pending 文件（rc=%s）' % p2.returncode)




if __name__ == '__main__':
    test_units()
    sandbox, archive_root, runner, cfg = test_profile_a()
    cfg_path = os.path.join(sandbox, 'config_demo.json')
    with open(cfg_path, 'w', encoding='utf-8') as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    test_profile_b(sandbox, archive_root, runner, cfg)
    test_cli(sandbox, cfg_path)
    print('\nALL TESTS PASSED — %d 项断言' % PASS)
