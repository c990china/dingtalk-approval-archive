#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""执行器：DwsRunner 调真实 dws CLI；MockRunner 供离线 demo（不连钉钉/VPS）。"""
from __future__ import annotations

import json
import os
import subprocess
import time


class DwsError(RuntimeError):
    pass


class DwsRunner:
    """用 `dws` CLI（钉钉官方命令行）完成读审批、下载、上传云盘、撤回消息。"""

    def __init__(self, dws_path='dws', curl_path='curl', space_id=None,
                 rel_base=None, cwd=None, retry=2):
        self.dws_path = dws_path
        self.curl_path = curl_path
        self.space_id = space_id
        self.rel_base = os.path.abspath(rel_base or os.getcwd())
        self.cwd = cwd or os.getcwd()
        self.retry = retry

    # ---- 基础调用
    def _dws(self, *args):
        cmd = [self.dws_path] + list(args) + ['--format', 'json']
        last = ''
        for attempt in range(self.retry + 1):
            p = subprocess.run(cmd, cwd=self.cwd, capture_output=True, text=True,
                               encoding='utf-8', errors='replace')
            out = (p.stdout or '').strip()
            i = out.find('{')
            if i >= 0:
                try:
                    d = json.loads(out[i:])
                    if (d.get('ok') or d.get('success') or 'result' in d or 'data' in d
                            or 'messages' in d or 'files' in d):
                        return d
                    last = str(d)[:300]
                except Exception as e:  # noqa: BLE001
                    last = 'json err %s | %s' % (e, out[:200])
            else:
                last = (p.stdout or p.stderr or '')[:300]
            if attempt < self.retry:
                time.sleep(2)
        raise DwsError('dws failed: %s | %s' % (' '.join(args), last))

    def _rel(self, local_abs):
        return os.path.relpath(local_abs, self.rel_base).replace('\\', '/')

    # ---- 读
    def chat_messages(self, cid, start, end):
        d = self._dws('chat', '+chat-messages', '--group', cid, '--start', start, '--end', end,
                      '--order', 'asc', '--page-all', '--page-limit', '50', '--no-reactions')
        return d.get('messages', [])

    def approval_detail(self, pid):
        return self._dws('oa', 'approval', 'detail', '--instance-id', pid)

    def cloud_list(self, dentry):
        d = self._dws('drive', '+list', '--space-id', self.space_id, '--folder', dentry, '--page-all')
        out = {}
        for f in (d.get('data') or {}).get('files') or []:
            out[f.get('name')] = {
                'nodeId': f.get('nodeId') or f.get('dentryId') or f.get('fileId'),
                'size': f.get('size'),
                'type': f.get('type'),
            }
        return out

    # ---- 写
    def download_native(self, file_id, space_id, dest):
        d = self._dws('drive', 'download', '--node', file_id, '--space-id', space_id, '--output', dest)
        return d.get('savedPath') or dest

    def download_attachment(self, pid, file_id, dest):
        d = self._dws('oa', 'approval', 'attachment', 'download-url', '--instance-id', pid, '--file-id', file_id)
        uri = (d.get('data') or {}).get('downloadUri')
        if not uri:
            raise DwsError('no downloadUri for %s' % file_id)
        p = subprocess.run([self.curl_path, '-sSL', '--max-time', '180', '-o', dest, uri],
                           capture_output=True, text=True)
        if p.returncode != 0 or not os.path.exists(dest) or os.path.getsize(dest) == 0:
            raise DwsError('curl attachment failed: %s' % (p.stderr or '')[:200])
        return dest

    def cloud_create_folder(self, name, parent):
        d = self._dws('drive', '+create-folder', '--name', name, '--folder', parent,
                      '--space-id', self.space_id, '--yes')
        dd = d.get('data') or {}
        node = dd.get('nodeId') or dd.get('fileId') or dd.get('dentryId')
        if not node:
            raise DwsError('create-folder 未返回 nodeId：%s' % name)
        return node

    def cloud_upload(self, local_abs, folder_node, remote_name):
        d = self._dws('drive', '+upload', '--file', self._rel(local_abs), '--folder', folder_node,
                      '--space-id', self.space_id, '--yes', '--file-name', remote_name)
        return d

    def overwrite_ledger(self, local_abs, node_id):
        d = self._dws('drive', '+upload', '--file', self._rel(local_abs), '--node', node_id,
                      '--space-id', self.space_id, '--yes')
        return (d.get('data') or {}).get('file', {}).get('fileSize')

    def recall(self, cid, msg_id):
        return self._dws('chat', 'message', 'recall', '--conversation-id', cid, '--message-id', msg_id, '-y')


class MockRunner:
    """离线执行器：全部数据在内存/沙箱目录里模拟，不产生任何网络调用。"""

    def __init__(self, *, details, native_sizes, attachment_sizes, notice_messages,
                 parent_dentry='DEMO_PARENT'):
        self.details = details
        self.native_sizes = native_sizes
        self.attachment_sizes = attachment_sizes
        self.notice_messages = list(notice_messages)
        self.parent_dentry = parent_dentry
        self.nodes = {parent_dentry: {}}   # dentry -> {name: {nodeId,size,type}}
        self.blobs = {}                    # dentry -> {name: bytes}
        self.recalls = []
        self.ledger_uploads = []
        self._seq = 0

    @staticmethod
    def _pdf(size):
        head = b'%PDF-1.4\n'
        return head + b'0' * max(0, size - len(head))

    def chat_messages(self, cid, start=None, end=None):
        return list(self.notice_messages)

    def approval_detail(self, pid):
        return self.details[pid]

    def download_native(self, file_id, space_id, dest):
        size = self.native_sizes[file_id]
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'wb') as f:
            f.write(self._pdf(size))
        return dest

    def download_attachment(self, pid, file_id, dest):
        size = self.attachment_sizes[file_id]
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'wb') as f:
            f.write(self._pdf(size))
        return dest

    def cloud_list(self, dentry):
        return {n: {'nodeId': v.get('nodeId'), 'size': v.get('size'), 'type': v.get('type')}
                for n, v in self.nodes.get(dentry, {}).items()}

    def cloud_create_folder(self, name, parent):
        self._seq += 1
        node = 'NODE-%04d' % self._seq
        self.nodes.setdefault(parent, {})[name] = {'nodeId': node, 'size': None, 'type': 'FOLDER'}
        self.nodes.setdefault(node, {})
        return node

    def cloud_upload(self, local_abs, folder_node, remote_name):
        with open(local_abs, 'rb') as f:
            data = f.read()
        self.nodes.setdefault(folder_node, {})[remote_name] = {
            'nodeId': None, 'size': len(data), 'type': 'FILE'}
        self.blobs.setdefault(folder_node, {})[remote_name] = data
        return {'ok': True}

    def overwrite_ledger(self, local_abs, node_id):
        with open(local_abs, 'rb') as f:
            data = f.read()
        self.ledger_uploads.append((node_id, len(data)))
        self.blobs.setdefault('LEDGER', {})[node_id] = data
        return len(data)

    def recall(self, cid, msg_id):
        self.recalls.append((cid, msg_id))
        return {'ok': True}
