# profile 配置说明（profiles）

一个审批模板 = `config.json` 里 `profiles[]` 的一个对象。引擎不认识任何具体审批类型，全部差异由下面这些字段描述。

## 1. 字段表

### 全局（config 顶层）

| 字段 | 必填 | 说明 |
|---|---|---|
| `corpid` | 否（`run` 路径不读取；仅 `link` 子命令经 `--corpid` 参数使用） | 企业 corpid（生成协议链接时用；顶层填了不影响 `run`，也可只在 `link` 命令传参） |
| `space_id` | 是 | 钉钉云盘 spaceId |
| `archive_root` | 否 | 本地归档根目录，默认 `archive` |
| `dws_path` / `curl_path` / `dws_cwd` | 否 | `dws`/`curl` 可执行文件路径与工作目录，默认 `dws`/`curl`/归档根上级目录 |

### profile（`profiles[]` 每项）

| 字段 | 必填 | 默认 | 说明 |
|---|---|---|---|
| `id` | 是 | — | 唯一标识；`run --profile <id>` 或 pending 里的 `profile` 用它 |
| `label` | 否 | `id` | 显示名；命名模板里的 `{label}` |
| `process_code` | 否 | — | 审批模板 processCode（备查 / 拉全量实例用） |
| `work_notice_cid` | 是 | — | 「工作通知」会话 cid（取原生 PDF） |
| `link_chat_cid` | 否 | — | 发协议链接的单聊 cid（pending 里的 `cid` 优先） |
| `native_space_id` | 是 | — | 原生 PDF 所在的钉钉 spaceId |
| `native_keyword` | 是 | — | 原生 PDF 消息文本必须包含的关键词 |
| `native_name_regex` | 是 | — | 从消息文本捕获姓名的正则（第 1 个分组） |
| `attach_field` | 否 | `附件` | detail 表单里的附件字段名（也可能是 `DDAttachment` 等） |
| `layout` | 否 | `folder` | `folder`（每条记录一个子文件夹）/ `flat`（平铺） |
| `sub_dir` | 否 | `""` | 归档根下的子目录名 |
| `date_fields` | 是 | `[]` | 日期字段名列表，按顺序取第一个能解析的 |
| `folder_template` | 否 | `{date8}-{name}` | folder 布局：子文件夹名 |
| `native_file_template` | 否 | `{folder}_{name}.pdf` | folder 布局：原生 PDF 文件名 |
| `flat_file_template` | 否 | `{date8}-{name}_{label}.pdf` | flat 布局：原生 PDF 文件名 |
| `flat_attachment_template` | 否 | `{date8}-{name}_附件_{att}` | flat 布局：附件文件名（`{att}`=规范化后的附件名） |
| `renumber_attachments` | 否 | `true` | 是否把附件名补齐两位编号 |
| `download_attachments` | 否 | `true` | 是否下载附件 |
| `archive_parent_dentry` | 是 | — | 云端父目录 dentryId |
| `ledger_node_id` | 是 | — | 云端台账 nodeId |
| `ledger_file` | 否 | `台账.md` | 本地台账路径 |
| `pending_file` | 否 | `_pending_archive.json` | 待归档清单路径（profile 级；优先级：`--pending` > 本字段 > 顶层 `pending_file` > 默认名） |
| `done_section` / `pending_section` | 否 | `一` / `五` | 台账已归档节 / 待归档节（中文节号 一~七） |
| `row_template` | 否 | `\| {name} \| {post} \| {date} \| COMPLETED \| ✅ 云端已归档 \| {pid} \| 是 \|` | 台账行模板 |
| `accept_status` | 否 | `["COMPLETED"]` | 允许归档的审批状态 |
| `accept_result` | 否 | `["agree"]` | 允许归档的审批结论 |

## 2. 命名模板占位符

| 占位符 | 含义 |
|---|---|
| `{name}` | 姓名（pending 条目） |
| `{post}` | 岗位/事由（pending 条目） |
| `{date}` | 规范化日期 `YYYY-MM-DD` |
| `{date8}` | `YYYYMMDD` |
| `{pid}` | 审批实例 ID |
| `{label}` | profile 的 `label` |
| `{profile}` | profile 的 `id` |
| `{folder}` | folder 布局下的子文件夹名（仅 folder 布局） |
| `{att}` | 规范化后的附件原名（仅 `flat_attachment_template`） |

未知占位符替换为空串。

## 3. 日期解析

`date_fields` 里按顺序找第一个能解析的字段，支持 `2026-2-1`、`2026/2/1`、`2026.2.1`、`2026年2月1日`、`20260201`、毫秒时间戳。表单里都取不到时回退 pending 条目的 `date`（或 `arrive`）；仍取不到则跳过该条并记日志。

## 4. 两个示例

### 示例一：folder 布局（每条记录一套材料）

```json
{
  "id": "example_folder", "label": "示例审批A",
  "process_code": "<processCode>",
  "work_notice_cid": "<工作通知 cid>", "link_chat_cid": "<单聊 cid>",
  "native_space_id": "<spaceId>", "native_keyword": "的XX审批",
  "native_name_regex": "提交的(.+?)\\(.+?\\)的XX审批",
  "attach_field": "附件", "layout": "folder", "sub_dir": "员工聘用签核",
  "date_fields": ["拟到岗时间", "到岗时间"],
  "folder_template": "{date8}-{name}", "native_file_template": "{folder}_{label}.pdf",
  "renumber_attachments": true, "download_attachments": true,
  "archive_parent_dentry": "<dentryId>", "ledger_node_id": "<nodeId>",
  "done_section": "一", "pending_section": "五"
}
```

产出：`<archive_root>/员工聘用签核/20260201-张三/` 下有原生 PDF + `01.…` `02.…` `12.…` 附件。

### 示例二：flat 布局（平铺、不要附件）

```json
{
  "id": "example_flat", "label": "示例审批B",
  "work_notice_cid": "<工作通知 cid>", "native_space_id": "<spaceId>",
  "native_keyword": "的XX申请", "native_name_regex": "提交的(.+?)\\(.+?\\)的XX申请，离职日期",
  "layout": "flat", "sub_dir": "离职申请与交接",
  "date_fields": ["离职日期", "预计离职日期"],
  "flat_file_template": "{date8}-{name}_{label}.pdf",
  "download_attachments": false,
  "archive_parent_dentry": "<dentryId>", "ledger_node_id": "<nodeId>",
  "done_section": "一", "pending_section": "四",
  "row_template": "| {name} | {label} | {date} | COMPLETED | ✅ 云端已归档 | {pid} |"
}
```

产出：`<archive_root>/离职申请与交接/20260315-孙七_示例审批B.pdf`，云端父目录同名平铺。

## 5. 新增一个审批模板要做什么

1. 在 `profiles[]` 里加一个对象：`id`、`work_notice_cid`、`native_space_id`、`native_keyword`、`native_name_regex`、`date_fields`、`archive_parent_dentry`、`ledger_node_id`、`done_section`/`pending_section`；
2. 选 `layout`（folder / flat）并调命名模板；
3. `python3 scripts/approval_archive.py profiles --config config.json` 确认加载；
4. 先跑 `python3 demo/run_demo.py` 或复制 demo 的 fixture 做离线验证，再 `run`。
