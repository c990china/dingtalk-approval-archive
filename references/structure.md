# 目录结构与命名（structure）

目录结构由 profile 的 `layout` + 命名模板决定，引擎不写死任何审批类型的路径。

## 1. folder 布局（默认）

每条记录一个子文件夹：

```
<archive_root>/<sub_dir>/
└── <folder_template>/
    ├── <native_file_template>      # 原生 PDF（必有）
    ├── 01.<附件原名>               # 审批附件（renumber_attachments=true 时补两位）
    ├── 02.<附件原名>
    └── ...
```

- 默认 `folder_template = {date8}-{name}`，`native_file_template = {folder}_{name}.pdf`；
- 云端：在 `archive_parent_dentry` 下建同名子文件夹，文件一一对应上传；
- 附件全部落在同一个子文件夹里。

## 2. flat 布局

不建子文件夹，文件直接平铺在 `<archive_root>/<sub_dir>/`：

```
<archive_root>/<sub_dir>/
├── <flat_file_template>            # 原生 PDF
└── <flat_attachment_template>      # 附件（仅 download_attachments=true 时）
```

- 默认 `flat_file_template = {date8}-{name}_{label}.pdf`；
- 云端：直接上传到 `archive_parent_dentry` 根下，文件名相同；
- 附件默认 `download_attachments=true`（与代码 `profile.get('download_attachments', True)` 一致）；置 `false` 时不下载附件；开启时文件名 `{date8}-{name}_附件_{att}`。

## 3. 命名占位符

`{name}` `{post}` `{date}` `{date8}` `{pid}` `{label}` `{profile}` `{folder}` `{att}`，详见 `profiles.md` §2。

## 4. 附件命名规则（fix_attachment_name）

附件原名自带序号，分隔符可能是 `、` 或 `.`：

| 原名 | 归档名 |
|---|---|
| `1、身份证-张三.pdf` | `01.身份证-张三.pdf` |
| `1.身份证-张三.pdf` | `01.身份证-张三.pdf` |
| `10、个人简历-李四.pdf` | `10.个人简历-李四.pdf` |
| `12、个人简历-王五.docx` | `12.个人简历-王五.docx` |
| `3.CAD四级绘图证.pdf` | `03.CAD四级绘图证.pdf` |
| `2.体检报告(1).pdf` | `02.体检报告(1).pdf` |
| `12.个人简历-示例..pdf` | `12.个人简历-示例..pdf`（双点保留） |
| `无编号说明.pdf` | `无编号说明.pdf`（原样） |

- **沿用原序号、只补两位**，不重排；`renumber_attachments: false` 时原样保留。

## 5. 待归档清单（pending_file）

```json
{
  "batch": 4,
  "profile": "example_folder",
  "cid": "<发链接的单聊 cid>",
  "items": [
    {"name": "张三", "post": "仪控助理工程师", "date": "2026-02-01", "pid": "PID-DEMO-0001", "msgId": "msg-demo-0001"}
  ]
}
```

- `profile` 可选（多 profile 时 `run --profile` 优先，未给则按它选）；
- 清单文件路径优先级：`--pending` > 该 profile 的 `pending_file` > 顶层 `pending_file` > `_pending_archive.json`；每个 profile 建议用独立 `pending_file`（如 `_pending_B.json`）隔离清单；
- `date` 可空（表单日期优先；空则回退它；也兼容旧字段 `arrive`）；
- `msgId` 是撤回链接用的消息 ID，不能丢。

## 6. 工作通知原生 PDF 消息格式

OA 审批把原生 PDF 作为文件消息推到点击者「工作通知」，文本形如：

```
<提交人>提交的<姓名>(<岗位>)的<审批名>，<日期字段>：<日期> fileId: <id> messageId: <id>
```

`native_keyword` / `native_name_regex` 用于筛选与捕获姓名（换模板只改这两个字段）。

## 7. 云端核对

- `cloud_list(dentry)` 必须 `--page-all`；
- 逐文件比较「文件名 + 字节数」（`verify_folder` 返回空列表才算一致）；
- folder 布局：云端文件夹数 = 本地子目录数，无重名；flat 布局：逐个核对本次上传的文件名与字节数。
