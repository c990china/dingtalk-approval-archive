# 踩坑清单（pitfalls）

## 取件与链接

1. **原生 PDF 只进「点击者本人」的工作通知**：审批人在 PC 客户端点「下载为PDF」后，文件消息推到**该账号**的工作通知；其他账号（包括管理员）读不到。所以必须用「谁点谁取件」的账号会话。
2. **协议链接格式**：必须用
   `dingtalk://dingtalkclient/action/open_platform_link?pcLink=<urlencode(https://aflow.dingtalk.com/dingtalk/pc/query/pchomepage.htm?corpid=...&dd_share=false&showmenu=false&dd_progress=false&back=native&procInstId=<pid>&taskId=&swfrom=oa&dinghash=approval&dtaction=os#/approval)>`
   - 整条链接要 `urllib.parse.quote(pc, safe='')` 编码（`#`、`/`、`:` 都编码）；
   - 正文**纯文本**发送，不要用 Markdown `[text](url)` 包裹，否则客户端识别不了；
   - 手机版 URL（`mobile/homepage.htm`）在 PC 上点开走浏览器，触发不了原生下载，别用。
3. **只能撤回自己发的消息**：OA 审批推的文件消息由系统账号发出，`chat message recall` 会报「仅消息发送者可撤回」；只能撤回自己发出的链接消息。
4. **旧原生 PDF 可能已失效**：工作通知里很久以前的 PDF 下载会报 `13023000 文件不存在或已删除`，不能用来补档。
5. **消息时间窗**：`dws chat +chat-messages` 用 `--start/--end --order asc --page-all --page-limit 50` 区间模式才完整；默认只回 20 条且 `hasMore=True`。

## 云盘与上传

6. **`dws drive +list` 不带 `--page-all` 只返回前 20 条**：校验云端目录必须加 `--page-all`，否则会误报「文件夹缺失」。
7. `+list` 的目录项里 `nodeId` 可能是空，需要 `nodeId or dentryId or fileId` 依次兜底。
8. 覆盖台账用 `drive +upload --file <台账> --node <nodeId>`（不带 `--folder`）；上传普通文件用 `--folder <nodeId>` 并带 `--file-name`。
9. `dws` 的相对路径 `--file` 是相对 `dws` 进程的 cwd，`DwsRunner` 用 `rel_base` 计算相对路径。
10. 上传前先 `cloud_list` 看目标文件夹是否已存在，存在就直接复用 nodeId，避免建重名文件夹。

## 附件与台账

11. 附件原名分隔符有「、」「.」两种（`1、身份证` 与 `1.身份证`），统一用正则 `^(\d+)\s*[、.．]\s*(.*)$` → `%02d.%s`。
12. `12.个人简历-示例..pdf` 的双点、`2.体检报告(1).pdf` 的括号、`.docx` 扩展名都是原名的一部分，不要清理。
13. 台账文件可能是 CRLF 行尾：读写都要 `newline=''`，否则会整文件改写行尾。
14. 编辑台账表格时最容易误删 `|---|` 分隔行——`apply_ledger` 只按「数据行」增删，并在更新后自检。
15. 台账「一」节插入位置是最后一个数据行之后，不是节标题之后；否则新行会跑到旧行前面。
16. `pdfs.json` 之类清单里的 `size` 可能是字符串，比较前要 `int()`。

## 评论合并（表单/结论为「请见评论」的审批）

17. 结论/面谈为「请见评论」的审批单，评论不在 PDF 里：从审批 detail 的审批操作记录里取评论（评论人、时间、内容），用 PyMuPDF 生成一页 A4 评论附件页（标题 + 字段 + 评论列表 + 底部备注），再与原 PDF 合并：`insert_pdf(src)` → `insert_pdf(att)` → `subset_fonts()` → `save(garbage=4, deflate=True)`。
18. 评论匹配按「面谈人签名时间」对齐，不要按姓名模糊匹配。

## 他人单聊取件（可选变体，默认关闭）

19. 若链接发给了同事（非本人），原生 PDF 落在**对方**工作通知，需用对方的网页会话（cookie state）走 LWP：`CSpace/downloadInfoV2` 取 OSS 凭证 → `oss_get` 直下；该接口属私有协议、依赖对方登录态，随时可能变，**默认不要启用**。
20. 对方工作通知拉取要按姓名 + 模板关键字 + 时间过滤，避免把历史重复件当成新件。

## 其它

21. 待归档清单在归档+撤回后要清空，防止凌晨定时任务重复扫。
22. `+messages-send` 的 `openTaskId` 嵌套在 `result.result.openTaskId` / `sendReceipt` 下，取值要递归查找；`send-status` 缺 `mid` 时回读聊天记录拿真实 `messageId`。
23. 批次里个别链接没推送成功（消息丢失）是常态：**不要重拉**，已点的归档撤回，未点的留在 pending 次日再处理。
24. **链接只发一次，不做过期续期重发**：续期重发会在短时间内连发多条相同链接（实测 75s 刷新连发 5 条）；未点的人留在 pending 次日再处理即可。
25. **一人多单取 `COMPLETED` 优先**：同一员工可能先提交后撤销、再重提一张 COMPLETED；按姓名归并名单/实例时必须优先取 `COMPLETED`+`agree` 那条，否则会把已审批员工误判成 `TERMINATED`（A01 实测李秋雪等 6 人踩过）。
26. **已完成审批单不可撤销**：`dws oa approval revoke` 对 COMPLETED 实例报 `820008`（撤销只对审批中有效）；网页端 `deleteInstanceBatchlly` 报 `140002 FILTERED_RESPONSE`。所以**测试单不要在最后一级审批**（一旦 COMPLETED 就删不掉），只能由发起人在客户端「我发起的→删除记录」手动删。
27. **定时任务时区**：VPS 上 crontab 用 UTC，北京 04:00 = UTC 20:00（`0 20 * * *`）；选在 VPS 无 cron 抢跑、工作通知空闲的时段。
