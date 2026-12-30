---
name: dingtalk-approval-archive
version: 1.1.0
display_name: 钉钉审批归档通用版
display_name_en: DingTalk Approval Archive Generic
description: "通用钉钉 OA 审批归档助手：把任意审批模板的「下载为PDF」原生 PDF 与审批附件，按可配置的命名/目录规则归档到钉钉云盘，并同步 Markdown 台账、撤回协议链接。适用于任何审批类型（入职、离职、报销、请假、合同、用印……），由 config 里的 profile 描述模板差异。当用户提到归档钉钉审批 / 把审批单存成 PDF / 发协议链接点下载 / 更新归档台账时使用。"
description_zh: "通用钉钉审批归档助手：任意模板原生 PDF 与附件按配置归档到钉钉云盘、同步台账并撤回协议链接，需自行配置 dws 与云盘节点。"
description_en: "Generic DingTalk OA approval archiver: archives native download PDFs and attachments to DingTalk Drive by configurable profiles, syncs Markdown ledger, recalls protocol links. Requires self-configured dws CLI and drive nodes."
examples_zh:
  - "把聘用签核审批单按 profile 归档到钉钉云盘并更新台账"
  - "生成钉钉审批协议链接供对方点「下载为PDF」"
  - "核对本地与云端归档目录逐文件字节数是否一致"
examples_en:
  - "Archive onboarding approval PDFs to DingTalk Drive by profile and update the ledger"
  - "Generate a DingTalk approval protocol link for the approver to click Download as PDF"
  - "Verify local vs cloud archive folders file by file (name and byte size)"
author: c990china
keywords:
  [
    钉钉,
    审批,
    归档,
    通用,
    原生PDF,
    工作通知,
    台账,
    dws,
    dingtalk,
    approval,
    archive,
    generic
  ]
metadata:
  user_visible: true
---

# 钉钉审批归档通用版

把**任意**钉钉 OA 审批单的「原生下载 PDF」与审批附件，按配置好的命名/目录规则归档到钉钉云盘，并同步 Markdown 台账、撤回发出去的协议链接。
核心约束只有一条：**只归档满足 `accept_status` + `accept_result`（默认 `COMPLETED` + `agree`）的单据**，其余一律不归档。

## 核心概念：profile

不同审批模板的差异（模板 code、原生 PDF 消息关键词、日期字段名、目录布局、命名模板、台账节号、行模板）**全部写进 `config.json` 的 `profiles[]`**，一个模板一个 profile；引擎代码不感知具体审批类型。

- `layout: "folder"`：每条记录一个子文件夹（`<sub_dir>/<folder_template>`），原生 PDF + 编号附件都放里面；
- `layout: "flat"`：文件平铺在 `<sub_dir>` 下，不建子目录；附件可选（`download_attachments`）。

字段说明与示例见 `references/profiles.md`；包内 `config.example.json` 给了两个示例 profile（一个 folder、一个 flat）。

## 何时使用

- 用户说「把 XX 审批归档」「发链接给我点下载」「更新归档台账」「撤回链接」；
- 需要把某类已审批通过的钉钉审批单批量落成 PDF（+ 附件）+ 云端目录 + 台账记录；
- 需要生成钉钉审批协议链接（PC 客户端可点）。

## 前置条件

1. **钉钉 `dws` CLI 已安装并登录**（用户本人身份）：`dws --version` 能跑、只读命令能返回 JSON；未登录时引导用户扫码登录，**不要**在配置/脚本里保存 token。
2. **云盘权限**：`space_id` / `archive_parent_dentry` / `ledger_node_id` 对登录用户可见。
3. **原生 PDF 只能由审批人本人在钉钉 PC 客户端点「下载为PDF」产生**：文件消息只推到**点击者本人**的「工作通知」，别人读不到。
4. 首次使用：复制 `config.example.json` → `config.json`，填好占位符，先 `python3 demo/run_demo.py` 跑离线自测。

## 标准流程（六步）

1. **生成并发送链接**：对清单里每个人用 `link` 子命令生成协议链接。注意：**该子命令只把链接打印到标准输出，并不会自动发送到任何聊天**；请把打印出的纯文本链接（不要 Markdown 包装）自行发到配置的单聊，再记下发送回执的 `msgId` 写入 pending：
   ```bash
   python3 scripts/approval_archive.py link --corpid <corpid> --pid <procInstId>
   # 上面只会打印链接；发送动作需要你自己用聊天工具完成，脚本不会代发。
   ```
2. **等点击**：用户点「下载为PDF」后，原生 PDF 进入其工作通知。**未点的人不要重拉**，留在 pending 里下次再处理。
3. **校验 + 取件 + 下载附件**（一次做完）：
   ```bash
   python3 scripts/approval_archive.py run --config config.json --profile <profile_id>
   ```
   对 pending 中每人：工作通知命中姓名 → `oa approval detail` 校验状态 → 从表单 `date_fields` 取日期（取不到回退 pending 的 `date`）→ 按模板生成目录/文件名 → 下载原生 PDF → 下载附件（可选补两位编号）→ 云端建文件夹/平铺上传 → 台账批量「待归档节→已归档节」并覆盖云端台账 → 撤回链接 → 清单只留未完成的人 → 逐文件核对本地与云端。
