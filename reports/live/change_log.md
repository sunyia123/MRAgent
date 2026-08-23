# 科研运行变更记录

<!-- change:30d521cebf32a176 -->
## 2026-08-23T08:42:59.621985+00:00 — code_modification

- Git commit：`6f39cafe7d167db5b910444eec71752a52fabf9e`
- 配置哈希：`尚未生成`
- 说明：完成正式任务产物追溯、有界规则匹配和运行变更记录；本次未执行实验。

<!-- change:c4ad882ba035a5fe -->
## 2026-08-23T09:02:47.397698+00:00 — code_modification

- Git commit：`5d7399772995e647ad2d9145b65c5db6bdb9315e`
- 配置哈希：`尚未生成`
- 说明：Tightened contextual selector/verifier/reviewer/Reader prompt and cache contracts, rule leakage checks, locale-aware token budgets, and isolated failure recovery. Offline verification only; no formal experiment or model API call was run.

<!-- change:3983a6fe537fbddb -->
## 2026-08-23T09:19:57.532620+00:00 — code_modification

- Git commit：`e50be89e2183b5335fd80f99831c603c63b41869`
- 配置哈希：`尚未生成`
- 说明：Added role-specific API evidence targets, optional provider-reported CNY cost fields, cross-commit resume checks, relation-type attribution/cache reporting, and conservative LoCoMo expansion conclusions. Offline verification only; no formal experiment or model API call was run.

<!-- change:bd813873d57be9df -->
## 2026-08-23T11:11:34.628315+00:00 — context_mvp_formal_run

- Git commit：`cb6a7cf2cf4e9109f6ebdde15d56d420c517fb9c`
- 配置哈希：`d23d7f99baae4b37baa3060050dcc7910aa1b395be408f1285cf0f5e846a24b2`
- 说明：Started the frozen LongMemEval 12-task Context MVP; no 60/440/LoCoMo entry is reachable.

<!-- change:f6ab8e9e2bbf2090 -->
## 2026-08-23T12:05:43.331766+00:00 — context_confirmation_formal_run

- Git commit：`2abf0aae9788963230dedacd4271ae988032254d`
- 配置哈希：`c1e669f0fa4fef6e29d89e32c87a735f1454632587721c6bfbc3d965e7d34fa0`
- 说明：Started the frozen 48-task confirmation set; the 12 Prompt-development tasks are excluded.

<!-- change:context-confirmation-jsonl-lock -->
## 2026-08-23T12:14:00+00:00 — isolated_runtime_failure

- Git commit：`2abf0aae9788963230dedacd4271ae988032254d`
- 配置哈希：`c1e669f0fa4fef6e29d89e32c87a735f1454632587721c6bfbc3d965e7d34fa0`
- 说明：`6456829e` 在模型步骤完成后遇到 Windows `results.jsonl` 文件占用；停止常驻 JSONL 读取后，其余题继续，失败题在同一 commit 下以内容缓存补跑并完成。

<!-- change:member-review-required-ids -->
## 2026-08-23T12:33:00+00:00 — reviewer_protocol_repair

- Git commit：`d81be8534ef08fd5987bf5d6ca8d07a3586c3e5b`
- 配置哈希：`未单独生成`
- 说明：`9bbe84a2` 的 Reviewer 连续遗漏未被 Reader 引用的集合成员；修复指令改为逐项列出必须覆盖的经验 ID。11题既有结果与29个删除重放仅在输入等价时重新登记。

<!-- change:member-attribution-short-path -->
## 2026-08-23T12:36:00+00:00 — artifact_path_repair

- Git commit：`a268c3a32c4fc5384608a507f7b5ab0be0ec84a4`
- 配置哈希：`未单独生成`
- 说明：Windows 长路径阻止删除重放工件原子替换；缩短修复 run 根目录后，从等价缓存重建12题工件，没有新增 API 调用。