4. **核对**：`run` 输出 `problems` 必须为空；台账 `count` 的 `sections` 与 `stats` 必须一致。
5. **收尾**：写日志/记忆；确认 pending 已清空或只剩真正未处理的人。
6. **可选项**：`ledger-apply --dry-run` 可预览台账变化；`run` 会真实写入。

## 命名与布局

- 模板占位符：`{name}` `{post}` `{date}`（YYYY-MM-DD）`{date8}`（YYYYMMDD）`{pid}` `{label}` `{profile}`，folder 布局另有 `{folder}`；
- folder 布局默认：目录 `{date8}-{name}`，原生 PDF `{folder}_{name}.pdf`（可在 `native_file_template` 改）；
- flat 布局默认：`{date8}-{name}_{label}.pdf`；附件（若开启）`{date8}-{name}_附件_{att}`；
- 附件编号：`fix_attachment_name` 把 `1、xx` / `1.xx` / `10.xx` / `3.xx` 统一补两位（`01.` / `10.` / `03.`），**沿用原序号不重排**；`renumber_attachments: false` 可关闭。

## 台账

- 台账是 Markdown 表格（七节，节号 `一`~`七`）；profile 里配 `done_section`（已归档节，默认 `一`）与 `pending_section`（待归档节，默认 `五`）；
- 归档完成 = 把数据行从 `pending_section` 移到 `done_section`，同时统计表与节标题 `（N 人）` 同步增减；
- 行模板 `row_template` 可配（占位符同上），默认 `| {name} | {post} | {date} | COMPLETED | ✅ 云端已归档 | {pid} | 是 |`；
- 幂等：只移动确实还在待归档节的行；重复执行不重复计数；
- 「一 ↔ 六」只有用户明确说「本地已归档」才移动；详见 `references/ledger_spec.md`。

## 铁律

- 只归档满足 `accept_status` + `accept_result` 的单据；其他状态不归档。
- 按姓名归并实例时同一人可能多单（撤销重提），一律优先取 `COMPLETED`+`agree` 那条，避免误判成 `TERMINATED`。
- 协议链接只发一次，不做过期续期重发；未点的人留在 pending 次日再处理。
- 附件编号补齐两位、沿用原序号；模板占位符不要硬编码审批类型。
- 已归档才撤回链接；撤回失败不影响归档但要记日志。
- 云端校验 `dws drive +list` 必须带 `--page-all`（不带只回前 20 条）。
- 不改用户历史归档文件、不覆盖无关文件；台账改动只走 `apply_ledger` 的 fail-closed 自检。
- 凭据、token、cookie 不入包、不写日志。

## 脚本速查

| 命令 | 作用 |
|---|---|
| `python3 scripts/approval_archive.py link --corpid C --pid P` | 打印协议链接 |
| `python3 scripts/approval_archive.py fix-name "10、个人简历-张三.pdf"` | 打印规范化附件名 |
| `python3 scripts/approval_archive.py count --ledger 台账.md` | 打印各节行数与统计表人数 |
| `python3 scripts/approval_archive.py ledger-apply --ledger F --entries E.json [--from-section 五] [--to-section 一] [--row-template T] [--dry-run]` | 批量移动台账行 |
| `python3 scripts/approval_archive.py profiles --config config.json` | 列出所有 profile |
| `python3 scripts/approval_archive.py run --config config.json --profile ID` | 真实执行一轮归档 |
| `python3 demo/run_demo.py` | 离线自测（假数据，不连钉钉） |

## 常见坑

- 原生 PDF 只在点击者本人工作通知；他人账号读不到；
- `dws drive +list` 分页坑；`fileId` 可能带 `-`/`_`；
- 附件原名分隔符有「、」「.」两种；双点、括号、`.docx` 要保留；
- 台账可能 CRLF 行尾，读写用 `newline=''`；
- 审批单里「请见评论」之类需要另做评论附件页合并（`references/pitfalls.md`）。

## 验收清单

- [ ] `run` 输出 `problems == []`；
- [ ] `count` 的 `sections` 与 `stats` 一致；
- [ ] 云端与本地文件清单/字节数一致（folder 布局比目录，flat 布局比文件）；
- [ ] 已归档的人不在 pending，未点/被跳过的人仍在 pending 且 `msgId` 保留；
- [ ] 撤回调用次数 = 本次归档人数。

## 收费与免责声明（购买前必读）

- **收费方式**：一次性买断 ¥5。用户支付一次后可永久使用本技能包，平台对付费资产加密并在云端运行。
- **不提供安装指南**：作者不提供安装指导、环境搭建、配置代填或部署协助。
- **需要一定动手能力**：使用者须自行完成 `dws` CLI 安装与本人身份登录、钉钉开放平台/云盘权限、按 `config.example.json` 填写真实 `corpid` / `space_id` / `dentryId` / `nodeId` / 正则等，并能读懂 Python 脚本与钉钉审批表单字段。建议先跑 `python3 demo/run_demo.py` 离线自测再上真实数据。
- **不提供售后**：不提供答疑、远程支持、故障排查、适配新接口或版本更新承诺；一切使用风险由使用者自行承担。
- **脱敏边界**：包内不含任何企业 ID、云盘节点、token、cookie、真实姓名或 PDF 样例；涉及第三方接口（`dws`、钉钉 LWP）变更导致不可用时，作者不承担维护义务。
