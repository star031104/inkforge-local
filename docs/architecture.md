# 系统架构

InkForge Local 采用本地优先的分层架构。项目 JSON 是作品事实源，SQLite 负责事务、版本、任务和可重建检索索引；模型输出只能形成候选内容或带证据的派生状态。

## 依赖方向

```text
static UI ──HTTP/SSE──→ app/main.py ──→ app/api（routers + container）
                                            │
            ┌───────────────────────────────┼───────────────────────────┐
            ↓                               ↓                           ↓
      app/director                       app/io                  app/evaluation
            │                               │                           │
            └──────────────→ app/planning ⇄ app/writing ⇄ app/review ←─┘
                                            │
                                            ↓
                                      app/storage
                                            │
                                            ↓
                                       app/story
                                            │
                                            ↓
                                        app/llm
                                            │
                                            ↓
                                        app/core
```

规则由 `tests/test_architecture.py` 强制：

- `core` 不导入任何其他 app 包；`llm` 只导入 `core`；`story` 只导入 `core`、`llm`；`storage` 只导入 `core`、`llm`、`story`。
- `planning`、`writing`、`review` 是同层功能包，可以互相引用，可以使用 `core / llm / story / storage`，但不得导入 `director`、`io`、`evaluation`、`api`。
- `director`、`io`、`evaluation` 使用功能包和基础包，彼此不引用，也不导入 `api`。
- 只有 `app/api` 与 `app/main.py` 可以导入 `app.api`；FastAPI / Starlette 只出现在这两处。
- `app/` 根目录只保留 `__init__.py`、`__main__.py`、`main.py`；每个包的 `__init__.py` 用文档字符串说明职责；禁止相对导入。

进程入口位于 `app/entrypoints`。源码启动（`python -m app`、`run.bat` / `run.ps1`）、PyInstaller 便携版和自动部署启动器最终都进入同一个 server 入口，以 `app.main:app` 启动。`run.bat` / `run.ps1` 默认打开桌面端 `app.entrypoints.desktop`：同一个进程里跑本地服务、pywebview（WebView2）窗口和托盘图标，界面就是网页端；加 `-Web` 才只启动 server 入口。

## 后端包

| 包 | 职责 | 主要模块 |
| --- | --- | --- |
| `app/core` | 配置、版本与运行路径、日志、文本与类型转换、时钟、通用 JSON Schema 校验 | `config` `logging` `text` `coercion` `clock` `schema_validation` |
| `app/llm` | 单一 OpenAI 兼容接口与能力门控、HTTP/SSE 客户端、结构化输出与有界修复、调用记录与用量、模型错误分类、请求预算、完成回执、约束解码 Schema | `providers` `client` `structured_output` `telemetry` `errors` `budget` `completion` `json_schemas` |
| `app/storage` | SQLite 仓储（`ProjectStore` 及其混入：结构迁移、导演任务、快照与会话、全文检索、数据库备份）、项目文档 Schema 与兼容迁移、凭据、检索文档编译、附属记录、自动备份、备份位置、实例锁 | `project_store` `sqlite_schema` `director_tasks` `snapshots` `project_search` `database_backup` `schema/` `secret_store` `search_index` `extension_store` `automatic_backup` `backup_location` `instance_lock` `project_service` |
| `app/story` | 故事事实层：长期记忆与完整性、分阶段记忆提取、知识层、世界书、同人 Canon、参考资料、章节时间边界、道具伤势状态机、人物知情边界、权威版本与考据、钩子账本、关系图投影、交锋结构、历史时间与称谓、故事内日期换算、时辰换算与官职核对、给规划和审校看的设定原文、读者提醒、审校证据定位 | `memory` `memory_integrity` `memory_extraction` `knowledge` `lore` `canon` `references` `temporal_context` `continuity_state` `epistemics` `story_systems` `hook_ledger` `story_graph` `debate` `history` `evidence` `thread_board` `authority_text` `calendar` `clock` `fact_slips` `anchors` `chapter_contract` `chapter_moves` `obstacles` `heard_before` `unexplained` `on_paper` `read_before` |
| `app/planning` | 规划提示词、规划模型与本地降级规划、作者原话整理与开书步骤、现场事件、带日期的分卷节拍表、谜底揭开时机与重复情节检查、写前核对、题材画像与新书模板、叙事策略、规划与路线校验、开写前设定预检、滚动重规划、导演开书规划、本地灵感方向 | `prompts` `model` `genre_profiles` `genre_templates` `narrative_policy` `validation` `route_validation` `preflight` `rolling_replan` `director_planning` `ideas` `plot_paths` `author_facts` `opening` `incidents` `beats` `reveals` `retelling` `volume_checks` `plan_facts` `plan_review` `scenes` `reader_tasks` `price` `standoff` `things` `old_days` |
| `app/writing` | 正文提示词与分层上下文编排、任务提示策略、章节会话、正文规则与续补恢复、去套话、对白演出、多候选选稿、分支试写、文风引擎、写作 Skills、场景卡与作者偏好、写作开关、章节动作参数 | `prompts` `context_builder` `prompt_policy` `chapter_session` `prose` `prose_recovery` `antislop` `dialogue_rehearsal` `candidate_selection` `branch_trials` `style_engine` `skills` `workspace` `craft_settings` `requests` `context_report` `craft_study` `worn_words` `measure` |
| `app/review` | 审计提示词、本地质检、全稿质量分析、分项审校、评分校准、整卷回顾、审校门禁与精修策略、编辑工作流（接纳、修复队列、锁定）、硬契约、模型经验库、证据绑定的章节记忆结算 | `prompts` `local_quality` `manuscript_quality` `focused_critics` `calibration` `volume_review` `editorial_policy` `editorial_workflow` `contracts` `experience_bank` `memory_settlement` `small_issues` `audit_votes` `judge_samples` `second_look` `chapter_edits` `repair_list` `side_by_side` `tightening` `stumps` `look_again` |
| `app/evaluation` | 候选稿机械评测与提示词回归、长篇评测指标、终局窗口、机器味信号与成对盲评 | `candidates` `longform` `flow_trial` |
| `app/director` | 自动导演运行时，见下文“自动导演模块” | `service` `runtime` `chapters` … |
| `app/io` | 旧稿导入、参考与旧稿文件解析、Word / PDF / Markdown / TXT / EPUB 导出（`book_document` 把作品整理成同一种书，各格式只管写文件）、导出前清理、GitHub 私人仓库备份 | `manuscript_import` `file_parsing` `export_formats` `export_cleanup` `github_backup` `github_backup_layout` `github_client` `adaptation` |
| `app/api` | `container`（进程单例、`structured_completion` 门面、章节查找 / 受管保存 / 检索附加 / 上下文快照等跨路由回调、导演接线）、`schemas`（HTTP 请求契约）、`routers/*`（每个产品区域一个 `create_*_router` 工厂） | `container` `schemas` `routers/` |
| `app/main.py` | 应用工厂：生命周期（实例锁、导演租约清理、定时备份）、静态资源挂载与按固定顺序注册路由 | — |
| `app/entrypoints` | 统一服务进程、日志和浏览器健康检查入口；Windows 桌面端窗口与托盘图标 | `server` `desktop` |
| `app/demo` | 首启演示作品《渡口灯》 | — |

项目文档中规划、评分校准样本和写作 Skills 三部分的**数据形状**（默认值与归一化）放在 `app/storage/schema/`，功能模块从那里导入，从而保证存储层不依赖功能层。归一化只补默认值、清理已知字段，旧版本或新版本写入的未知键原样保留。

### 请求流程：写一章（手动）

1. **章节计划**：`features/planning/planning.js` → `POST /api/chapter/plan`（`api/routers/planning.py`）→ `planning.prompts.CHAPTER_PLAN_PROMPT` + `story.epistemics` / `story.temporal_context` 渲染当前章之前的事实 → `container.structured_completion` → `llm.structured_output`（JSON Schema 约束、有界修复）→ `planning.validation` 校验。
2. **生成正文**：`features/writing/generation.js` → `POST /api/generate`（`api/routers/generation.py`）→ `container._attach_indexed_retrieval`（`storage.project_search` 检索 + 写作 Skills）→ `writing.context_builder.build_prompt` 分层编排（世界书、Canon、知识层、记忆、钩子债、经验提示、Skills、预算裁剪）→ `container._prepare_prose_build`（稳定前缀、`llm.client.validate_context_budget`）→ `llm.client.chat_stream` SSE 流；`writing.prose_recovery` 负责截断续补，`writing.antislop` 局部改写套话 → 候选稿回到浏览器，不直接覆盖正文。
3. **审校**：`features/review/editorial.js` → `POST /api/chapter/audit`（`api/routers/editorial_audit.py`）→ `review.local_quality` 本地检查 + `review.focused_critics` 分项审校（或 `review.prompts.AUDIT_PROMPT` 单次审校）→ `story.evidence` 按编号取回证据原句 → `review.editorial_policy` 门禁；可选 `POST /api/generate` 修订。
4. **接纳与记忆**：`POST /api/chapter/accept`（锁定正文、`review.editorial_workflow`）→ `POST /api/chapter/memory`（`story.memory_extraction` 分阶段提取）→ `POST /api/chapter/memory/apply`（`review.memory_settlement` 证据绑定结算、`story.hook_ledger` 钩子账本、`review.experience_bank`）→ `container._persist_managed_project` → `storage.project_store.save`（乐观并发、章节版本、检索投影）。

### 请求流程：自动导演

1. `features/director/director.js` → `POST /api/director/start`（`api/routers/director.py`，请求契约 `director.requests.AutoDirectorStartRequest`）→ `director.control` 创建任务（`storage.director_tasks`）→ `container._launch_director` 在后台启动 `director.runner`。
2. `director.runner` 持有任务租约，按阶段分派：`incubator`（`planning.director_planning` 开书骨架、人物卡、世界书）→ `master`（全书圣经、分卷契约、分卷蓝图）→ `volumes`（先由 `planning.beats` 排好每章的日期和事件，再逐章生成路线，`planning.route_validation` 校验）→ `chapters`。
3. `director.chapters` 逐章循环：`container.chapter_plan`（末尾由 `planning.plan_facts` 对照前文核对计划）→ `director.prose`（分场提示词、`writing.dialogue_rehearsal`、`writing.candidate_selection`、`writing.antislop`，模型调用经 `director.service.chat_stream` 延迟解析）→ `container.chapter_audit`（严重问题经 `review.second_look` 复判）→ 修订 → `director.final_fixes` 改正过审稿里剩下的矛盾 → 锁定 → `container.chapter_memory` + `review.memory_settlement` → `planning.rolling_replan` 微调后续路线；每步写检查点，可暂停 / 恢复。
4. 全书完成后 `director.refinement` 按定稿门禁（`review.editorial_policy`、`review.manuscript_quality`）逐章精修，收敛停滞时以 `needs_author` 停下。前端轮询 `GET /api/director/tasks/{id}` 显示进度。

### 自动导演模块

`app/director/service.py`（原 `app.services.director_runtime`）只保留公开导入面：`create_director_runtime`、`DirectorDependencies`、`DirectorRuntime`、`DirectorControlError`、`TaskStoppedError`、`run_while_running` 等从这里导入。实现位于 `app/director/`：

| 模块 | 职责 |
| --- | --- |
| `common.py` | 常量、`DirectorDependencies` / `DirectorRuntime` 数据类、错误类型与纯函数（`_craft_overrides`、`_known_audit_score` 等） |
| `context.py` | `DirectorContext`：各模块共享的命名空间 |
| `state.py` | 任务保存与续租、事件、规划债 / 质量债及其对账 |
| `support.py` | 章节记忆结算与补提取、经验库、钩子账本、滚动重规划 |
| `prose.py` | 正文生成：分场紧凑提示词、对白演出、去套话、关键章多候选、证据段落局部修补 |
| `refinement.py` | 全书 AI 精修与收敛判断 |
| `incubator.py` | 灵感孵化任务与开书阶段（骨架、人物、世界书） |
| `master.py` | 全书规划与分卷逐章路线阶段 |
| `chapters.py` | 逐章“写作 → 审计 → 修订 → 锁定 → 记忆结算”循环 |
| `runner.py` | 任务执行器：租约心跳、阶段分派、暂停 / 失败处理、启动 |
| `control.py` | HTTP 侧控制：启动、按规划续写、精修、查询、暂停、恢复 |
| `runtime.py` | 按依赖顺序安装上述模块并组装 `DirectorRuntime` |
| `requests.py` | 启动、精修、按规划续写的请求契约（路由与导演共用，导演不导入 `app.api`） |
| `service.py` | 公开导入面与测试替换点 |

每个模块提供 `install(ctx)`，在 `DirectorContext` 上定义并注册自己的闭包；后安装的模块从 `ctx` 读取先安装模块的函数。外部依赖仍通过 `DirectorDependencies` 延迟绑定。`chat_stream`、`chat_once`、`run_structured_completion`、`_director_candidate_gate_failures` 和 `repair_incomplete_memory` 每次调用时都从 `app.director.service` 模块属性解析，因此测试对该模块的 `monkeypatch` 仍然生效。编辑路由用同样方式处理 `editorial.repair_incomplete_memory`。

用量归属：任务执行器启动时把调用绑定到作品（`bind_scope`，包括恢复的任务）；逐章循环和全书精修把每一章的写作、审计、修订与记忆结算包在 `usage_scope(project_id, chapter_id)` 中，按章统计费用。

分场紧凑提示词与主正文提示词使用同一组渲染函数：本章 `debate` 交锋结构（`render_debate_for_prompt`），以及有 `story_date` 时的故事内时间（`app.story.history.render_story_date`）。两者中的明确数量计入本段允许使用的数字。普通章节两者都为空，提示词不变。

### 服务与 HTTP 绑定

章节审校、记忆结算与规划是自动导演和 HTTP 共用的业务流程，放在功能包里：`app/review/audit_service.py`、`app/review/memory_service.py`、`app/planning/service.py`。它们用 `app/core/routing.py` 的 `RouteTable` 声明路径，用 `ServiceError(status, detail)` 表达调用方可见的失败，不导入 FastAPI；`app/api/routers/binding.py` 把路由表绑定到 FastAPI，并把 `ServiceError` 转成 `HTTPException`。新增此类流程时同样先写服务，再在 `api/routers` 里绑定。

## 前端目录

| 路径 | 职责 |
| --- | --- |
| `static/js/core/namespace.js` | 最先加载：定义 `window.Inkforge` 与 `Inkforge.register(name, api)` |
| `static/js/core/theme.js` | 主题偏好，在 `<head>` 中同步加载 |
| `static/js/core/state.js` | 全局状态、`api()` / `toast()`、项目归一化、后端兼容检查（`REQUIRED_API_SCHEMA`）和共享 UI 基础 |
| `static/js/core/project.js` | 作品加载、收集、保存与章节渲染 |
| `static/js/core/stream.js` | SSE 解码与完成回执校验；提前 EOF 不标记成功 |
| `static/js/core/dialogs.js` | 新建 / 重命名作品与删除确认窗口 |
| `static/js/features/settings/` | `model-settings.js` 模型与服务设置、`usage.js` 用量与费用（`window.inkforgeUsage` / `Inkforge.usage`） |
| `static/js/features/planning/` | `planning.js` 全书 / 分卷 / 单章规划、`preflight.js` 开写前设定预检、`wizard.js` 新书向导 |
| `static/js/features/writing/` | `generation.js` 提示词预览与正文生成、`workspace.js` 场景与作者偏好、调用统计、候选评测、`branches.js` 分支试写、`prose-field.js` 按段排版的正文编辑、`manuscript.js` 正文页与候选稿的显示 |
| `static/js/features/story/` | `resources.js` 资料 / Canon / 知识图谱 / 人物卡 / 世界书、`memory.js` 故事记忆、`story-graph.js` 关系图与时间线、`history-debate.js` 交锋与时代称谓 |
| `static/js/features/review/` | `editorial.js` 审校 / 修订 / 接纳、`governance.js` 契约 / 权威 / 专业工作台 / 项目体检、`calibration.js` 评分校准、`volume-review.js` 整卷回顾、`look-again.js` 写好的章从头再查一遍 |
| `static/js/features/director/` | `director.js` 自动导演、自动精修与灵感孵化 |
| `static/js/features/io/` | `export-panel.js` 导出面板、`manuscript-export.js` 作品导出、`export-cleanup.js` 导出前检查、`manuscript-import.js` 旧稿导入、`github-backup.js` GitHub 备份 |
| `static/js/features/storage/` | `versions-backups.js` 版本历史与备份恢复中心 |
| `static/js/features/evaluation/` | `evaluation.js` 质量评测面板 |
| `static/js/features/home/` | `home.js` 书房首页、封面、目录与页面切换（`Inkforge.home.showView`） |
| `static/js/features/onboarding/` | `onboarding.js` 首启欢迎页与上手清单 |
| `static/js/bootstrap.js` | DOM 事件绑定和应用启动（最后加载） |
| `static/css/base/` | `tokens.css` 颜色令牌（唯一允许出现颜色值的文件）、`layout.css` 重置 / 控件 / 通用卡片、`components.css` 统一视觉层、`shell.css` 应用外壳、`sheet.css` 弹窗 |
| `static/css/features/` | 每个功能一份样式 |

脚本使用经典浏览器全局作用域以保持无构建工具运行，加载顺序由 `static/index.html` 明确规定。样式顺序为 `base/tokens → base/layout → 工作区功能样式 → base/components → base/shell → 较新的功能样式 → base/sheet`，与重构前的层叠顺序一致；新增功能样式放在 `base/components.css` 之后。所有 `/assets/...` 地址都带 `?v=<APP_VERSION>`。

### 前端命名空间约定

`static/js/core/events.js` 在命名空间之后加载，提供 `Inkforge.events`（on/off/once/emit）与 `Inkforge.store`。核心代码在共享状态变化处发事件：`project:loaded`、`project:changed`、`project:saved`、`chapters:rendered`、`chapter:selected`、`director:task`。功能模块需要随这些变化刷新时，订阅事件而不是被核心直接调用；切换章节统一用 `Inkforge.store.selectChapter(id)`。

- 不改为 ES 模块，也不引入打包工具。`static/js/core/namespace.js` 是第一个加载的脚本，定义 `window.Inkforge` 和 `Inkforge.register(name, api)`。`register` 会合并到同名条目，并返回该条目。
- 功能文件在末尾注册自己的公开函数：`Inkforge.director`、`Inkforge.planning`、`Inkforge.wizard`、`Inkforge.historyDebate`、`Inkforge.usage`。原有全局函数和 `window.inkforgeUsage` 继续保留，以兼容现有调用。
- 新代码跨文件调用时，优先使用 `Inkforge.<feature>.<fn>()`。只在文件内部使用的辅助函数不注册。
- 新增脚本时在 `index.html` 中带 `?v=<APP_VERSION>` 引用，并放在 `namespace.js` 之后。

### 开写前设定预检与“规则不绑定作品”

`app/planning/preflight.py` 在开写前检查“设定 × 世界书年表 × 人物卡 × 逐章路线”：本地规则（路线故事年份对人物 `born/died/enters_year` 与 `active:false`、`governance.era_terms` / `banned_phrases`、核心构想与近期焦点中的起始年份对常驻世界书条目年份）加一次结构化模型调用（`PREFLIGHT_SCHEMA`，只报材料之间的真实矛盾）。结果 `{ok, high_count, conflicts, warnings, checked_at, volume_id}` 存在 `project.planning.preflight`。入口：`POST /api/projects/{id}/preflight`（`api/routers/preflight.py`，前端在“AI 拆解本卷”保存后自动调用）；`director.control` 的按规划续写在启动前运行预检，存在 high 冲突时返回 409 `{code:"preflight_conflicts", preflight}`，请求带 `ignore_preflight: true` 才跳过。模型失败只追加警告。

校验器（`planning.validation`、`planning.route_validation`、审校去重停用词等）不得内置任何作品的人名、地名、朝代或年份：时代判断只读作品数据（`story.history` 的 `extract_years`、`plan_character_conflicts`、`plan_era_term_conflicts`），需要忽略的人名由 `character_name_bigrams(project)` 从人物表推导；现代词表只描述“现代”，并受 `governance.pov_modern_allowed` / `term_allowlist` 约束。`tests/test_v037_preflight.py` 扫描 `app/`（不含 `app/demo`）确保早期作品的专名不会再写进代码。

## 数据与一致性

1. 浏览器编辑基于 `updated_at` 做乐观并发控制。
2. SQLite 在同一事务内比较版本、保存项目、章节版本和检索投影。
3. 正文接纳后按正文哈希创建记忆提交。
4. 修改已结算章节会使受影响后缀失效；重建必须按章顺序执行。
5. FTS 是可删除重建的投影，不是权威数据源。
6. 模型调用统计存入独立数据库，不保存正文、提示词、地址或密钥。
7. 模型只有一个 OpenAI 兼容接口（`settings.base_url`），`settings.model` 用于写作类任务，`settings.planning_model` 用于规划、审校、提取与研究（空值表示同一模型）；扩展参数由连通测试写入的 `settings.capabilities` 决定是否发送。模型凭据只进入独立 secrets 数据库；作品、历史版本、上下文快照和自动备份均不持有 Key。
8. 自动导演依赖通过 `DirectorDependencies` 显式声明，由 `app/api/container.py` 以延迟绑定（`lambda: container.chapter_audit` 等）注入，测试替换容器属性即可生效。
9. 数据库恢复只接受备份目录中的合法文件；恢复前创建安全快照，恢复后再次校验，任一步失败都会用安全快照回滚。
10. 定时备份由应用生命周期管理，不依赖作者是否触发某个保存接口；自动备份和手动备份分别轮换。
11. 完整模型请求按输入、输出预留、消息开销和安全余量统一检查。估算明确标记，续补与 JSON 修复会重新计算剩余输出空间；预算不足时保留原始材料并停止。
12. `finish_reason=length/max_tokens` 独立于标点判断。自动导演最多执行 1–5 次接收尝试，默认 3 次；已收到正文进入任务检查点，完成确认后仍须经过原有审校、接纳与记忆结算。
13. 正文流检查点按完整消息与模型生成设置的哈希绑定，同章最多保留 32 个场景回执；首个片段立即保存，后续随片段到达约每 2 秒保存一次，暂停、断线与完成时立即保存。进程突然退出可能损失最近一次保存后收到的片段。章完成后清理；输入变化时不复用旧流回执。
14. 硬约束不按字符截断；Skill 的方法步骤和正反例作为完整单元取舍。上下文快照记录实际注入标记和完整请求预算。
15. 导入任务写入 `project_extensions` 附属表（v0.37 删除的读者报告、发布节奏等旧记录原样保留，不读取也不删除），不进入作品 JSON，因此后台任务不会与浏览器的乐观并发保存冲突；删除作品时一并清理。
16. 审校草稿按 `[P段-S句]` 编号送审，模型返回 `evidence_ids`，本地按编号取回原文；引文依次尝试精确匹配、模糊匹配（相似度 ≥ 0.9）。保存的证据始终是正文原句，并绑定被审稿件哈希，不能拿 A 稿的问题去验证 B 稿。审校分数小于等于 10 时按十分制换算，空分数按问题严重度推算。
17. 章节记忆按“摘要与结算 / 原子事实 / 人物状态 / 伏笔与时间线 / 关系”分阶段提取（`app/story/memory_extraction.py`），章节正文作为相同前缀共享。输出未闭合时，按减半条目上限重新提取，不修补残缺 JSON；可选阶段失败只记警告。遥测按任务类型统计 `length_rate`，超过 20% 时告警。
18. 时代语汇门禁读取 `governance.term_allowlist` 与 `governance.pov_modern_allowed`。后者为空时，根据设定中的穿越、重生、现代人等词推断；开启后，叙述中的现代术语按 1/3 计入，对白中的按原值计入。本书高频短语由已接纳正文自动学习，写入 `memory.learned_fatigue_phrases`（可重建），不再写死在源码中。
19. 全书精修在全稿门禁失败时，优先精修贡献度最高的章节。连续三轮定稿分提升不到 1 分，或未通过项重复出现时，停止重跑，标记 `release_status=needs_author` 并列出原因；作品被人工修改后才能再次启动，也可以传 `force` 强制继续。
20. 正文质量开关集中在 `app/writing/craft_settings.py`，保存在 `project.settings`，自动导演任务的 `config` 可逐项覆盖：`antislop_enabled`、`antislop_max_rewrites`、`antislop_logit_bias`、`candidate_count`（1–3）、`candidate_scope`（key/all）、`dialogue_rehearsal`（auto/always/off）、`critic_mode`（focused/single）、`rolling_replan`、`rolling_replan_window`。作者禁用短语保存在 `governance.banned_phrases`。
21. 去套话（`app/writing/antislop.py`）：禁用词由三部分组成——作者禁用短语（一次也不允许）、通用 AI 套话和本书自动学习的高频短语（各允许出现一次）。llama.cpp 上，先经 `/tokenize` 解析出多字词元，再施加负向 `logit_bias`，单个常用字不受影响。所有服务在生成后只把超额出现的句子连同前后各一句，一次性送去局部改写，再拼回原文；改写仍含套话、长度异常或含换行时保留原句，从不因套话重写整章。手动生成通过 SSE `replace` 事件替换候选稿，候选稿语义不变。
22. 关键章多候选（`app/writing/candidate_selection.py`）：开篇章、末章，节拍表里标为高潮、揭开谜团或收住一卷的章节，以及路线或计划中带“高潮 / 反转 / 卷末”等标记或 `key_scene` 的章节，按 `candidate_count` 生成多份候选。每份候选带不同的变体提示，保证流检查点不会互相复用。先做确定性筛查（篇幅、套话、重复句、截断），再由规划模型两两比较（因果、人物能动性、对白辨识度、新鲜度、计划交付）；呈现顺序按内容哈希交换，以分散位置偏差。全部候选和比较理由写入任务的 `chapter_candidates`。修订时优先按证据局部修补问题段落，只有找不到可定位的证据段落才整章重写。
23. 对白演出（`app/writing/dialogue_rehearsal.py`）：路线中点名的主要人物达到两个或以上时，每人单独调用一次，只能看到自己的档案、声纹样本和截至本章的知情范围。其他人物的 secrets、author_only / private 事实一律不提供。产出的意图、台词与动作作为“对白演出素材”注入正文提示词；与不可知事实共享两个以上四字片段的台词会被拦截。
24. 分类审校（`app/review/focused_critics.py`）：按 ConStory 的五类错误分别审校——人物记忆与能力、事实细节、视角与语气、时间线 / 因果 / 弃坑、世界规则与地理。每个审校器只拿到本类所需的上下文，按块限长；系统提示与编号草稿完全相同，构成可缓存前缀。各类结果合并为原有审计格式，`critic_mode=single` 保留旧的单次审校。
25. 稳定前缀：正文提示词的 system 消息只包含核心协议，同一作品内逐字节不变；按关键词激活的世界书移到 user 消息开头。llama.cpp 请求默认带 `cache_prompt`。
26. 约束解码：`structured_completion(..., schema=...)` 在服务支持时启用 JSON Schema 约束——llama.cpp 用 `json_schema`，vLLM 等用 `response_format.json_schema`——否则仍用 `json_object` 加有界修复。宽松 Schema 集中在 `app/llm/json_schemas.py`，覆盖审校、分类审校、章节计划、分阶段记忆、去套话、候选比较、对白演出和滚动重规划。
27. 道具与伤势状态机（`app/story/continuity_state.py`）：记忆提取新增“道具与伤势”阶段，事件按章节号写入 `memory.item_events` / `memory.injury_events`，必须带可核验证据，重新结算同一章时会先替换旧事件。当前状态由早于本章的事件折叠得出，自动遵守章节时间边界，并注入提示词。审校时做确定性检查：已遗失或已毁坏的道具在没有找回 / 修复描写的情况下被使用，或新伤在最短恢复章数内被写成痊愈，都会报出问题。
28. 滚动重规划（`app/planning/rolling_replan.py`）：每章通过并结算后，根据实际摘要与场景结算，微调后续最多 `rolling_replan_window` 章未写、未锁定路线的 goal / conflict / turning_point / ending_hook。不跨卷，不改卷契约。调整后重新跑路线校验，结果变差则整体还原。字段级差异写入任务的 `replan_history` 和事件日志。哪些地方许改，见 260。
29. 钩子欠账（`app/story/hook_ledger.py`）：章节接纳时把计划中的 `ending_hook` 记入 `memory.hook_ledger`，记录按章节 ID 保存，位置由当前章节顺序重新推导；后续章节的评价同样以章节 ID 为键，因此插入或删除章节不会错位。旧版以章号为键的评价在首次读写时，按记录缓存的 `origin_chapter` 与当前位置之差平移后迁移为章节 ID，超出全书范围的丢弃。超过 `hook_window` 仍未处理的钩子成为钩子债注入下一章，超过若干窗口自动过期；有一章兑现或推进过就了结（见 391）。
30. 模型经验库（`app/review/experience_bank.py`）：只统计证据已核验或本地检测出的问题，`count` 为出现过的不同章节数（`chapter_ids`），同章反复审校不累计；权重按新章节衰减。缺少 `chapter_ids` 的旧记录按原 `count` 补入 `#legacy1…N` 占位 ID（不超过窗口），服务端与浏览器端合并结果一致。提示词只使用固定模板，模型原文只在界面展示。
31. 审校预算：`critic_budget` 为 `auto` 时按风险信号评分，低风险合并为一次审校、高风险运行五个分项审校器，合并审校发现需升级的问题时自动改为全量；`full` / `light` 固定预算。一键创作启动请求可带可选的 `critic_budget`，写入任务 `config` 后仅对本次运行生效。

32. 作者原话优先（`app/planning/author_facts.py`、`app/planning/opening.py`）：开书时把作者写的设定逐句编号，模型只负责归类（人物、世界、规则、日期、谜团），落进作品的文字由程序从原文抄回；模型补充的内容可以增加，不能改写或顶掉原话。之后每个规划步骤都直接带作者原文，不靠上一步的转述。
33. 分卷节拍表（`app/planning/beats.py`）：拆章之前先用一次调用排出每章的日期、事件、必须写到的支线或谜团、读者要弄明白的事和高潮位置，存在 `volume.beats`。程序检查日期倒退、与前卷重复、漏排、高潮挤在最后一章、太多章围着簿册文书或坐着谈话，点名让模型改；还缺的由程序补进合适的章。排表之前先单独用一次调用（`app/planning/incidents.py`）想一批当场会出的事，供排章时挑用。自动导演和“重新拆解本卷”用同一张表；已经写好的章按正文摘要固定，不会重排。
34. 设定原文（`app/story/authority_text.py`）：规划、写前核对和审校拿到的人物卡、关系、世界书和前情都按“和本场戏有关、离现在近”挑选，整条给出，不从中间截断。
35. 写前核对（`app/planning/plan_facts.py`，开关 `plan_facts`）：章节计划定稿前，把计划逐行和已经发生的事、物品台账、日期、伤势对照一次。模型指出的冲突必须同时抄出计划原句和前文原句才算数，然后就地改写那一行；作者锁定的路线只提醒，不改动。结果存在 `plan.review.facts` / `facts_locked`。
36. 严重问题复判（`app/review/second_look.py`，开关 `critic_second_look`）：审校报出的高、中严重度问题，连同它引用的依据和章节合同再判一次；撤回的进 `dismissed_issues`，不扣分。确认的矛盾带着依据进入修订。
37. 过审后的改正（`app/director/final_fixes.py`）：分数已经达标的稿子里如果还有确认过的矛盾，只改那几句再审一次；改后仍达标且矛盾更少才采用。
38. 物品台账（`continuity_state` 的 `place` / `access`）：除了在谁手里，还记放在哪、要怎样才拿得到；规划、写前核对、写作和审校看同一份，和本章有关的排在最前。
39. 读者提醒（`app/story/anchors.py`）：开书时定下几条读者不能忘的事（主角来历、期限、危险），连续三章没提到就提醒写手顺手带一笔；没写到不算缺失。
40. 用滥的动作（`app/writing/worn_words.py`）：最近三章里出现过密的手势和沉默，按次数列给写手，要求换一种写法。
41. 谜底和前卷结果（`app/planning/reveals.py`、`retelling.py`、`volume_checks.py`）：全书圣经给每个谜团定下揭开的章号。写分卷契约、梗概、转折和节拍表时，程序比对文字里有没有提前写出谜底、有没有把前面各卷已经了结的事再写一遍，有就点名重问一次，取问题少的那版；仍然提前揭开的，就把揭开的章号改到这一卷，后面不再揭第二次。
42. 留给后面的事：章节规划能看到本卷后面每一章的安排，写前核对会改掉提前做掉的步骤；与本章人物、物件最接近的几件事写进章节合同的“后面的章才发生”，写手和评审看到的是同一份。涉及谜底的只写谜面，不写答案。
43. 程序能算清的事（`app/story/clock.py`、`app/story/fact_slips.py`）：“辰时末刻与未时三刻差一个时辰”这类差数由程序换算后核对；人物卡写着通判、正文叫成主事也由程序查出。规划阶段把换算结果直接交给模型，写前核对据此改计划，审校把它列成中等问题，过审的稿子也会就地改正。升迁写进时间线或事实后，新官职就不再报。
44. 固定的日子（`app/planning/schedule.py`、`beat_review.py`）：作者写明日期的大事（如八月十八的大潮）由程序排到全书九成处，前面的章按日期均匀铺开，后面留出几章专写后果。节拍表里高潮之后的每一章只收一件事，不把余波挤进高潮那一章。
45. 日期、期限和没办完的活（`app/story/day_count.py`、`deadlines.py`、`matters.py`）：“离六月三十只剩几天”由程序按本章日期算。记忆提取时把谁欠谁什么、做到哪一步、哪天到期、第几夜记进 `memory.matters`，规划、写作和审校读同一份；算错的在计划里直接改正，在正文里列成问题。
46. 正文里的“上回”（`app/story/recalls.py`）：凡是说“上回你问过我”“昨天他送来的”，程序先从前文正文里找最接近的几段原文，审校对着原文判断有没有这回事，而不是对着摘要判断。
47. 不能写反的底（`app/planning/core_facts.py`、`app/story/core_facts.py`）：开书时先列出这本书最容易写反的几条事实和写反的样子（例如“真正的大潮比官历早”），再拿作者原话逐句核对全书圣经。此后规划、章节合同（`grounds`）、审校和记忆提取都带着这几条；还没到揭开章号的谜底只给规划看。什么算秘密由程序定：只有某条谜底里写着的事，或者主角以外的人自己瞒着的事才算；主角自己推出来的危险，读者从一开始就跟着他知道。
48. 整卷通读（`app/planning/read_through.py`）：节拍表和逐章路线写完后各通读一次。程序先列出疑点（时刻与天数算错、期限倒不上、同一样东西交了三次以上、同一场戏写了两遍、标题重复），模型再从头读到尾，指出打架的两句并改写其中一句。两句原文都对得上、改完问题不增加才采用；已经写好的章只读不改；本地模型跳过这一步。
49. 没有人物卡的配角（`app/story/minor_people.py`）：记忆提取的“人物”阶段把没有卡的人记进 `memory.minor_people`（名字、身份、长相、做过的事、首末章）。最早的描述保留；规划时列出已经用过的名字，写作和审校看到与本章有关的几位，同一个名字不会先后变成两个人。
50. 只修一部分记忆（`app/review/memory_settlement.py`）：记忆维修只重跑个别阶段时，没有重跑的阶段（物品、伤势、没办完的活、配角）保留原来的记录。
51. 谜底逐条核对（`app/planning/sides.py`、`answers.py`、`core_facts.py::settle_bible`）：第一步只给模型看作者原话和人物表，问每个人是同伴、受害、对手还是不明，引文能在原文里找到才算；这时不出示谜底，免得被谜底带着走。第二步逐个核对谜底：做事的人写名字、身份和理由，把同伴或受害人写成凶手的回答退回重写一次，仍不行就保留原谜底并提醒作者。
52. 揭开的章号和新人物（`app/planning/reveals.py`、`beats.py`）：谜底的揭开章号按节拍表里真正写到的那一章校准；谜底里才出现的人，由程序安排在揭开之前至少露面一次，身份照谜底写，不点破他做过的事。
53. 相像章节的裁定（`app/planning/repeats.py`）：程序按事件的用词和现场挑出相像的两章，模型逐对写出两章共有的事再判断是不是同一件事；是就改写后一章。只改了几个字的改写退回，第二轮再改一次；人、地方、东西都没换，可是发生的事换了，也算改成了（`told_anew`）。一章里几行都写着旧的那件事，却只改一行的，退回去把几行一起改。
54. 改写不丢（`app/planning/conflicts.py`）：核对类回答按编号找行；编号写短或写错时按引用的原话找，只改了半句时把没引用的半句接回来，抄进来的编号和标签去掉。
55. 先想再答（`app/llm/structured_output.py`）：`think=CHECK` 用于核对和正文审校，`think=PLAN` 用于全书规划、分卷梗概、节拍表、逐章路线、章节计划、写前检查和滚动重规划，设置项分别是 `think_checks` 和 `think_plans`。只在接口有思考开关（DeepSeek、智谱）时生效，思考另外留出输出空间；想到上限或超时还没写出答案，就关掉思考直接回答。
56. 审校跑几次（`app/review/focused_critics.py`、`same_findings.py`）：审校预算选“自动”时，能先想再答的接口只做一次合并审校，不再按风险升级，因为实测它和逐项细审抓到的错差不多，花费约一半；报出的严重问题再由复判确认。逐项细审时，云端接口先跑第一个审校器，其余几个同时跑，共用同一段缓存前缀；修订稿的旧问题复核和新句子检查也同时跑；本地模型仍然逐个跑。几个审校器报了同一处同一个错时保留最重的一条，`also_found_by` 记下还有谁报过。
57. 改稿不许拆台（`app/planning/beat_review.py::owed_cut`、`owed_route_cut`）：通读和裁定重复时，如果改写让某一章丢掉它该写的事（高潮、卷内转折、要揭开的谜底、结局的一部分）超过四分之一，这条改写作废。
58. 害人的人有下场，谜底的章对得上（`app/planning/answers.py`、`reveals.py`）：核对谜底时一并写明每个害人的人最后怎样，结局里没提到的补一句；揭开的章号按全书长短核对，节拍表里挪开三章以上算问题。揭开的那一章排定后，谜底的“怎样揭开”改成那一章真正发生的事；用“重新拆解本卷”手动重排时同样处理。
59. 高潮才带来的后果不提前写（`app/planning/schedule.py::consequences`）：最后一卷的梗概和转折会看到“高潮以后才发生的事”清单，在那之前只能铺垫；梗概提前写出来的，点名重写一次。
60. 开书时模型代写的话也要核对（`app/planning/core_facts.py::project_rows`）：前提和作者意图如果是模型根据设定写的，和全书圣经一起逐句对照作者原文，写反、写错的当场改掉。
61. 每卷动笔前对着正文再读一遍（`app/planning/written.py`、`app/director/chapters.py::_open_volume`）：全书的分卷规划在动笔之前就排好了，写到后一卷时，前一卷的正文往往已经和当初的规划不同。写第一章之前，把这一卷的节拍和路线放在前文摘要、人物现状、东西在哪、没办完的事旁边通读一遍，对不上的按正文改；作者锁定的路线不动，关掉“滚动调整后续路线”时跳过。“重新拆解本卷”同样按已写正文规划，没有写到的章才用原计划。
62. 节拍和路线一起改（`read_through.py::read_routes`）：通读路线时每章的“要发生的事”和现场列在旁边，改了一边就要改另一边，结果同时写回 `volume.beats`，否则写作时节拍会把已经改掉的安排又带回来。更早的卷只用几个字带过，免得长篇后面的卷装不下。每章“不能写”的几条也在通读之列：禁的正是这一章自己要写的事，或者读者早已知道的事，就改这条禁令，免得审校拿它判错。
63. 改稿看着整章改（`app/review/chapter_edits.py`、`app/director/final_fixes.py`）：确认过的问题连同编了号的整章一次交给模型，只回替换的句子；程序放回去，去掉重复写了两遍的句子，引号不成对的改动退回。被退回的稿子错在哪会告诉下一次；过审的稿子里没写到的合同内容补上去再查一次。
64. 改不掉的错不往后传（`app/story/standing_errors.py`）：定稿里仍然留着的矛盾连同正确的说法交给后面的规划、写作、审校和记忆提取，后面的章照正确的写。
65. 一个人两个名字（`app/story/cast.py`）：主角的本名和化名、原身的名字算同一个人，状态、关系、手里的东西记在一张卡上。
66. 新名字不和旧名字混（`app/story/names_apart.py`）：正文里新冒出来的人，名字和已有的人只差一个字时，先换掉再交给审校；规划时看得到后面才出场的人叫什么。
67. 写手只拿到场上的人（`app/story/cast.py::on_stage`、`app/writing/context_builder.py`）：完整人物卡只给本章场景里的人；计划里只是提到、禁止或以后才来的人，一行写明是谁、在哪。
68. 事实逐条作答（`app/story/chapter_contract.py`、`app/review/focused_critics.py`）：合同里“本章不能写错的事实”编成 F1、F2……审校逐条回答正文写了什么、守住没有；写反的单独成为一条问题，照样经过复判。出场的人身上不会变的记号（疤、盲眼、缺耳，取自人物卡的外貌）也在其中，由 `cast.py::fixed_marks` 挑出来。
69. 台账跟着结论走（`app/story/memory_extraction.py`、`matters.py`）：记忆提取的人物、物品、事项三步先看第一步定下的变化，封存、收走、退回不会漏记；每件没办完的事按编号回答办没办完，办完就销账；只有写明“第几夜”“第几天”的数才由程序接着往下数。
70. 长期记忆的检索（`app/story/retrieval.py`）：少见的词权重更高，事实、原文、摘要、关系、事件轮流入选，每段只取最有用的一截，提示词里已经有的不再重复；全文索引用全书里少见的词去搜。章节规划按本章路线检索，并且带着更早各章的提要。
71. 日期写法、写了两遍的句子、拿不动的东西（`app/story/calendar.py`、`app/review/local_quality.py`）：“五月初十二”这类写法在审校前由程序改正；同一章里意思几乎一样的两句连同两处位置一起报出来；写作和审校都要掂量重量和大小。
72. 往事和回查（`app/review/local_quality.py`、`app/writing/lookback.py`）：设定、计划和前文里已有的“三年前”“六年前”不再当成新编的往事扣分。动笔前的前文回查答完模型一次提出的全部查询，并把它的思考带回下一轮；只有第一次请求就被拒绝时才认定接口不支持工具。
73. 先想再写、逐场写（`app/director/prose.py`、设置项 `think_prose`、`scene_writing`）：云端模型默认一场一场写，每一场接着前面写好的正文，说过的话、讲定的事不再来一遍，下一场的内容只告诉它“还没轮到”；每一场动笔前先想清楚人在哪里、几时几刻、数目对不对。本地模型默认整章一次写完。
74. 反复出场的配角补卡（`app/director/recurring_people.py`）：没有人物卡的人到第三个出场的章，由模型只看写到他的那几段正文，写一张标着“自动补的”的人物卡；原话和别名要在正文里找得到才留。几章里其实不是同一个人的不建卡，作者删掉的不再重建。
75. 数目要挣得出来（`app/planning/amounts.py`、`app/story/matters.py`）：某一章要还清、凑齐的钱粮，程序把前面各章写到的进账加起来，不够就列成疑点，让通读的模型在前面的章里补上来处；节拍表、章节计划、写前核对和滚动重规划都按同一条规则。两章之间到期、正文没写过结果的期限，台账会提醒本章交代一句。
76. 通读的改正不被白白丢掉（`app/planning/read_through.py`、`app/planning/custody.py`）：模型指出的矛盾有真凭据、但改写丢了这一章必须写到的事时，带着原因再改一次，最多多读一遍；`must_keep` 里已经写明的事算作写到了，目标不必再重复一次。前面被看住、关押的人，后面没有交代就照常行事，由程序列成疑点；开书核对、通读和写前核对都会查“把早先一件事的数目、死伤当成眼下这件事的”。
77. 记下来的先对一遍正文（`app/story/memory_check.py`）：八步提取完，再用一次调用带着编号的全部记录和本章正文逐条核对，先想再答；记错的人、东西、数目、没做成的事当场改掉或删掉，漏记的要紧事最多补两条。每一处改动都要有一句找得到的正文作凭据，找不到就不动；没有时间、接口出错时保留原来的提取结果。正文里没有写到名字的人被记了一笔，先让模型回答正文怎么称呼他；其实没有这个人，他名下的记录整个删掉。补记的事只收那一句原文里写明的，由两处拼起来的不收。改了什么留在本章结算的 `memory_check` 里。
78. 每天都要做的事（`app/story/matters.py`）：“每夜测一回”“天天去问”这类活，隔了两天以上没有写到，台账会提醒本章带一句：照做了（最多第几夜），还是断了、为什么。
79. 每一场是哪天什么时候（`app/planning/scenes.py`、`app/director/prose.py`）：章节计划的场次多一栏 `when`；和前一场隔了时间，写这一场时先让读者看出时间过去了，隔了一夜以上要带一句中间做了什么。审校复判不再把“从一天跳到另一天却没有交代”当成省写放过。
80. 想到上限还没有答案（`app/llm/structured_output.py`）：先提醒它抓要紧的、重想一次；还不行才改成不思考直接回答。不思考的审校漏得多，不能一碰上限就退回去。
81. 不在原地打转（`app/story/told_often.py`）：同一句话在正文里说了三遍以上（长句两遍以上）就算“已经说过”。写第二场起，先告诉写手哪些事读者已经知道、不必再报；整章里这样的话有六处以上，审校记一条，过审后定点删减一次，删坏了就退回原文。
82. 人说过的来历（`app/story/epistemics.py`、`app/story/memory_extraction.py`）：人物亲口说起自己或别人的来历、年份、职务、经没经手过一件事，真话谎话都按“谁对谁说：……”记下，写在说话人的卡片上，听的人和说的人都算知情，别人不知情；以后再说起时，计划、正文和审校看到的是同一句。
83. 复判不许替正文编理由（`app/review/second_look.py`）：“也许只是那一会儿”“可能另有一回”这类要靠没写出来的情形才说得通的理由，不能推翻审校的发现；说谎、猜测、详略不同，要在正文或资料里看得出来。
84. 主角要有得手的时候（`app/planning/beat_review.py`）：节拍表多一栏 `gain`，写主角这一章靠自己当场办成的一件看得见的事；接连四章没有，就退回去补一件。事件里没写到的不算数，改稿时事件换了，这一栏也跟着作废。
85. 期限到了要有下文（`app/story/deadlines.py`）：规划里定下的每个期限（“三日之内”“改到八月十五”“八月十五前给准数”）都算出是哪一天；到了那天的那一章和它的下一章都没写结果，就列成疑点，交给通读的人补一句。同一个人改了期，以新日子为准；上一卷定的、这一卷到期的也算。
86. 场记通读（`app/planning/traces.py`）：通读时另有一遍专门跟线：一样东西在谁手里、放在哪里，一个约定哪天到期，一条消息谁先知道，一个小人物叫什么，都从第一章跟到最后一章，断了就在合适的章里补上那一步（先改完打架的，再跟线，免得同一处补两遍；刚换过写法的行留到下一遍再看）。节拍里补进去的话，会一起带进这一章的路线。同一个小人物有两个名字的，由程序统一成一个；有人物卡的、两个名字同场出现的不动。
87. 路线不丢节拍里的话（`app/planning/carried.py`）：节拍表写给这一章的事，排成路线时整句不见了，或者点了名的人不见了，由程序补进这一章的“必须保持”。疑点的规则都在 `app/planning/doubts.py`，另加两条：同一样东西在五章以上的转折、章末里反复拿出来用；两章的章名里有同样的四个字以上。
88. 全书最大的危险先告诉读者（`app/planning/danger.py::greatest_danger`）：作者写在最后那个日子上的危险（例如“真正的大潮会早来一个多时辰”），第一卷的必排事项里写明前三章就让读者明白，排到后面的退回重排；它也是隔几章就要让读者想起的第一件事。规划里“不得提前写出……的推算”这类禁令，由程序补上一句：主角心里的推算可以写，只是还没有证实、没有当众说破。
89. 卷目标要落在某一章（`app/planning/milestones.py`）：每卷的目标和卷末状态里写明要做成、转折里却没有一条提到的事，由程序挑出来当作必排事项，写明在哪一天、怎么做成；排了却没在事件里写到的，退回重写。那一章写作时，“非卷末章不得提前兑现卷目标”不再拦着它。
90. 因果通读（`app/planning/causes.py`）：节拍表排好以后，和场记同时多读一遍，逐章写出“这一章变了什么，后面哪一章有人因为它做了本来不会做的事”。没有下文的章、秘密说破以后没人动、两个人忽然从提防变成信任、卷目标没有落地，四种断处当场接上。谁很久没有露面由程序数出来。
91. 读者弄明白的事也只告诉一次：节拍里 `reader_learns` 那一行和事件一起通读，前面几章已经让读者知道的，换成这一章真正的新消息，并且带进这一章的路线。
92. 书写长了照样先想再写（`app/llm/budget.py::room_to_read`）：“上下文预算”只管一次给模型看多少材料。材料每写一章都会多一点，原来思考的长度也从同一个预算里扣，写到二三十章就越想越短，最后一点不剩；现在模型本身装得下多少有文档可查的（DeepSeek：100 万 tokens），思考另算，不占预算。查不到的服务照旧。写出来的正文也另算，见第 506 条。
93. 滚动调整一章一章地过校验（`app/planning/rolling_replan.py`、`route_validation.py::route_issues`）：每写完一章，后三章的路线照已经写成的样子调整。程序自己加进“必须保持”的那一行（“这一章还要写到……”）不算模型写的三条，不会再让整卷判成不合格；每条调整单独校验，不合格的只退回那一条，写明原因，其余照用。
94. 主角有两个名字时，叙述里一直用同一个（`app/story/lead_names.py`）：前面各章旁白叫他什么，后面就叫什么；写作提示里写明，写出来又换了名字的，由程序照前文改回，对白、“原来的某某”和专门说到这个名字的地方不动。第一人称、别人视角的章，或者作者自己写明了叫法的，不管。
95. 占了别人身份的主角，认得原来那个人的都认得他：从作者原文看得出“醒来成了某某”“原来的某某”时，这一条自动列进“不能写反的底”的第二条，规划、写作、审校都看得到。
96. 回忆前文逐句作答（`app/story/recalls.py`、`focused_critics.py::changed_callbacks`）：正文里提到往事的句子编成 R1、R2，每句下面附上前文最接近的原文，审校要写出“正文说谁做了什么”和“前文是谁做了什么”再比；不一样的，合同里照样写错了也算问题。写到前面某一章的日子，也算提到往事。
97. 写前核对不能把该出场的人改没（`app/planning/plan_facts.py`）：几处改法合起来让一个人从这一章里消失，依据里又没有写他死了、走了、被关着，这几处一律不改；换成事实写明的另一个人不受影响。
98. 每章的停法（`app/writing/context_builder.py::_chapter_boundary_contract`、`chapter_boundary.py::last_lines`）：章末结果写出来就停笔，不再补收拾、关窗、听脚步的尾巴；动笔时看得到前三章的最后一句，这一章换一种停法。文笔简报里多一条“人物心里”：每一场至少有一处让读者知道他此刻怕什么、盼什么。
99. 只为垫时间的小动作（`app/writing/worn_words.py::light_touches`）：“顿了一下、看了一眼、应了一声”这一类在最近三章旁白里过密时，按次数告诉写手，同一章里省着用。
100. 要新写出来的数目先算好再动笔（`app/planning/plan_facts.py::settled_figures`）：写前核对的同一次阅读里，把这一章动笔时一定要写、又应当和前面合得上的数目先定下来，写明照哪个已有的数算的；程序核过算式，不对的不收。写手和审校在合同里看到的是同一份，只有数目，算式留在运行记录里（见 334）。
101. 作者写明一个时刻和一段差数时（`app/story/clock.py::clock_shifts`、`shift_slips`），程序把另一个时刻换算好交给规划、写手和审校；计划或正文给同一件事写了两边都对不上的时刻，按算错的时刻处理。只看紧挨着这件事、或者写在别的年份同一天后面的时刻，谁几点出门不管。
102. 前后两场不能演成一样（`app/story/echoes.py`、`plan_facts.py::_repeated_scenes`）：后一场的结果前一场已经有了，写前核对就把它改成承接的下一步；一场写出来又把前面的对白说了一遍（至少三句，隔开六段以上），当场重写这一场；成稿里还有的，按“同一段对话演了两遍”去改后一处。
103. 两章之间没有写的那几天（`app/story/recalls.py::days_untold`）：正文补叙“这几夜”“二十、廿一两夜”怎么样，也要拿前文最接近的原文来比，不能和上一章说好的情形相反。
104. 主角心里那件旧事（`app/story/anchors.py::lead_past`、`past_due`）：从主角卡片上读出故事开始以前压在他心里的事，隔了四章没有碰到，就请规划在本章找一处相像的处境，并写进合同的“人物心里”一项，由审校核对；剧情里要到后面才揭开的不算。读者锚点轮流提醒，上几章提醒过的让到后面。
105. 过审以后，审校引了原句的小错也改（`app/director/final_fixes.py::small_slips`）：和写错、漏写、来回说的地方一起就地改一次，改完再读；大错变多、小错没有变少的稿子不要。同一句写了两遍的，两处各记自己的位置。
106. 每一场都要改变一点什么，每一章都写明“今天办不成会怎样”（`app/planning/prompts.py`、合同的 `stake`）：排队、登记、交差顺顺当当办完不算一场的结果；写手早早让读者看出办不成的后果。
107. 计划里说到“抄下潮时、报了价、点了人数”的，当场把数目写进不能写错的事实（`app/planning/prompts.py`）；作者说过“比官历早一个多时辰”这类话的，写到那件事时，程序把那一天的旧记录和实测该落在哪两个时刻之间一起交给写手（`app/story/clock.py::ClockShift.entries`）。往年记录只写“早官历半个时辰”这种差数、和作者给的差数对不上的，也当作算错（`shift_slips`）。
108. 写前核对知道这一章要让读者弄明白什么（`app/planning/plan_facts.py::_untaught`）：本人一直瞒着的事，安排在这一章说出来，不算冲突，改法把它改没了的不收。写手看到的伏笔用名字，不用内部编号（`app/planning/service.py::_known_thread_actions`）。
109. 全书最大的危险不但要排进前三章，还要讲清楚差多少、那天谁会在那里（`app/planning/danger.py`）：节拍表的 `reader_learns` 里没有写明的，退回去改；改不好，程序照作者的原话补进去；通读改没了的放回来。动笔前再看一次正文：还没有哪一章讲过，就作为“读者要知道”的任务交给这一章，最多两次。模型把“大潮”写成别的叫法，也按作者那一句认得出来。
110. 读者快忘了的事，由提醒改成任务（`app/story/anchors.py::anchor_due`）：五章没有碰到的锚点，每章挑最久的一条写进合同的“读者快忘了”，由审校核对；本章计划里本来就有的、后面几章才第一次讲的、主角自己的旧事（另有规则）不算。其余的仍然只是提醒。
111. 一个要求不能占住一卷（`app/planning/stalemates.py::stalemates`）：同一个人为同一件事不肯让步，在节拍表里超过三章就退回去改。谜底和它带来的转折是同一场事的，不能拆成前后两章（`split_events`）。
112. 作者最后那个日子之前，要有一章写临到跟前的几天（`app/planning/schedule.py::finale_problems`）：前一章离那天超过五天就退回去改。
113. 主角在别人的身体里醒来的书，第一章开头一整场写他怎么明白过来（`app/story/anchors.py::_first_shock`）：先看见哪里不对，不肯信，再核一遍，然后才怕。故事开始以前就换了身份的不算。
114. 模型服务前面的网关等超时（520 到 524）和服务方过载（529）也自动重试（`app/llm/client.py`）。
115. 只管前几章的“近期焦点”到期整段作废（`app/story/focus.py::active_guidance`）：“前三章只推进三件事：甲；乙；丙。暂不揭示丁。”是一条规矩，过了第三章，后面那几截和“暂不……”也一起不再交给规划和写手；写明了后面章号的、说“之后怎样”的照旧保留，存着的原文不动。开书时模型写的焦点没有注明管哪几章的，自动标上“前三章”（`opening_focus`）。
116. 主角那件旧事请过一次以后隔两章再请（`app/story/anchors.py::past_due`）：正文换了说法讲过、程序认不出来时，不会一章接一章地催，也不会把别的“读者快忘了”一直挡在后面。
117. 动笔前回查到的同一段原文只放一次（`app/writing/lookback.py::_material`）。
118. 一场戏想到长度上限、一个字没写出来，不再让整本书停下（`app/writing/prose_recovery.py::receive_prose`）：先提醒“定下三件事就动笔”再写一次，仍然没有，就关掉思考直接写。写正文时思考的上限降到 12000（`app/director/prose.py::PROSE_THINKING_TOKENS`），走丢了一分钟左右就能发现。
119. 漏一个引号不算没写完（`app/writing/prose.py::_prose_looks_truncated`、`close_quotes`）：只看最后一段有没有没合上的；说完的话漏了右引号，由程序补上。模型两次都说写完、收尾标点仍不完整的，补齐后交给审校，不暂停。
120. “没动、没接话、没抬头”这一类用“没做什么”代替反应的写法，最近三章写得太密就提醒写手（`app/writing/worn_words.py`）。提醒写手“读者都记得的”那几句，给完整的分句，不给截断的碎片；单单一个日期不算重复（`app/story/told_often.py::clauses_with`）。
121. 读者要弄明白的事也有自己的一场（`app/planning/scenes.py`、`app/planning/reader_tasks.py`）：章节计划的场次多一栏 `tells`，写这一场让读者弄明白什么；“读者要知道”、最大的危险、主角那件旧事、读者快忘了的事，没有排进任何一场的，动笔前请规划重排一次。二十份旧计划里有三分之二没有排到，初稿就常常漏讲。
122. 写到哪一场，就说清这一场该让读者弄明白什么（`app/director/prose.py::scene_instruction`）：已经写明白的不再提，排给前面的场却没写出来的接着要，最后一场必须补上；要讲的事多的那一场，篇幅也分得多一些（`reader_tasks.py::scene_lengths`），第一章醒来那一场最多。
123. 审校和记忆读到的是计划本身，不是检查留在上面的批注（`app/story/chapter_contract.py::plan_itself`、`app/writing/chapter_session.py::stable_prefixes`）：写前核对改掉的错句以前原样夹在材料里；开书时写的“当前故事弧”有了分卷以后不再给审校看，它不会更新，到第三十章还在说第一卷的事。
124. 书里第一次说到一个日子，要让读者知道那是什么日子（`app/planning/reader_tasks.py::first_told`）：作者定下的日子在这一章的计划里露面、前面的正文又没讲过，就把“谁、为了什么、到那天办不成会怎样”排成这一章的任务。以前第一章收在“六月三十，四十贯，还剩五十七天”，没有说是谁来要钱。
125. 两章之间没人写到的日子也要有交代（`app/story/matters.py::unsaid`）：主角每夜要做的事隔了几夜，期限落在没写的那一天，都进章节合同“还没有交代”，不能再放进“可以留到后面”。
126. 人物明白、断定一件事，要写他凭什么（节拍、路线、章节计划、写前核对、定稿修改各有一条）：凭的东西不够，只写起了疑心。写前核对改这种句子时，依据可以是计划自己的一行（`app/planning/plan_facts.py::_groundless`）。
127. 句子里说的是两个日子之间隔几天，就按那两个日子算，不当成离今天几天（`app/story/day_count.py`）；“六月三十四十贯”“廖三六月三十来”这样连着写的日子也认得出（`app/story/calendar.py`）。
128. 已过审的章节最多改两遍（`app/director/final_fixes.py`）：第一遍改动自己带进来的新错，再改一次；补写漏掉的任务时，只要补进一处就算做到，不逼着改遍它提到的每一处。
129. 通读一卷的路线时，程序先挑出相隔四章以内、停在同一处的章末（`app/planning/doubts.py::_same_endings`），由通读的模型改成停在那一章刚变了的事上；两章都说“第一笔”“第一份”的，也一并指出来。
130. 人物卡写完以后，单独核对一遍“故事第一个场面开始的那一刻谁知道什么”（`app/planning/first_knowledge.py`）：主角要在书里查出来、量出来、被人告诉的事，不再算他开篇就知道；拿掉的记在卡上的 `learns_later`，通读规划和写第一章时照着看。
131. 写分卷契约以前，先定一张全书的尺度表（`app/planning/scales.py`）：计时的东西合多久、路要走多久、工钱多少、反复要算的规律、两套对不上的数每次差多少。它是世界书里一条常驻的硬设定（`source: scales`），规划、写作、审校读的是同一张；作者可以改，也可以停用。旧规划接着写时，动笔前补定一次。
132. 人物卡的背景和现状里，不写书里哪一天发生了什么（`app/planning/author_facts.py::drop_dated_events`）：作者没有写过的确切日子连同那一句去掉，到期的日子留着。
133. 有人物卡的人第一次上场，计划里多一条“读者要知道”（`app/planning/reader_tasks.py::first_seen`，每章最多三个）：他是谁、和眼前的事有什么关系；主角不认得的，先写样子，名字等有人叫出来再用。卡上写着底细的，只提醒，不写出来。主角顶着别人的身份过日子的书，写作模型每一场都读得到这一条规矩（`app/story/lead_names.py::strangers_line`）。
134. 每天做一次的事，跟着它多起来的数（几条、几根、几页）要照天数加（`app/story/matters.py::GROWS`）；一句话里说的是每天变多少，不拿它去核对两个时刻差多少（`app/story/clock.py::_RATE`）；和别的东西比（“比官历早五刻”，前后两句都没有写官历是几时），或者同一句里已经把这两个时刻的差数说对了，也不算错（`_from_elsewhere`）。
135. 整章修改时，同一个错出在几处，解释只在头一处说一次；紧挨着的那一句已经改过，就不再逼着改旁边这一句（`app/review/chapter_edits.py`）。
136. 章节计划的每一场多写三样（`app/planning/scenes.py`、`app/planning/price.py`）：谁先动手、付了什么代价或落下什么把柄、是重头戏还是过场。一半以上的场次写不出代价，或者没有一场是主角先动手的，就让模型重排一次；重头戏约占全章一半篇幅，写手会被告知挡他的人至少再拦一次。前三章里真的写进正文的代价，会列给后面的章，让人来讨、来用。
137. 读者式文学评审的意见（`app/review/literary_review.py`）仍不决定过不过，但它说的毛病，下一章的计划要避开；它出的主意只作参考。
138. 尺度表里一天天在变的数（`app/story/daily.py`）：模型只写起点和每天变多少（时刻、数目、隔几天一回），每一章当天是多少由程序按日期算，写进“日子、期限和没办完的事”那一栏，规划、写作、审校读的是同一个数；排节拍、排路线时看得到从头到尾每十天一行的推算。天天往后推的时刻，走到作者写明的那一天对不上，就保留每天推多少，由程序从那一天倒推出起点（`meet_author`）；两套时刻差多少写错了，退回重写一次，再不对就不收；作者写了两套对不上的时刻而表里空着或只有一套，也退回重问一次，还是没有，程序补一行两套差多少（`gap_line`），头一天只差四分之一，往后越差越大。表里只有官历写的那一套时，换成真正来的时刻，官历写的由两套差多少算出来，因为灯、鼓和量潮的人跟的都是真的潮。两套天天差得一样多，也照样由程序算出官历每天写几时（`steady_line`）；“三刻半”取整数；那一套叫什么，用作者的叫法。到最后还是没有真正来的时刻，就在进度里说明要补。
139. 开书那一刻的所知，每一件都要写明凭什么知道：经历、听说、天天看见、眼前（`app/planning/first_knowledge.py`）。主角刚成了另一个人的书，只收他自己带来的经历和眼前看得见的；那个人的欠账、差事、当地的规矩都记进 `learns_later`，等书里有人告诉他。第一章的人物卡上写的是他那一刻想的事（`first_goal`），不是全书的目标。
140. 谜底定下来以后，回头对一遍人物卡和模型写的世界书（`app/planning/card_answers.py`）：和谜底相反的、同一张卡上自己打架的、世界书和人物卡说的不是一回事的，都要引得出原话才改，改过的再读一遍；做这件事的、看见的、约人的、手里拿着东西的，自己那一份写进“只有本人知道的事”；谜底带进来的新人物，动笔前就有一张人物卡，连他开书那天知道什么一起写，“书中未载”这类话不算写了。卡上只留开书那一刻成立的：“后来才答应”的事从“瞒着”里删掉，他自己瞒着、早已知道的数目，不再写成日后听别人说才知道（`_as_he_stands`）。
141. 各卷的蓝图写完，和谜底、人物卡、尺度表摆在一起通读一遍（`app/planning/volume_agree.py`）：没到章数就漏了谜底的、同一卷里前后打架的、和作者原文相反的、天数钱数算不拢的、让受了伤的人做他做不了的事的、好些天的活写成一天做完的，两边都引得出原话才改；谜底是在哪里、靠什么揭开的，也摆在一起看。改过日子的转折按日子重新排好，改写里带进来的“第几章”去掉。每一卷有多少天由程序算好（`app/planning/schedule.py::span_days`）。支线接着上一卷往下走，不算重复（`app/planning/retelling.py`）；同一个人牵涉两条谜底，结局里只写一次下场。
142. 作者写明欠了多少、哪天到期，尺度表写明一天工钱多少，程序就把三样摆在一起（`app/story/sums.py`）：这笔钱要做多少天工、到期只有多少天，凑不齐的要规划写明钱从哪里来、对方凭什么肯认，没有说得通的来路就写成到期没有还清。一行里写了几个钱数的，只取说工钱的那一个。只给做规划的步骤看。
143. 主角顶着别人的身份过日子的书：别人的“后来才会知道”里不写识破他的来历，除非作者写明要告诉谁；全书要他查清的问题，都列进他自己的“还不知道”（`app/planning/first_knowledge.py`）。
144. 日期给出时令（`app/story/season.py`）：几月是什么节气、冷还是热，写进“日子”那一栏；五月写成冻红了脸、呵出白气，记作小毛病让修订改掉。旧历和公历按日期的写法分开，有自己节令的世界不提。
145. 章与章接得上（`app/story/chapter_boundary.py`）：上一章停在一件马上要办的事上，隔了两天以上，本章要交代后来办了没有；最近三章里有两章的章末在报钱数、期限和天数，本章就不许再这样收尾，离期限不到六天的除外。
146. 前面已经讲明白的旧事、已经发现过的事，路线里再列出来，也不再当作“读者要知道”（`app/planning/reader_tasks.py::known_before`）；主角没有门路知道的，让知道的人当场说出口，旁白不替他说破。
147. 同一章、同一本书只用一种引号，两场相接处同一句话写了两遍的删掉一遍（`app/writing/prose.py`）；整章修改时插进去的句子也照这一章的引号。
148. 代价要当场付出来（`app/planning/price.py::price_note`）：写到有代价的那一场，提醒写手让对方做一个动作、说一句话来拿住它，旁白不出来归纳；最后一场停在一个动作、一句话或一样东西上，不再加一段讲它意味着什么。章节合同也写明：章末结果里解释处境的半句，当场的事写出来就算完成。
149. 天天换时刻的事，写到它的那一场就告诉写手今天是几时、天色怎样（`app/planning/hours.py::hour_note`），不会天刚擦黑就写到半夜才有的灯；章节计划的 when 也照那个时刻写，不写从傍晚到半夜这样一大段。
150. 谜底逐条审核时（`app/planning/answers.py`），理由要在那个人头一次动手以前就成立，不能拿“怕被翻出来”当第一回的理由；一个人做得完的事不添背后指使的人；作者给过认人的记号（某样东西在谁手里，就是谁做的），由程序从原文里找出来，提醒审核的人别把那样东西写丢。人物卡上不添作者没有写的案子。
151. 写故事圣经以前，先单独把旧事和谜底想一遍（`app/planning/affair.py`）：谜底和主题、结局、人物弧一口气写出来时，常常随手拿最近的人顶上，头一回动手没有理由，旧事和要来的大事也不相干。现在有一次调用只想这一件事：先想三套完整的解释，按同一把尺子比（一件旧事说通全部谜团、理由在头一次动手以前就有、先用人物表里的人、作者给的认人记号讲得通、作者写过的细节都有着落、揭开时逼主角选一样），挑一套。故事圣经照抄谜底，只定在第几章揭开；逐条审核时把这件旧事一起给审核的人看。作者没有留下谜团的书跳过这一步；失败了就照原来的办法，由故事圣经一起定。
152. 每一卷的契约和执行清单也先想再写：一卷要做成什么、卷末剩下什么，由契约说了算，以前这一步不加思考直接写出来（`app/planning/director_planning.py`）。执行清单里还有哪一条提前说出谜底，就删掉那一条（`app/planning/volume_checks.py::without_leaks`），删不得才把谜底挪到这一卷；只提到谜底带进来的人姓甚名谁、做什么差事，不算说破，他总要先露面。
153. 谜底在第几章揭开和主线在哪一天说破要是同一个时候：程序把作者定的日子摊到全书的章数上（`app/planning/schedule.py::chapter_days`），写圣经、审谜底、拿圣经对原文、通读各卷时都看得到大约是哪一天。分卷通读最多三遍，后一遍先看前一遍改过的错在别的行里还有没有；“人量得准不准”和“两套数差多少”分开写，通读的人不会把一样改成另一样。
154. 开书第一页（故事骨架）先想再写，而且不替作者回答他留着的谜（`app/planning/opening.py`、`app/director/incubator.py`）：人物卡、世界书、故事圣经都从这一页长出来，它一口气写出来时顺手编了凶手、幕后的人和原文没有的刑罚，后面几步都照着写。现在先把作者原文归类，再把“作者留着没有说的”列给这一步看，只许写它什么时候逼到主角面前，不许写答案。全书规划定下来以后，作品里的“结局方向”换成规划的结局。
155. 谜底的人和下场（`app/planning/affair.py`、`app/planning/answers.py`）：作者写成清廉、守信、有苦衷的人也可以做错事，但为的要是他看得比自己还重的那件事，别的办法先试过，事后心里过不去。同一件事（撕页、约人、推人……）在几条谜底里写成了两个人做的，程序看得出来，叫审核的人再定一次。做了这件事的人最后怎么样，先单独想好，结局照它写。
156. 那件事留在他身上、旁人看得见却说不出缘故的一处样子，写进他人物卡的“习惯动作”（`app/planning/card_answers.py`）：读者早早就看得见，到揭开时才明白。
157. 写手到全书后段才看得到结局（`app/planning/model.py::ending_known`）：结局里写着是谁做的、他怎么样了，前面的章节读过它，笔下就会漏出来。排章节计划的一步仍然看得到。
158. 做这件事的人为什么这样做，跟着谜底一直走到底（`app/planning/answers.py::reasons_of`，规划里的 `master.reasons`）：为的是什么、先试过什么别的办法、为什么觉得没有路了。以前单独想旧事时想好了，逐条审核一改别的谜底就全丢掉，人物卡上只剩一句“怕旧事翻出来”。现在只有换了做事的人才丢；它写在那个人“瞒着”的最前面，揭开它的那一卷、每一章的计划都看得到，写手看不到。
159. 自己做过的事，不会“后来才听说”（`app/planning/card_answers.py::_without_known`）：“后来才知道”的每一行也编了号，和谜底对的那一步要挑出这个人其实早就知道的，由程序删掉。第二遍再说一次他做过什么，不再写进卡里。
160. 主角自己肯不肯说出口的那件旧事，初定在全书前半的，程序提醒审核谜底的一步往后放（`app/planning/answers.py::_doubts`）；从前的事要用从前留下来的东西来证明，高潮那一刻揭开的只能是一句话、一样东西就说清楚的。
161. 尺度表挪到最前面定（`app/director/master.py`）：先有工钱、日子、路程，才想旧事、写故事圣经。以前圣经写在它前面，不知道四十贯要做八百天工，就让一个刚认识的人预付了事。圣经的输入里有整张表和程序推算好的数，提示词写明大债怎么还才说得通，还不上就写成到期没有还清。
162. 作者的数目不许被表改掉（`app/story/clock.py::loses_shift`，`app/planning/conflicts.py`）：“一个多时辰”就是比一个时辰多，尺度表写成正好八刻的不收；每一道核对给出的改写，凡是把作者写的差数换成范围以外的数，程序一律不采用。
163. 写着的和真的差多少，头一天就差那么多的，由程序改成一天天越差越大（`app/story/daily.py::made_to_grow`）：天天都差那么多，天天靠它过日子的人早就看出来了，用不着谁去量。作者写明年年一样、天天一样的不动。
164. 结构化输出没有通过检查时，把上一次的答案一起交回去，只改说到的地方（`app/llm/structured_output.py::_asked_again`）；以前只说错在哪里、叫它重新从头作答，好的部分也跟着重写，越写越错。读不出来的、太短太重复的，仍然从头写；上下文放不下旧答案时也从头写。“上下各一刻”这类说法不再当成没有写死。
165. 一卷的转折每条写明几月几日，这一卷要揭开的谜底每一个都要有一条转折写到（`app/planning/volume_checks.py::undated_notes`、`unanswered_notes`），缺了就点名补一次。
166. 要连着做好些天才成的事（作者写“必须连续……至少多少天”的）成了必排事项 W（`app/planning/long_work.py`）：至少两章正面写他怎么动手、头一回错在哪里、后来换了什么办法，只在最后一句说“做满了”不算；模型没有排够，由程序补到合适的章。
167. 到期要交的钱早早就到手、后面又没有出过事的，节拍表的检查会点名（`app/planning/long_work.py::early_money`）：到期那天没有悬着的事，读者就不用往下看了。
168. 谜团有四条以上、又全排在后半本揭开的，审核谜底的一步要挑最小的一条放到全书三分之一到一半的地方（`app/planning/answers.py::_nothing_early`）：前半本也要有一个答案，说破的同时带出一个更大的疑问。
169. 人物卡的“和别人”也写开篇那一天的关系（`app/planning/first_knowledge.py::_ties`）：以前写的是全书走完以后的关系，写手从第一章就照着“已经信了他”去写；主角顶着别人的身份时，没见过的人不写成旧识。
170. 两三卷的短书，第一卷就要正面动手做读者翻开这本书想看的那件事，真正挡着主角的人也要在这一卷露面、先动手（`app/planning/first_volume.py`）：契约、梗概和执行清单三步都写明欠什么，漏了就点名补，“不能写”里禁着它的也点名改掉。
171. 作者写“必须……才……”的长活（`app/planning/long_work.py::needed_work`）在短书里从第一卷开始做，不等哪一卷的目标里写到天数；自己会来的长日子（围城、下雨）仍然跟着写到它的那一卷。
172. 主角“没跟任何人说过”的旧事自动成为一条谜团（`app/planning/author_facts.py::_untold`）：以前看模型想不想得起来，五次里有两次整本书没有人安排过这件事。
173. 他会不会说出口、肯不肯做，不是谜，是选择（`app/planning/reveals.py::TORN`）：没有线索可埋，前面的卷里要写他当场为难一回，还没有下决心；它的答案不算漏底。
174. 作者让两边各说各的数（报上去的、活人嘴里的）不算秘密（`app/story/core_facts.py::both_claimed`）：当面说、当面争都可以，留到后面的只是坐实它的那一样东西。以前整条当成谜底禁着，知道实情的人二十章里不许开口。
175. 揭开以前只露半面（`app/planning/reveals.py::seen_too_soon`、`still_secret`）：同一句里写到谜底点名的人，又写到他做的那件事、藏的那个地方，就算让人当场看见了谜底，节拍表的检查和通读都会点名；通读的模型看得到还没有揭开的谜底和各自的章数，改成有人护着、躲着、说法对不上。
176. 拿去顶债、换人的东西，要是对方用得上的（`app/story/sums.py`）；当众说破了是谁做的，当天就要有人来拿他、问他，或者改成只对主角一个人说（通读各卷的第 7 条）。
177. 天天都来的那一样，名字里不带日子（`app/story/daily.py`）：“八月十八大潮到来时刻”写在五月的章节里，写手以为说的是八月。
178. 规划和写新的一章时，把读者刚读完的两章全文一起给模型（`app/story/near_text.py`）：以前只看得到上一章最后几百字、五章摘要和零散的记忆，人物彼此的态度、没说完的话、已经用过的手势和比喻都接不上。这两章的摘要和检索到的片段就不再占地方；上下文预算不到 40000 时不带，设置里可以关掉（`near_text`）。
179. 审校旁边多坐一位“记性好的读者”（`app/review/focused_critics.py::NEAR_CHECKER`）：手里只有前两章全文和这一份草稿，专挑接不上的和又讲一遍的。账本里只有当时觉得值得记的，他记得的是那一页纸；和原文一字不差的句子由程序先挑出来给他（`near_text.py::copied_from`）。他没有答完时，别的审校照样算数。
180. 全书的结局只留一份（`app/planning/ending.py`）：分卷通读时改过的那一份写回故事圣经；高潮以前已经说破的真相不在结局里再说一遍；写着“当天、当夜”的句子挪到那一天后面。以前两份各写各的，同一笔债一处撕了、一处还欠着。
181. 谜底改在哪一章揭开，以节拍表为准（`app/planning/reveals.py::with_reveals`）：以前通读的模型看到的还是故事圣经里的章数，把该说破的那一章又改成了“没有说出是谁”。该揭开的那一章写成不肯说、只说到一半，节拍表的检查会点名（`beat_review.py::_withheld_answers`）。
182. 一卷的目标只把没有人管的那几句派下去（`app/planning/milestones.py::unplaced_goals`），派到高潮以后的也点名挪回去：以前整段目标交给最后一章，那一章就成了清单。
183. 通读改一章时，这一章欠着的任务丢了一个分句也不行（`beat_review.py::_robbed`）：“把余债的账页撕了”只是结局里的几个字，却是一个人的全部下场。
184. 一条谜底说破了，读者就知道另一条问的是谁，两条一起揭开（`app/planning/answers.py::told_by_another`）：作者写明“东西在谁手里，就是谁约的人”时，两条隔着十几章，中间的人物只能装作不知道。
185. 一场戏里人物都在说话、却一个引号也没有（`app/writing/prose.py::bare_speech`），这一场重写一次：试写时四章里出过一场，审校照样给了 92 分。
186. 互相不等的几件事一起问（`app/llm/together.py`）：一章写完记账的八步，先问摘要和结算，其余七步同时问；对白排演时几个人物也同时问。云端接口才这样做，本地模型仍然一件一件来。
187. 撤回一条意见的理由，再请一位没有参与的读者来看（`app/review/second_look.py::APPEAL_TASK`）：复判要在一口气里判断又说明理由，就会替写错的地方圆过去（“两夜可同报一时辰”）。第三位只看这条理由站不站得住，两票定去留。拿 16 条旧的撤回试过，该恢复的 6 条认回 5 条，原来只有 2 条。云端接口才多问这一次。
188. 照字面读不通的地方，另外有人一句一句地读（`app/review/page_reading.py::PAGE_TASK`）：第一稿按段落分成几段，一段一位读者，手里没有设定，只看这几页纸，专挑东西换了手、坐着的人又坐下、答的不是问的、数目前后不一。拿 8 章旧稿试过，每章挑出五六处，几乎都是真的，以前的审校都漏了（“十六后头直接是十九”，下一句却写少了三页）。这些像校样上的记号：只扣一点点分，不决定过不过审，过审以后一起改掉。第一章也读；云端接口才请，设置里可以关掉（`proof_pages`），审校预算选“轻量”时不做。
189. 写到历书、旧簿的一页时，挨着的两天各是几时也由程序算好（`app/story/daily.py::beside`）：只给当天的数，写手就把初四和初六写成同一个时刻。
190. “一个多时辰”定下来最多是一个半（`app/story/clock.py::A_BIT`）；头一天差“0.5 刻”算作一刻，不退回重写（`daily.py::_figure`）；表里自己写了差多少，几时来就跟着它倒推。以前退回时附的例子被照抄，潮水早来了快两个时辰。
191. 做了那件事的人，平日里看得见的样子不带出认人的记号（`app/planning/card_answers.py::_harmless`）：作者写明“另外半块在谁手里，就是谁”，人物卡却让他从第一章起就摸腰间那半块牌。
192. 有一样东西人人照着用、其实和真的对不上，世界书里写明为什么一向没有人说破（`app/planning/affair.py::silence_entry`）：不写，读者第三章就会问，怎么只有主角一个人看见。这一条和从前的事一起想好；以前只在写世界书的时候顺口要一句，那时还没有人想过这件事，模型每次都漏。
193. 局部修改做完，再请一位头一次读的读者，只从每一处改动的前五句读到后五句（`app/review/page_reading.py::SEAM_TASK`）：过审后的一次小修改让不爱说话的老人自己报了姓名来历，没有动过的下一句还写着“没应，也没否认”。原来写的和现在写的一起给他看，删掉的句子留下的接缝也看得到（`changes`）。改坏的地方和别的矛盾一样算数，所以改坏的一稿不会被收下。
194. 补一个人是谁，借旁人叫他的一声、他手里的家什带出来，不让他自己报姓名、报来历：定稿编辑（`app/review/chapter_edits.py::EDIT_SYSTEM`）和“书里头一次写到谁”的那句任务（`app/planning/reader_tasks.py::first_seen`）以前都说“他自己报了名”，写手照着写了。
195. 为一件差事来的，离开以前要写到这件差事怎么样了；带着秘密、刚吃过亏的人，把要紧的东西亮给生人看要有理由（`app/planning/prompts.py::CHAPTER_PLAN_PROMPT`）：试写时他去抄记录，碰上别的事，抄没抄成再也没有提；又在被人推下去的地方，头一句就把那块牌上的字告诉了守台人。
196. 校读改动时看出来的，是改动带出来的还是原来就有的，分开算（`app/review/page_reading.py::WAS_THERE`、`app/story/evidence.py::SEEN_LATE`）：原来就有的不扣分，也不算改坏了，只换来多改一遍。不分开，越细心的读者越会把改好的一稿挡回去。一次改好五处、弄坏一处的，先把弄坏的那一处补上再比（`app/director/final_fixes.py`），不整遍作废。
197. 估一章大约落在哪一天，以作者定死的最后一天为准（`app/planning/schedule.py::day_in_volume`）：高潮以前匀一段，高潮以后匀一段。以前整卷平均，第 28 章“大约八月十六”，排在第 27 章的大潮（八月十八）前面，通读的模型就把塘塌以后的认罪挪到了塘塌以前。
198. 照章数估出来的日子不是凭据（`app/planning/volume_agree.py::_kept_day`）：通读拿它去换一件事原来的日子，差一个星期左右的，原来的日子留着；原来没有写日子的，也不许凭它添上去。真改了日子的，“不能写”里写着同一个人、同一天的那一行跟着改（`_moved_days`），以前那一行还守着旧日子，后面的检查又照它改回去。
199. 能认出一个人的东西露了面（另外那一半、只有他才有的），在场的人当场就会问（通读各卷的第 7 条）：试写时对方拿出半块牌逼主角还债，主角手里正有另外半块，却没有问是谁给他的。
200. 逐场写的时候，动笔前先想清楚谁站在哪里、谁手里拿着什么、要用的东西在哪里（`app/director/prose.py::HANDS_NOTE`）：校读挑出来的毛病有一半是东西换了手。用不着的收起、放下就不写，写了就算数。
201. 故事从哪一天开始，也是定死的日子（`app/planning/author_facts.py::opening_day`）：整理设定的模型三次里有一次嫌它“不算事件”，没有列进去，全书的时刻表就从第二个日子算起。设定里写着“故事从……开始”而没有列出来的，由程序补上；旧作品继续时补一次（`app/planning/opening.py::with_opening_day`）。
202. 两张历表的差距往前也推得到第一天（`app/story/daily.py::_amounts`）：表里只写了六月底和八月十八两天差多少，前十五章讲的全是这个差距，却查不到数。时辰、半个时辰、半刻先一律换成刻再比（`_as_quarters`），以前“半刻”到“一时辰三刻”因为单位不同整行退回，写手抄了退回时附的例子。
203. 大纲定稿以前，请一位什么规矩都不知道的听众从头听一遍，专问他过不去的地方，再由作者位置上的一次调用把答复写进大纲（`app/planning/plan_questions.py`）：知府凭什么信一个书手，巡使拿到了把柄为什么不抓人，夜盲的孩子怎么看见两半牌对上。别的核对都是拿大纲去对设定、对日子、对它自己，没有人站在一场戏跟前问读者会问的话；等到第二十章再问，已经没有地方可改。问两遍，第二遍带着上一遍的问答，答得站不住的可以再问。
204. 一次交回来的改动一起改（`app/planning/comparisons.py::with_sentences`）：大纲按句子编号，改动一处一处写进去，前一处多出一个分号，后面的编号就全错位，原来的句子被挤掉。圣经、分卷、人物卡三处都走这一条路。
205. 同一个缘故在一卷里只写进一行（`app/planning/plan_questions.py::said_once`）：老人为什么两个月不说话，答复抄进了十行，照那十行写出来的每一章都会再解释一遍。留最靠近事情发生的那一行。
206. 先揭开的谜底不许报出后面才坐实的数（`app/planning/answers.py::figures_told_early`）：第 12 章看出缺页时已经写明“一百一十八”，第 20 章再揭一次就没有东西可揭。先揭开的一条只让人看出少了什么。
207. 总纲主线里写了日子的事，分卷照那一天排（`app/planning/planned_days.py`）：同一件事总纲说八月十二、分卷写成八月十六，两边都没有错字，只有把日子单独拿出来对才看得见；照章数匀出来的估计不能拿去改它。
208. 夜里也要用的那一样，表里写明一昼夜两回、下一回隔多久（`app/story/daily.py::by_night_too`，`app/planning/scales.py`）：作者写了夜里挂灯报潮，表里只有白天那一回，夜里那一回就由写手现编。
209. 每章安排从头到尾知道自己是几月（`app/story/season.py::seasons_of`、`out_of_season`）：六月初三的夜里“墨冻硬了”、呵手，是从一张没有写季节的事件单子里来的。单子里不合时令的不要，节拍表里再查一遍。
210. 认人的记号，揭开以前不许有人在他身上看见（`app/planning/prompts.py` 节拍表与通读的第 8 条）：第 3 章孩子说“那天站着一个穿官靴的人”，第 6 章主角就看见那个人脚上的官靴，等于提前二十章把人说了出来。
211. 约好的一件事只写一章（`app/planning/stalemates.py::split_events`）：设定里定死的日子和这一卷的转折说的是同一天，就是同一件事；以前两边各派了一章，六月三十收债收了两回，按了两次手印。
212. 目标里“手里有什么”是结果，不另派一章（`app/planning/milestones.py::_HOLDS`）；一天里要跑好几个地方的一章，节拍表的检查会点名（`app/planning/doubts.py::_crowded`）：抄完书、进赌坊、背伤员、补潮线、抄账全在一章，每件都只剩一句。
213. 重新排过一卷以后，还没有写正文的章跟着新路线走，日子也一样（`app/planning/model.py::apply_volume_routes`）：以前标题和目标换了新的，日子留着旧的，章里写的和卷里排的差了好几天。
214. 量出来的数自己错得比要坐实的差还大，就不算凭据（节拍表第 17 条、通读第 3 条）：误差三刻，那天只差一刻，他却“断定”潮来早了。章末停在一样新露面的东西上，场记也要跟到后面哪一章有人问它、用它（`app/planning/prompts.py::DIRECTOR_TRACE_PROMPT`）。
215. 大纲给一个谜团定了在哪一章说破，这条伏笔什么时候到期就看那一章（`app/story/memory.py::planned_reveal`）：以前按“慢烧、中程”估，写到全书一半就告诉写手“已具备回收条件”，离说破还有九章。反过来，那一章写完了还没有记作回收，整卷清点和全稿检查都会点名；没到那一章，记账的模型说“已经回收”，只记作推进。作者自己延后的不算。
216. 一条转折只写一天的事（`app/planning/schedule.py::one_day_each`）：“八月十八，他把实测的时刻报上去，祭典撤下；次日她当众点名”按日子拆成两条。说的是作者定死的那一天的，只能排在那一天的章（`fixed_day_of`）。以前整条跟着后半句排到了后天那一章，程序又不许前面的章“提前写掉”它，高潮那一章里主角做的事就两次被叫着删掉了。
217. 转折写进了哪一章的 covers，那一章的现场、事件、办成的事、读者明白的事里就要真的写到它；高潮当天的那一条，一句一句都要写到（`app/planning/beat_review.py::_untold_turns`）。节拍表第 12 条：高潮从主角写起，结果没有分晓的时候他决定了什么、对谁说、谁因此动了、他当场付出什么。
218. 通读改好的一行被程序退回，要说真实的缘故（`app/planning/read_through.py::_objection`）：以前一律说“丢了这一章必须写到的事”，四位读者为高潮那一行改了七次，每次都照着假的缘故再改一遍。几位读者前后三次要改同一行，程序又只凭两行用词相像在拦（`by_words_only`），就听读者的；会丢掉必写的事、会漏底的，说几次也不放。读出来没有改成的，写进运行记录。
219. 刚定下来的话不再商量（`app/planning/volume_agree.py::_untouchable`）：听众追问以后写进大纲的行，随后的通读只许改日子和数目，写到的事一件不能少；同一处改动牵涉的别的行也不改，免得一处一个说法。这一卷要揭开的谜底，揭开的内容留在那一行，日子和主线不一样就只改日子（`_moved_answers` 把该是哪一天写给它看）。以前“对出缺页写过什么”被改成了“尚未对出”，那一章就没有东西可揭了。
220. 引来作证的原话和这一行只差日子、数目，正是要照着改的凭据，不算“拿自己给自己作证”（`app/planning/volume_agree.py::_is_its_own_proof`）。日子写成“八月18”的，照这本书的写法换成“八月十八”（`app/story/calendar.py::proper_days`）。
221. 被指出来的人后面还照常当差、照常发号施令的，写明是谁准的、图他什么（节拍表第 16 条）；东西照它本来的样子用，写在墙上的字揣不走，烧掉的信不能再拿出来对质（通读第 6 条）。
222. 一句话中间插了一个动作，引的时候没有抄那个动作，仍然算原文（`app/story/evidence.py::_around_an_aside`）：“一百一十八个结。”她捋着绳子，“一个结一条命。”以前记账说找不到原句，把这一章最要紧的一句丢了；拿十份旧稿的 1257 条记录量过，丢了 55 条，改后剩 11 条。每一截都要一字不差、次序不乱、挨得近。要拿引文去换原文的地方（规划各步）仍然只认连续的原句。
223. 复判说“确有其事”，给的依据却是一句说明、不是原文的，用这条意见自己带来的那句原文（`app/review/second_look.py`）；以前就此降成“留给作者看”，写错的地方没有人再改。
224. 改动带出来的毛病，不管是谁报的都认得（`app/review/page_reading.py::by_the_edit` 也看 `also_found_by`）；补了几次还补不好的，只把那一处换回原样，别处改好的留下（`taken_back`，`app/director/final_fixes.py`）。以前两位读者报了同一处，合并时丢了“改动带出来的”这个记号，五处改好的跟着一处改坏的整遍作废。
225. 当天到期、写到天黑以前就断了的事，下一章也要交代结果（`app/story/matters.py::_untold`）：“今日抄齐，戌时我来收”，下一章已经是五天以后，谁也不知道戌时怎么样了。同一个人同一天对同一个人的两件事只问一次。
226. 瞒着一件和主角有关的事的人，书里头一次和他碰面，要露出一点看得见、听得见的（`app/planning/unspoken.py`）：守台人亲眼看见他被人推下去，三个星期以后见他活着站在面前，规划和正文连一个眼色都没有给，读者到最后翻回来看，什么也找不到。规划的模型知道他瞒着什么，挑一个动作或者半句话；写手、排演、合同只拿到那个动作，不知道缘故。写破了的不用，换成一句笼统的。
227. 核对记忆的一步不再看本章计划（`app/story/memory_check.py::_PLAN_LINE`）：摘要写他“把责任揽到自己身上”，正文没有这一句，是从计划里抄来的，核对的人手边也放着同一份计划，看着就像对的。
228. 没有人物卡的配角里，姓和称呼对得上、相貌身份也对得上某一张卡的，就是那个人（`app/story/cast.py::_is_card`）：孩子叫他“崔爷爷”，账本里就多出一个崔爷爷。对不上的（钟伯可能是钟四娘的父亲）照旧另记。
229. 头一章醒来成了别人的那一场，除了看见哪里不对、不肯信、再核一遍、然后才怕，还要想到最后记得的是什么、眼下是什么年月、还回不回得去，以及是哪一样东西让他拿定主意先活下去（`app/story/anchors.py::_first_shock`）。
230. 校读的人也看“这是谁的心里”：一直跟着一个人写的一章，忽然写出了别人心里怎么想（`app/review/page_reading.py::_KINDS`）。
231. 两个都写到刻的时刻，差几刻直接给准数，正文拿来比的那一对排在前面（`app/story/clock.py::_order`）：只告诉规划“约一个时辰”，计划写成差十刻，写手自己数对了九刻，审校又照计划要他改回去。
232. 每一卷的逐章安排排好、通读过以后，再一章一章讲给一位爱追问的听众（`app/planning/chapter_questions.py`）：他把场面在心里照着演一遍，再问“后来呢”“从哪儿冒出来的”“这样做得成吗”“凭什么肯”；另一次调用站在作者的位置上，把答案写进事情发生的那一章。前面的通读只拿安排和它自己对：主角劝六十二户停工避小潮，哪一章都没写小潮到底来没来；他对着院里水缸的潮痕记时，也没有人觉得不对。写不进去的答案带着缘故再问一遍；几行只有合在一起才说得通的，合在一起试。
233. 全书从他醒来、成了别人写起的，第一章一定演这一场（`app/story/crossing.py`、`app/planning/first_page.py`）：是不是这样只看作者原文，不看规划有没有提到。规划写着写着就把它丢了，第一章成了被人骂字丑，“他醒来成了书手”只剩第二章的半句话。安排里没有，程序补在第一章开头，后面的改动也不能把它删掉。
234. 一卷最后两章是同一天、最后那条转折却排在倒数第二章的，两章的内容对换（`first_page.py::mend_both_ends`）：不然最重的一件事已经过去了，一卷却停在抄完一册历书上。
235. “主角当场办成”这一行也给统稿和追问的人看（`app/planning/doubts.py::GAIN`）：事件改成“只敢按半个时辰算”，这一行还写着“误差收到两刻”，没有人看见过它，也就没有人改。
236. 听众的答复里，只从一行里拿掉一个数的改动不再当成“同一个缘故又写一遍”丢掉（`app/planning/plan_questions.py::only_repeats`）。
237. 熟人不知不觉露出来的那个记号，排进他自己动手的那一场，不排进别人只是求他、问他的那一场（`app/planning/reader_tasks.py::_let_slip`）。
238. 每一卷讲给听众听的时候，程序自己先替读者问三句（`app/planning/own_questions.py`）：作者定死的最后那一天，那件事当场来了没有，原来不肯的人是亲眼看见什么才改的主意；谁做的一说破，到他再出场之前，他在哪里、为什么没有人拿他；全书停下来的那一章，主角在哪里、手里在做什么。八月十八写成了大家怎么被劝走，潮来没来没有一个字，几位读者都没有觉得不对。前一句和后一句的答案要写在那一章的“事件”里，“卷目标里写了”不算，没写进去就再问一遍。
239. 哪几章写两份候选，看节拍表，不看路线里有没有“高潮”两个字（`app/writing/candidate_selection.py::_laid_out_as_key`）：没有哪条路线会说自己是高潮，全书一直在等的那一天和揭开谜底的几章，一直只写一稿。
240. 一卷写完以后的通读意见，下一卷排路线、排章时看得到（`app/review/volume_review.py::volume_advice`）：哪几个场面和写法全卷反复用、谁写着写着走了样。原来只有人能看到，写第二卷的模型不知道第一卷里鼓棰已经敲了五回；这次通读也改成先想清楚再写。
241. 一行安排给人看的时候，括号里写着日子和“这一章必须写成”的事（`app/planning/conflicts.py`）：来挑错的、来追问的常常就引括号里的话，改写时又把整个括号抄在前面。引括号里的话算是说这一行，抄来的括号（里面还套着括号的也算）和行首的日期拿掉再用。原来三百多处改写里有一成五抄了括号，几处因为“太长”丢了；第十章用到的“前两回小潮”哪一章都没有讲，听众问了两遍，两遍都因为那句话在括号里被当成没有出处。
242. 追问的答复没有写进去、或者只写进去一半的，带着原因再答一遍；听众走了以后还有最后一回（`app/planning/chapter_questions.py`）：改的是别卷的章、改得太长、没有引原话，都写明白。原来只写进“读者弄明白”、没有写进“事件”的，也算答过了。
243. 逐章安排排好、通读过、答过追问以后，最后一位只往下减（`app/planning/cut_back.py`）：一行排的时候三十到七十字，几位读者各补半句，补到二百字，一章里六件事，债怎么折、保银是谁凑的都要读者弄明白。写长的行收回去：先拿掉怎么算、走什么手续、一想就明白的缘由，留下当场演得出来的、说不通时少不了的那一条缘由、和结果。程序看着：这一章必须写成的事不能丢，不能添人、添数，还长就带着原因再收一次。收完再前后对照一遍：头一次试，账留下了，他戴着枷拿定的主意倒没有了；人做的事、说的话丢了的放回去，同一章四行对不上的以“事件”为准改过来（以前一行一行地改，事件写他只交抄录，“当场办成”还写着交出私记）。
244. 拦住过人的地方一直拦得住（听众追问和作者答复的提示词）：旧闸的豁口头一回是付了代价才过去的，后来人人都从那里过，封塘就没有分量了。
245. 一处改动因为“丢了这一章必须写到的事”被退回时，写明丢的是哪一句（`app/planning/beat_review.py::owed_lost`）：只说丢了东西，改的人下一次还是丢同一句。
246. 听众先列一张等下文的表，再提问（`app/planning/outcomes.py`）：每一回有人照着别人的话做了事、赌上了东西、说出哪一天会怎样、约好哪一天办什么，后来讲明结果的是哪半句，没有讲就留空，留空的由程序去问。六十二户听他的话停了工避小潮，小潮来没来哪一章都没有讲；添这位听众本来就是为了这一句，他听了两遍、问了二十来句，偏偏没有问到：他问的是心里过不去的，整个没有写的事不会让人过不去。一卷最后两章约下的事留给下一卷。
247. 收拾逐章安排的人知道听众追问过什么、答复是哪半句（`app/planning/read_through.py::Reading.answered`）：一行里八九条缘由，哪一条是读者不知道就说不通的，他自己看不出来；刚答上的那半句又被收掉，听的人还会再问一遍。
248. 有节拍表的时候，每一章的路线也先想清楚再写（`app/planning/director_planning.py::director_plan_chapter_route`）：前面每一步都改成先想后写了，只有路线还是四秒钟一口气写成的，通读的人每一卷要改二十几处，还是漏过去：衣内的半块牌掉出来，又“和衣内那半块对得上”，一块变两块；崔守拙虎口的旧疤和牌边刻痕对得上，读者会以为推人的是他；香烧完潮就到，知府却等香烧完才下令撤人。排的人先照先后把这一章演一遍，只补事情怎么发生，不另添线索和约定。
249. 等下文的表上，每一条先写读者在等哪一件事见分晓，再抄答得上这一问的原话（`app/planning/outcomes.py`）：第三遍听，他摘了前半句“停工避小潮”，拿后半句“当场照做”当结果，程序就当有下文了。答应了、照做了只是肯了，末尾落在这些字上的不算；程序去问的那一句，也照他写的问话问。
250. 他劝人躲开什么，那件事来没来由程序固定问（`app/planning/own_questions.py::foretold`）：等下文的表听了三遍，一遍漏了第 10 章那场小潮，一遍问成了事后交没交旧闸水痕，补出来的会是水痕，不是潮。凡是主角劝人躲开、人也照着做了的一章，都问一句到了他说的那一刻来没来、照着做的人躲开了什么；答复要出在那一章劝过以后，或者后面哪一章的“事件”里，说的是来、没来、早了、晚了才算，“当场照做”“事后交水痕”“从前应验过几回”都不算。约在全书最后那一天的，由那一天的一章自己答。
251. 残缺的东西后面能拿出多少，由程序固定问（`app/planning/own_questions.py::remnant`）：第 12 章在撕掉的三页纸茬上只认出几个残字，还写明数目不全，第 19 章却照着念出三十一个名字，整桩旧案都靠它。两行分开看都说得通，中间隔着七章、隔着一卷。让听众列一张查来路的表，真模型听了三遍，一遍也没有列到这一条，反倒把十几条说得通的问成了说不通，那张表就没有留。残页、残文、半张药方这样的东西，后面有事靠它，就在它头一回出现的那一章问清楚到底认出了哪几个字、凭什么；前一卷得来的，在这一卷头一回用到它的那一章再问一次。只看东西是不是残的，不看“只认出、不全”这些说法：第 12 章答过一遍，改写成“只余”“不能定数”，第二卷就没有问到。
252. 全书最后一章的路线写主角自己（`app/planning/endings.py::check_last_chapter`）：那一天的安排里先写的是谁替他的债作保，路线就把整章的目标、阻力、转折都给了作保的书手，主角扶灯只剩半句。转折里没有一句是主角自己做的，退回去重写；别人的去处各带一句。
253. 前两章都收在一句话上，下一章换一种收法（`app/planning/endings.py::ending_wish`）：第 22 到 25 章连着四章收在一句问话、一声喊上，其中三章是塘丁隔着门盘问；一句一句单看都是好收尾，读者到第三回就猜得着了。只退一次，非这样收不可的还让它这样收。
254. 讲前一卷的时候，放得下就把每一章的安排讲完整（`app/planning/beats.py::volume_ledger`）：原来每章只留前九十个字，“只认出收尸点数页残迹”在里面，“收尸数目不全”正好在外面；排第二卷的人、听第二卷的人都没有看见。
255. 主角醒来成了别人，第 1 章固定问一句“旁人眼里他是谁”（`app/planning/own_questions.py::taken_for`）：听众问“原来的那个人去了哪里”，答复写成了衙里人叫他宋九、又说原来的宋九没再醒，同一句话里眼前的人既是宋九又不是。原来那个人已经不在了，只有主角自己心里明白；旁人只当那个人出了事、昏过一场，认不得人、口气不像也都怪在这上头。全书没有这种开头的不问。
256. 逐章安排里的数目改了，上面大纲里的那条转折跟着改（`app/planning/turn_figures.py::follow_figures`）：听众问一个月怎么抄得完十五册，第 9 章和第 11 章都改成了五册，第 9 章“必须写成”的转折却还写着十五册；路线照两边排，整卷回顾又拿旧的去对正文。只在同一种东西的一个数换成了另一个数、前后的字又对得上时才跟着换；日子和时辰归别的步骤管；作者自己改写过的大纲不动。
257. 全书最后一章先写主角自己做的事（`app/planning/own_questions.py::left_out`、`app/planning/endings.py::check_last_chapter`）：安排里前一百来个字在讲欠账找谁作保、每月核几册折多少，扶灯排在最后，路线的目标、阻力、转折就全落在那笔账上。主角那件事前面隔了四十个字以上，程序固定问一句“合上书，读者记住的应该是哪一件”；路线的转折没有落在他做的那件事上，退回去重写。
258. 做下那件事的人说破以后要有下落（`app/planning/own_questions.py::aftermath`）：他认了、交了印，后面两章再没有提过一个字，他当初怕的那件事来没来也没有人说。最后一卷里他不再出场的，程序固定问一句，答复写进剩下的章里，半句就够；他的理由照谜底里定的抄给作者。
259. 藏着瞒人的东西，要瞒的那个人在场就拿不出来：第 12 章里正主先进了门，主角才从衣裳夹层里掏出那半块牌来对。逐章路线、场记、通读和章节计划都加了这一句，改法只换先后：让他晚到一步、先走开，或者背着他做。
260. 写完一章以后，后面的路线只改照不下去的那几个字（`app/planning/rolling_replan.py::proven_changes`、`conflicts.py`）：路线在动笔以前连着读过、改过好几遍，写完一章却叫模型“微调”后三章，五十二次里有五十次在改，多半只是换一种说法，或者把节拍的旧说法抄回来；还没有写到的东西被当成没有来历，三次试验三次都把第 14 章要写、第 15 章要用的那张推算删掉了。现在每处改动要写明路线里哪几个字照不下去、正文里哪一句说明它照不下去，两句都找得到、说的是同一件事才收；那几个字以外的八成要原样留着，只删不补的不收。找不出这样一句，就一个字也不动。
261. 核对记忆时改摘要，只换说错的那一段（`app/story/memory_check.py::_put_in_place`）：第 1 章的摘要有一句说错了，核对的模型只把那一场重写了一遍，主角怎么醒来、衣襟里摸到什么、那天是哪天就从全书的记忆里没有了，后面每一章都看不到。改好的比原来短了四分之一以上，就按句子放回原处，别的句子照旧；理由里说到的那几句才跟着去掉。
262. 同一件旧事一章里只讲全一次（`app/planning/plan_review.py::_told_twice`）：第 1 章计划里两场都写着要让读者知道六年前的那二十分钟，正文就把它从头讲了两遍，连“滚到嘴边又咽回去”也用了两次。两场的 `tells` 里有同一件事，动笔前就请规划只留一场讲全，另一场只留他当场的一个动作。
263. 照字面做不出来的动作（`app/review/page_reading.py`）：“他右手指头就去摸那两根断指”，断指就在那只手上，五位审校都没有看见。校读的单子里加一条“身子”：伤着的手脚、看不清的眼睛做了它做不到的事，一只手去按它自己。
264. 他自己找上门去的地方，计划里写明图什么（`CHAPTER_PLAN_PROMPT` 的 `want`）：第 2 章他主动讨了差事，去的正是原来那个人被推下来的那座台，计划只写“借机看清台阶和灯位”，正文从头到尾没有一句他为什么非去不可，到了台上也没有想起那件事。缘故读者还不知道的，写进那一场的 `tells`，让他自己的一个念头带出来。
265. 校读的人也看天色和方向（`app/review/page_reading.py::_KINDS`）：海在城东，傍晚的日头却“贴到海面上”，走一刻钟天就从午后到了黄昏，几位读者都没有看见。
266. “规矩里没有写要这样做”不算撤回的理由（`app/review/second_look.py`）：正文写明灯里的蜡烛没有点，往后灯却亮了，审校找到了，复判和复核都说“规矩只说挂红灯，没有写要点烛”，撤回了两次。照常理少了这一步事情就不成的，正文写明没有做、后面也没有补上，就是写错了。
267. 滚动重规划只换说错的字，不在旁边添句子（`app/planning/rolling_replan.py::_only_adds`）：真模型试了十二次，再没有删掉要紧的东西，却有三次凭空添了半句：把要送去的抄件认成锁在匣子里的另一张纸，先安排他去取；把还没到期的交册写成“已抄齐交上”。原来那一行的字按次序一个不少的，说明没有一处写错，不改；到期的事、要先去取的东西，排那一章的时候本来就会列给规划看（`matters.py`、`continuity_state.py`）。
268. 写前检查先想清楚，只交要改的那几行（`app/planning/plan_review.py`）：原来要模型不加思考地把整份场景安排重写一遍，存着的十次里有九次原样抄了回来，该讲给读者的事照旧没有一场去讲，写正文时每一场都被催着补，同一件事就讲了两三回。现在每条问题编了号，改动按行号交：给某一场添一件要讲的事时，那一场原来要讲的不丢；不带新的人进来；哪一处改坏了只丢那一处。字面上对不上、其实换个说法写明白了的，模型把那半句原话抄出来，程序在场次里找得到就算数（计划的 `told_by`）；为了这一处改写的那一行，不管用的是什么字，也算讲到了。这件事就归那一场讲，别的场不再催。
269. 一章里前面几场已经有三处拿“没应声、没抬头、没动”代替反应，写下一场的人就会听到（`app/writing/worn_words.py::silences_so_far`）：原来只数前几章，第 2 章一章里就有十处，等第 3 章听到已经晚了。
270. 多少刻、多少时辰，整个儿读（`app/story/clock.py::_LENGTH`）：原来只认得一位数，“早十一刻”看成“一刻”，“一个时辰零三刻”看成“一个时辰”，写前核对就拿“不是早十一刻”去改计划，把全书最要紧的一个数换成了含糊话；又把十一刻注成“约一个半时辰”，人物照着心算，写出“差十一刻，一个半时辰”。现在两位数、零几刻、“三四刻”都读得全，读不全的当没看见；两个时刻都写到刻的，差数也写到刻（`_apart`、`in_hours`）；同一个差数用刻和时辰各说一遍却合不拢的，当算错提出来（`_said_twice`）。程序对计划说哪里错，也把那一行一起指出来（`app/story/fact_slips.py::slip_lines`）：只说数错了，模型放过写着它的那一行，去改了另外两行里对的数。
271. “到某天满十五日”不是离今天还有几天（`app/story/day_count.py::_stated`）：第 4 章是五月廿三，计划里写“连测到五月廿八满十五日”，说的是从头到尾一共十五天，程序当成离今天的天数，改成“满五日”，正文照着写出“连测十五日，今天第十一回，还差五日”。现在只有“离、距某天”，或者“到某天还有、只剩”才算从今天数起。
272. 连做多少天的事，程序替它数到第几天（`app/story/matters.py::_day_of`）：定下的日子、到期的日子和写明的天数对得上，就写“一共 15 天，今天是第 10 天”，对不上的不数；“连测十五日的话没对谁说”是说一共要做几天，不当成已经做了十五天。
273. 改好的几处，不因为一句来回改的话全退回去（`app/director/final_fixes.py::_in_both`、`_brought`，`app/review/page_reading.py::as_it_was`）：第 4 章过审以后改好了七处，其中“十五日”改成“十六日”又改了回来，读改动的人把改回来的那句当成新写坏的，七处一起退了。现在指着的句子连同前后两句都跟改以前一模一样、它拿来对照的那句也不是新写的，就不算是这次改坏的；真是改动带进来的毛病，照旧只把那一处放回去。
274. 两套数一天比一天差得远，要有人看出来（`app/planning/own_questions.py::growing`）：官历比实际晚，五月差一刻，八月差十一刻，主角量了一个夏天，三十章的安排里没有一个人说破它在变，读者前面读到一刻，后面读到五刻，只会当成写错了。尺度表里有天天在变的差数、安排里又没有人看出来，程序就在第一回明显不一样的那一章问：谁拿哪两回量的数一比，看出来的。问句里带上后面各章当天的数，免得答的人自己另算。
275. 上一章一开头报了日子，这一章就不再这样开头（`app/story/chapter_boundary.py::opening_note`）：原来前三章里有两章这样才提醒，第 3、第 4 章于是接连用“五月十三”“五月廿三”起头。
276. AI 精修遇到过审的章，查出来的小错也逐句改掉（`app/director/refinement.py::_read_again`、`correct_in_place`）：原来一章过了线就整章放过，审校刚刚指着原句说错的几处一处不动；读者绊住脚的多半就是这些只扣两三分的地方。现在过审以后照初写时的办法逐句改、只读改动的前后，改坏的那一处放回去。书还没写完就精修前几章，不再因为有伏笔“搁得太久”去改后面的章：它只是还没轮到。
277. 一稿改了几处变成另一稿，看查出来的错定留哪一稿（`app/director/draft_choice.py::corrected_from`、`revision_is_better`）：第 5 章的第二稿改对了八处，和第一稿并排让人挑，挑的人说第一稿好，八处就全退回去了。查了一整本书的记录，28 次里 28 次说的都是摆在前面的那一稿，换了次序还是说前面的，等于没有挑过，“关键章写两稿挑一稿”也一样。有一半以上的句子一字不差，就算同一稿改了几处：多一分、少一条错就留改过的，不再并排挑。真是两篇不同的稿子才并排读，而且让挑的人先想再答（`app/writing/candidate_selection.py::_judge_once`，评测页的并排盲评也一样）：十二对稿子各问两遍，先想的那一种十一对换了次序答的还是同一稿，故意弄坏的八稿全认了出来；不想的只有三对、六稿。
278. 两稿里都有的毛病，两稿都要算（`app/director/draft_choice.py::with_what_both_have`）：没有哪一遍能把错全读出来。第二遍读出来的错，指着的句子第一稿里也一模一样，以前随着退回的第二稿一起忘了，留下的稿子带着它进了书；还白白让第二稿多扣了分。现在记到留下的那一稿名下，照样扣分、照样去改；下一稿的“改出了新毛病”里不再写它。
279. 两条问题当成一条，撤回一条不带走另一条（`app/review/same_findings.py::come_back`）：“他把记差多少告诉了看台的人”不算错，“告诉完了又对孩子说看台的人不知道”是错；两条指着同样的句子，合成一条，复判的人撤回了前一条，后一条跟着没了。现在并进去的那几条一直跟着，前一条撤回了，指着别的句子的就单独再读一遍。
280. 一条问题说到几处、几个钟点，一处一处对（`app/review/second_look.py`、`app/story/clock.py::clock_steps`）：一支香只燃四刻，未时初点上，未时七刻的鼓响过，酉时还差两指才烧到头；复判的人只算了点香到打鼓那一截，说“受潮烧得慢”，圆过去了。现在几个钟点两两隔多久由程序算好写给他，几处里有一处成立就留下。
281. 哪一场碰不上它要等的东西，动笔以前就说（`app/planning/hours.py::missed_hours`）：尺度表写着这一天涨潮在丑时七刻和未时七刻，计划却是“入夜后，守住这一回涨潮的线香”，写的人只好让一支香从午后烧到上灯，怎么改都改不顺。程序拿每一场写的早晚去对表，碰不上就告诉写前核对的人；只是说起它、翻从前记录的场面不用动。
282. 改了前面一章，只动这一章自己的记忆（`app/story/memory_integrity.py::memory_outdated`、`app/story/temporal_context.py`）：以前改第 3 章几个字，第 3 章往后每一章的记忆全部停用，自动导演再写一章就停下，要人“从第 3 章起按顺序重新结算”；导出时清理一次格式、用 AI 精修一次都会这样，长书的“失忆”有一半是这么来的。每条记忆都靠着它那一章的一句原话，改了第 3 章，第 9 章的原话还在第 9 章里。现在只有这一章里原话已经不在的那几条先收起来，后面各章照旧；继续自动写作的时候把这一章按改后的正文重新读一遍、换掉旧的那几条，钩子账不重算，没办完的事沿用原来的编号。只有挪动、删除、插入章节，章号对不上了，才从那里起按顺序重新提取，这一步导演也自己做。是不是改过，看正文的字，不看标点和换行；从旧页面存一次，也冲不掉这个判断。
283. 笔记不替正文添“头一回”“改用”（`app/story/memory_check.py::_compared`）：第 5 章的笔记写成“六月初三起改用线香”，正文没有这样说，其实五月十三起就在点；第 6 章的人物照着说了出来。只看得见这一章的人，不会知道这是不是头一回。笔记里有这类字、正文里没有的那几条，程序点名让核对的人把它去掉。
284. 笔记和书里原话打架，听原话的（`app/review/second_look.py::_source`）：看出上面那句错的读者引了前两章的原文，复判的人和听理由的人都拿笔记说“资料里就是这样记的”，把他驳回了两次。现在给他们看的每一句都写明是“书里原话”还是“后来记的”，两边对不上以原话为准。
285. 精修改了前一章，后面写好的那一章也看一眼（`app/review/next_chapter.py`）：审一章的时候读的是它前面两章，没有人看它后面。前一章的“三天”改成“两天”，后一章还在往下数第四天。现在精修通过并且改动过正文，后一章又不在这次精修里的，就拿“原来怎么写、现在怎么写”请人把后一章读一遍，只挑照旧写法写的句子，记进那一章的待修清单，不替作者动它。
286. 换场那一段开头的时辰，写错了只许换成对的（`app/review/chapter_edits.py::_lost_hour`）：第 6 章第二场开头是“巳时前”，和后文对不上，改的人干脆删掉，读者从台上一步跨进了衙门。现在一段开头写着日子、时辰、早晚的，改完以后整句里没有了时间，就退回去再改一次。
287. 过审的章，讲了两遍的、替读者说破的删掉（`app/review/tightening.py`，`app/director/final_fixes.py::tightened_draft`）：审校只管错没错，同一段旧事在一章里讲两遍、账页念两遍、旁白替人把话说破，句句都对，所以句句都过。现在一章过审、小错改完以后，请编辑拿一支只能删的笔从头读一遍，最多删六处、合起来不过全章的一成二，也不低于目标字数的八成半；不知道哪份是新稿的评委把每一处长短两种写法连着前后各两句正反各比一次，两次都选短的才删。删完的接缝照样有人读，读出错就只把那一处放回去。自动写作和 AI 精修都做，只在云端模型上做，审校预算选“轻量”时不做，开关叫“删去重复和说破”。
288. 只许删，不许添，由程序把关（`tightening.py::_wrong`）：先试过让写手把松劲的地方重写，真跑三次。评委收下的里头，变差的全是因为添了原来没有的东西：主角当众写出要瞒人的推算，头一天到任就知道同僚不认得路，断了的手去试笔。变好的几乎都是删。所以现在剩下的字必须是原来的字、原来的次序，接缝处至多添改五个字，多了就退回去重删。
289. 哪些不能删，写在编辑的规则里：头一回出现的时辰、数目、去处、东西在谁手里，后文有人接的话，答话，人物押上的东西，有多险，谁动身、谁走开，要紧一刻前后的停顿，全章最有劲的话；动手以前要往后读到底。真删过六章，33 处里 4 处不该删，评委一处都没有看出来：“三千民夫和满城百姓都上塘”前面讲过，可那是全书最险的一句；“孟川往上走”没有了，后一句就成了坐着的孩子在走。所以评委现在先写长的那一种多说了哪一件事，再把短的那一种从前一句读到后一句，写通不通，写完才许选；接缝不通的，选了短的也不算数。挡路的人让得太快这一类，删治不了，留给点评，点评交给下一章的规划。
290. 编辑的点评先想再写（`app/review/literary_review.py`）：一口气要四个分，24 个里 23 个是 4 分；给他想的余地，松的章和紧的章分得开，意见也落到具体的一句上。AI 精修改过正文的章，点评照新的正文重做一次，下一章的规划看不到针对旧字句的意见。
291. 精修的新稿和旧稿用同一把尺子量（`app/director/refinement.py::_with_the_approval`）：过过审的章再读一遍，记分是两次的平均，免得同一份字今天过明天不过；可改好以后的新稿只算这一次读的分。第 4 章旧稿 73 分平均成 82，改好七处的新稿 77 分，倒被当成更差的丢掉。现在从过过审的正文改出来的稿子，也和那次过审的分平均。
292. 没过线的章从最好的一稿接着一处一处改（`app/director/final_fixes.py::correct_in_place`）：以前两轮修订用完就停，十二处毛病改掉十一处，剩一处灯挂早了，整章还是不过。现在只要不是整章都要重写，就从最好的一稿往下改，至多再改三遍：要命的毛病少了、分高了才算进了一步，每一步都留下；看着过了线，还要从头到尾再读一遍才算过。自动写作和 AI 精修都这样做。
293. 改好的不退回去（`refinement.py::_take_the_better_text`）：精修完还差几分的章，以前整章换回原来最差的那一份。现在比原稿好就留下，状态记“未过审”，记忆记作暂定，编辑点评和后一章的衔接都照新的正文重看；原稿在单章历史版本里。只有一处也没有改好的，才原样不动，候选稿照旧存着。
294. 上一轮为什么这样改，告诉下一轮（`app/review/focused_critics.py::with_what_was_there`）：第一轮说十一回加五天是十六日，改成第十回；第二轮数出十张清页，要改回第十一回。两边都只看见一头。现在一句刚改过的话再被人挑出来，复判和改稿的人都看得到它原来怎么写、当时为什么要改，改稿的要换一种两头都对得上的写法。
295. 要连着做满多少天的事，两种数法都写明（`app/story/matters.py::_stretch_text`）：五月十三定下、当天就做过一回，到廿三是第 10 天、第 11 回，还差 5 天。程序只写“第 10 天”，计划里写第十一回，正文就成了“第十一回，还差五天”。现在两个数一起给出，并写明从哪一天数起、不要混在一句里。
296. 改后面的路线以前先回去看原文，要改就整章一起改（`app/planning/whole_route.py`）：第 7 章差役带话说“六月三十他在赌坊等，人不到，他上门”，提要里只剩“在赌坊等”，滚动重规划就把第 9 章的目标和阻力搬进赌坊，另外几栏还在值房，章末的人从赌坊里走下值房的楼梯。现在提出改动的人看得到刚写完那一章的原文；提出来的改动再交给第二个人，他面前是前两章的原文和那一章路线的每一栏：先写原来的路线能不能照样走得通，走得通就一个字不动，事件记录里写明为什么照旧；真走不通，凡是跟着要变的栏一起改，“必须写到”的几条也算在内。没有人答话，路线照旧。
297. 括号里的注解不算正文该有的字（`app/story/anchors.py::reader_anchors`，`app/planning/danger.py::tells`）：最大的危险记成“早来一个多时辰（十一刻）”，程序拿这一整串去正文里找，当然一章也找不到，于是章章提醒“正文还没写到过”，第 7 章又把第 3 章讲明白的事当头一回讲，主角原来是干什么的反倒轮不上。现在找的时候去掉括号；括号里的数目单独算一种说法，正文写“差十一刻”、前后四句里提到那一天，就算讲过了；两条提醒说的是一件事，只留一条。
298. 穿越来的人，隔三章就要想起自己原来是干什么的（`anchors.py::anchor_due`）：第 2 到 7 章他天天拿线香量潮，一次也没有想起自己看了十四年的水位尺，读者只看见一个古代书手。原来这一条和别的提醒一样，要五章不提才排上，排在最久没提的后面；现在主角在别人身上醒来的书，他原来的身份隔三章没提就排进下一章的合同，排在最前，照旧只要一个动作、一样东西或一句话，要正好碍着或帮上眼前的事。
299. 过了审的章，最多再改两轮（`app/director/final_fixes.py::ROUNDS_ONCE_SOUND`）：第 5 章审到 88 分过了线，只剩一处小毛病：一支线香照规矩烧四刻，写成了烧九刻。这个数出在路线里，换哪一句都圆不过来，程序照样改了三轮；删去重复以后，又从头对着它改了三轮，四十分钟一个字也没有用上。现在过了审的章改一轮，再给一轮修这一轮改坏的地方；没有过线的章照旧三轮。删字那一步自己不改字：哪一处删坏了，哪一处放回去。
300. 全书要读者一直记着的事，不许从一章里删光（`app/planning/danger.py::kept_in_mind`，`app/review/tightening.py::_forgotten`）：“八月十八那天，三千民夫和满城百姓都上塘”前面说过，三位评委三回都同意删，可那正是全书的危险，紧挨着他算出大潮会早来的那一句。只读一章的人只看得出“说过了”。现在删字的编辑先看到这张单子：读者的几条提醒、主角自己的旧事、最大的危险和那天谁会在场；程序再把一遍关，讲过两遍的旧事可以缩成一个提头，不能一个字不剩。编辑的规则里另加两条：他自己掂量轻重的心里话不算说破；剩下的话里说“念完了、那几行”的，要找得到指的是哪一句。
301. 说后一章“还照着原来的写法”，要第二个人点头才记进待修清单（`app/review/next_chapter.py`）：前一章在钟点前面补了“八月十八”四个字，读后一章的人把它当成了测潮的日子，要把六月初三、初四都改成八月十八、十九。照单子改的人只会把对的改错。现在查出来的每一条，和审校的意见一样先复判。
302. 先想再答的审校员，清单和找错分给两个人（`app/review/focused_critics.py::_run_apart`）：合并审计一次要他逐条答四张清单（不能写错的事实、正文提到的往事、章节任务、章末钩子），又要翻着全书的账自由找错，三十九次里有十四次想到写不出答案，要重来，重来两次还不行就只好不想就答。现在一人只答清单，只看路线、钩子和往事的原文；另一人只找错；两个人同时读，本地模型和不先想的照旧一次读完。
303. 复查一处改动，不再把清单从头答一遍（`focused_critics.py::delta_messages`，`touched_tasks`）：改了三句话，也要他把十几条任务、十几条事实重新过一遍，一次两分钟。现在只问改动的句子，碰到哪条事实就和哪条对一对。原来写着章节任务的那一句要是这回改了或者删了，单独问一句这件任务还在不在：以前写到过的一律照旧算写到，删没了也没有人知道。
304. 长一点的章，找错由几个人分着读（`app/review/focused_critics.py::search_portions`）：清单拆出去以后，难的章十份里还有五份想到写不出答案；一人一半，二十个半份里三份，合起来看见的毛病也多几条。资料和全章人人都有，只在最后一句说明各人负责哪几段，两头对不上的有一头在自己段里就报，重复的合成一条。
305. 几条依据写在一行里，也算有依据（`app/review/second_look.py::_on_record`）：“一支线香燃半个时辰，合四刻；六月初三涨潮未时七刻”两半都在资料里，合起来哪一行都没有，第二位读者点了头的真毛病就被当成“没有依据”放到一边，没人去改。
306. 没有尽头的日常差事，不向读者欠一句交代（`app/story/matters.py::_has_an_end`）：“每天抄清页交上”隔了几天就逼一章交代一次，书手从第二十一张一路念到第四十一张。只有连做多少天、到哪天为止的事才要写做到哪一步；要用到别的，数目照样算好放在旁边。合同里也不再写“上一次写到是某日”，这句话原样进过正文。
307. 改错时不属于任何一条问题的改动，不收（`app/review/chapter_edits.py::_read_edit`）：头一回指出来请它写明是为哪一条，还是说不出，就不动那一句。
308. 每一场的结果，要写出他凭什么知道（`app/planning/scenes.py` 的 `by`，`plan_review.py::_groundless`）：“潮到酉时六刻”，可他站在旧闸口，身边没有漏也没有香；“子时初刻到了”，前一句写的是水没有动。排计划时每一场多一行“他凭什么知道”：量出、认出、断定的结果，看见、听见、摸到的哪一样告诉他，或者谁当场说的；有钟点的，再写凭哪一样知道是几刻。空着的、只说得出“来了”说不出几刻的，程序点名叫补。写正文的人也按这一行写。
309. 讲定了“到时候怎样，就怎么办”，那个情况来了就要有人提（`plan_review.py::_left_open`，`plan_facts.py` 第 8 条）：“潮晚一刻，这张条子贴闸柱上”，潮晚了两刻，条子再也没有人提。同一章里前一场讲定的话，后面哪一场都没有接的，程序点名：写谁照做了，或者谁、为了什么放过了。限到以后哪一天的不算。
310. 后来的结果，写到之前他自己也不知道（`app/director/prose.py::scene_instruction`）：潮还没有来，他心里已经在想“他报早了两刻”，因为那个数写在本章计划的数目里。下一场才轮到的事，不但不能让他说出来，也不能让他先知道。
311. 主角心里那件旧事，隔两章就可以用，隔四章必须用（`app/story/anchors.py::_past_offer`）：六年前他报晚了，害死同事；第 10 章他又得决定报不报、报早多少，整章没有想起过那一次。现在上一次碰到是两章以前的，就把这件事摆到排计划的人面前：正好要在很像的事上拿主意，就让那一次影响他；没有这样的一场就不写。
312. 后面三章的安排，排这一章的人看得到全文（`app/planning/beats.py::later_events`、`_in_danger`）：原来最近两章只给前六十个字，再往后四十个字，要紧的半句常常排在后头，被切掉了。第 10 章因此先点了第 11 章要点的六册抄账，第 11 章先用了第 13 章“话到嘴边又咽回去”。给写手看的“本章不能提前写到”，也从头六十个字换成最容易被提前写掉的那一句。
313. 同一件事只在一章里办（`app/planning/same_matter.py`）：第 10 章收账的人点那六册抄账，四册不算、限三天补齐；第 11 章同一个人把同样六册又点一遍，话也一样。整章对整章，两章并不像，像的只有这一场；问模型“有没有重复”，它说没有。现在由程序逐句比对只有这两处才用的字眼：计划里哪一场像后面三章要写的事，写前核对时点名，只留半句，过程留给那一章；哪一场和刚写完的三章演的是同一件事，换成往下走一步，或者压成过场；一卷的路线里两章说同一件事的，通读时摆在一起逐条判断。在写过的十六份计划上试，三处真的重演都抓到了，没有错报。
314. 到期那天的结果写过了，不再追问（`app/story/matters.py::_untold`）：每月抵一贯的抄账没有完，七月十三那一章当场点过六册、说这个月不抵；程序看见“七月十三已经过了、事情还开着”，又叫第 12 章交代那天的结果，于是连着三章讲同一笔账。现在约过这一天的那一章写在前、到了这一天的那一章也提起了这件事，就算交代过；改约了别的日子，照新的日子算。
315. 一章写完，后面路线里已经演过的事划掉（`app/planning/played_out.py`，`same_matter.py::played_in_routes`）：动笔以前排好的路线，前一章常常会顺手演掉后一章的一段；滚动重规划只问“正文写成这样，路线还办不办得到”，再点一遍当然办得到，所以没有人改。现在程序拿刚写完的几场和后面三章的路线逐句比，挑出像的，请人对着原文一条一条定：真是同一件事，就从写成的那个结果往下走一步，没有下一步就缩成半句；日程里那一章的事件一起改，不然排计划的人看到的还是旧的那一句。下一章的路线多比两章：前面三章里演过的都算，因为它可能是后来才改成那样的。演过的只是一个念头、一句咽回去的话，就从路线里拿掉。章名后面写明那一章是哪一天，免得到了当天还写“限到那天”。
316. 旧事放在哪一场，由排计划的人自己写明（`recall_words`，`app/planning/reader_tasks.py::recall_told_by`）：第 12 章的计划已经让主角在第二场想起“当年在水位站把一天读数排满才肯签字”，程序只认“海边潮位站”几个字，当成没有安排，又叫第三场、第一场各补一句，一章里说了两遍。现在排计划时抄出用来带到它的原话，程序核对这句话真在计划里，就只提醒那一场；后来的核对把这句话改掉了，这条记录跟着作废。
317. 又说一遍的，摆在一起给编辑删（`app/review/said_again.py`，`app/review/tightening.py`）：旁白里换几个字又说一遍的意思，三四处并排报出来的同一组数（“申时五刻、酉时正刻、差七刻、误差两刻”，写一遍、喊一遍、入夜念一遍、末了又写一遍），问编辑“有没有讲两遍的”，他看不出来，每一处都短，也都对。现在由程序数出来，连同每一句的编号摆给手里只有删字笔的编辑，请他先定这几条：留哪一处，删哪几处。这些不算毛病，不扣分；日子和人名不算数目，一问一答里的不算重复。
318. 删重复，留贴着眼前这件事的那一处（`app/review/tightening.py`）：以前一律留头一回；头一回只是顺口一提、后一回才有劲的，现在删头一回。
319. 任务的原话不进人物嘴里（`app/review/chapter_edits.py`），写得太小的东西装不下那么多也算毛病（`app/review/page_reading.py`）：补任务的人把“与今年官历未时三刻并看，也仍不足定差”整句塞进了通判的话里；半指宽的一条残纸上读出了十一行姓名。
320. 改好的一句不因为一个引号丢掉（`app/review/chapter_edits.py::_open_as_before`）：审校说“一双手踩在我的手指上”不对，改稿的人改成了“一只脚”，可这句话在说话说到一半的地方断开，他顺手补了个后引号，程序看引号不成对，整句退回，错的那句留在书里。查了录下的 957 处改动，19 处是这样丢的，现在程序按原来那句开着还是关着补齐。同一回里头一次答得对、重答时丢掉的改动，也从头一次的答案里找回来。
321. 账户没钱了就停，不许绕过去（`app/llm/errors.py::AccountRefused`，`app/director/runner.py`）：写到第 14 章，DeepSeek 返回 402（余额不足）。凡是“没做成也能接着写”的步骤都各自吞掉了这个错，删重复、重规划、核记忆一步一步跳过去，最后审校报“全部分类审计调用均失败”，从头到尾没有一句话说是没钱了。一次回答没有来，跳过去是对的；账户被拒，后面一次也不会来。所以自动导演里碰到余额不足或 Key 不被承认，抛出的不是普通错误（和“取消任务”一样不属于 `Exception`），哪一步都吞不掉，当场停在检查点，写明“余额不足，请充值”；充值后接着写，写好的不重来。各家的说法都认：402（DeepSeek）、1113（智谱）、insufficient_quota（OpenAI）、Arrearage（阿里云百炼）、403 加一句余额不足（硅基流动）。手动点的按钮照旧报错，不过报的是中文原因，不再是一串网址。
322. 程序点了名的重复，没删成就再问一遍（`app/review/tightening.py`）：六章各试两遍，程序点名十八样，头一遍收拾掉八样；剩下的十样里有七样编辑动过手，只是圈大了，或者删错了那一处，对照的人不同意，事情就到此为止。现在删完再数一遍，还重着的单独列出来，连同“上一次怎么删的、为什么没有采用”一起再问一次，每一样都要答；对照的人也看得到“这一章别处还写着哪一句”，不会把说过的当成丢了的。
323. 写到一半停下，接着写时还用原来那份计划（`app/director/chapters.py::_begun`）：第 14 章审到一半停下，恢复以后程序把这一章的计划从头排了一遍，正文却是照旧计划写的。审校拿着新计划去看旧正文，84 分成了 65 分，改稿又照着没有人写过的场次去改，另外白花三分半钟。现在只要检查点里已经有这一章的正文（整章的，或者写好的头几场），计划就不重排；一个字还没有写的，照旧重新规划，好让停下时改过的设定进得来。
324. 对照的人先说理由再写“通”，也算接得上（`app/review/tightening.py::_READS_ON`）：接缝那一栏他有时写“孟川没辩，接看六册，通”，程序只认打头的“通”，一章里六处删法就这样全被退回。“不通”“韩通判”仍然不算。
325. 短章里说重了的话也删得掉（`app/review/tightening.py::SHARE_OF_SHORT`）：第 14 章只写了两千二百字，比要求的短，删字这一步一个字也不许动，结果“末行误差两刻。他在末行落‘误差两刻’”两句挨着留在书里，而编辑明明圈对了。现在再短的章也能删一两行；地方不够时，讲过两遍的先删，说破了的后删。
326. 主角不能一路让下去（`app/planning/price.py::_always_aside`）：十四章的计划里，有十章他碰到拦路的人都是“不争”“不辩”“不夺”，让开以后再另做一件小事。单看哪一章都说得通，连起来就是一个从来不为一件事站住的人；人物点评章章都写“阻力让得太快”，说的其实是他。现在最近五章里有三章这样过来，这一章又写成这样，程序就点出是哪一场，请排计划的人让他站住一回：当面顶一句、开一个条件、拿手里的一样东西去换，或者明知要担后果也照做；结果不变，多担的那一样写进代价。
327. 站住一场就够，押上去的只能是这一场里有的（`app/planning/price.py::_always_aside`、`app/planning/plan_review.py::_restaged`）：拿真模型试第 326 条，六章里五章主角真站住了，像“漏今夜不搬，记我头上”；可一章有两场都在让的，改好一场程序马上又点另一场，条数没有变少，改好的反而整份退回。现在改过的那一场记在计划里，不再追问别的场。模型还会替他编赌注（拿自首作保，拿欠别人的那笔账来押），所以写明作保、作换的只能是这一场里已经有的人和东西，也不许下后面没有人再提的诺；对人瞒着的事要让读者知道，只写成他心里想起。为同一处毛病改的几行一起采用、一起退回，代价不会和选择拆散。
328. 全书回顾放得下全文就用全文，放不下了从最早的一章缩起（`app/story/story_digest.py`）：原来一超过四千字，写完的几段弧就整段换成概要，省出来的一千多字空着；第一卷写完那一刻，卷的概要又要顶替弧的概要，写到第十六章反而比第十五章知道得少。现在每写完一段弧，各章各缩成一行；回顾先用各章摘要的全文，放不下时从最早的一章起一章一章换成短行，够放就停，每一章都在。几十章以后连短行也放不下，最早的几段弧才各合成一行。
329. 短行要和摘要对一遍，拿短行自己作证不算（`app/director/digests.py::_check`）：第二段弧的概要写着“裴让之抽走明抄”，摘要和正文里抽走它的是韩敬斋，裴让之恰好是来保住那一页的人；这一句要用到全书写完，后面每一章都会把人认反。只问“有没有写错”，模型多半说没有，所以问什么由程序定：每一行里写到的每个人各问一遍，短行说他做了什么、摘要的原话是哪一句、照那一句是谁做的，答的人和写着的人不是同一个就必须改。头一次试，模型找出了写错的那句，却把写错的那句自己抄来当凭据，程序查不到出处，改正就悄悄丢了。现在凭据在那一章的摘要里找不到，就说明缘由请它重抄；两次都对不上的那一行不用，改用摘要的开头；改了哪几章、哪几章没有核对成，都照实告诉作者。
330. 一章一行，写长了退回去（`app/director/digests.py::_written`）：请模型把五章压成一段三百字，它几乎照抄，写了一千一百字；再请它挑句子，它从头到尾报一遍编号，等于没有挑，第十一章整章和“抽走抄纸”那一句就没了。现在一章一行、一行九十字，漏了哪一章、哪一行太长，程序一看便知，请它重写；还是太长就在分句处截断。
331. 抄在前面的说明少了半个括号也认得出（`app/planning/conflicts.py::_behind_note`）：给模型看的每一行前面有个括号，写着这一章的日子和必须写成的事。它改写时常把括号一起抄回来，程序会去掉；有一回开头那半个括号没有抄，整段说明就留在了第 27 章的安排里。
332. 改句子时丢了的引号由程序补回（`app/review/chapter_edits.py::_open_as_before`、`_speech_kept`）：模型用 JSON 交回改好的句子，紧挨着外层英文引号的那个中文引号常常漏写。“石槛上头，闸柱脚。”换回来成了没有引号的一句，成了旁白；两句话中间夹一个动作的，丢的正好是最外面的一对，前引号和后引号还是一样多，原来只比个数，就看不出来。现在照原来那一句比：原来整句是说出口的话，引号外面的字也没有动，就把引号照原样放回去；句子换成了另一件事（她没有答话），或者引号里本来只是一个词，就不补。
333. 先出现后引号、再出现前引号的段落，程序自己会查出来（`app/writing/prose.py::closes_first`、`app/review/local_quality.py`）：第 16 章丢了引号以后又审了两遍，都没有人看见，因为全章的前后引号一样多。这种段落一定是错的，不用问模型，直接点名是哪一段，交给改稿的一步去补；改完一处以后，程序查“引号成不成对”也用同一把尺子。
334. 算好的数目不带算式交给写手（`app/planning/plan_facts.py::settled_figures`）：第 17 章的合同里写着“潮上滩：辰时七刻初（官历比实差十刻……）”，巡使在对话里就说出了“差十刻”，可这个数只有主角自己量过、推过。写手看见什么就会给人说什么。现在合同里只有定下来的数目，怎么算的只留在运行记录里给作者看；核对的那一步也多问一条：谁报出的数，得是他那时候知道得了的。
335. 提醒读者的旧事，带着它今天的情形去提（`app/story/anchors.py::anchor_today`）：“读者快忘了”的那一条抄的是作者开书时写的话，“四十贯赌债六月三十到期”。第 9 章旧据已经划销，新据重定三十六贯，第 17 章照旧话派了任务，收账的就又说了一遍四十贯；审校指出来，复判说合同要的就是四十贯，驳回了。现在从账本里找出和这件事有关的几条，把最近两次的进展写在后面，“和前面那句对不上的以这个为准”，规划、写手、审校看到的是同一句；正文里用新数目提到它，也算提过。
336. 摘要里的“他”，对着正文换成名字以后再缩短（`app/story/summary_names.py`）：后面的章只看得到摘要。“廖三夹走六册……；钟四娘收绳，要他找出三十一个人的名字”，缩成一行，这件事就成了廖三的，核对的人手里也只有这份摘要，看不出错。现在写摘要时就要求人人写名字；缩短以前，程序给剩下的每个“他”“她”编号，连同那几章的正文一起问指的是谁，要逐字抄出正文里的那句话，抄得出、名字也认得，才换上去；说不准的留着不动。
337. 人物的说话方式放在一起重新定一遍（`app/planning/voices.py`，master 阶段定完人物卡以后，只给还没有动笔的书定）：人物卡一张一张分头写，谁也没看过别人的，十张里九张都写成了“短句”“话短”，连话多的孩子也是。写到第 17 章，人人一口气五个字，遮住名字就分不出是谁在说。现在一半以上的卡都这么写时，把人放在一起问一次：每人从十种说话样子里挑一种，不许重，再在同样三个场合（不答应、支使人、被人逼急了）各说一句。像不像由程序看：讲理的句子够不够长，顶嘴的是不是反问，算账的先不先报数，不像就连着原因退回去重写。定下的三句放进人物卡的对白范例，写正文和排对白时都看得到。作者自己写的卡、作者改过的说话方式不动。卡上的东西每一场都会回来，所以卡上只写他怎么说，不写他说哪几个字：头一版让它写一两个起头的话，巡使就场场一进门先问今日初几；例句也只许说借伞、修门这样的小事，头一版例句里带着六月三十和四十贯，会被当成真事。主角每一页都在说话，作者没有写过他怎么说话，就不给他最短的和最长的几种：头一版给了他“讲理”，他便句句解释。谁当面怎么叫谁，另问一样，由程序写在说话方式的末尾（“当面叫崔守拙‘崔爷爷’”）：例句里不许出现人名以后，孩子上一章叫崔爷爷，下一章就叫了崔叔。写到一半的书不改：前面几章的原文定着口气，第 18 章忽然换了腔调，读者会以为换了人。
338. 过了期限、又讲过的每日差事，算办完了（`app/story/matters.py::_over`）：“五月十三起每天涨潮上台听鼓，连测十六日”五月廿八就到期了，没有哪一章专门写“办完了”，账上就一直开着，到八月初二还天天催写手“本章要带一句”，写出来一句读者看不懂的“十六日没连上”。现在一件写明了“每天”“连几日”的事，期限过了、后来又有一章说到过它，就不再算没办完。
339. 收账的那一次，看得到每一件没办完的事（`app/story/matters.py::ALL_LINES`）：以前给写手看的和给收账看的是同一张 12 行的单子，第十三件以后的事办完了也没有人知道，“补欠清页五张”两章以后还在催。现在收账时全列出来，写手看到的仍是最要紧的十二件。
340. 人物自己说好的事没有下文，复判不能替他圆（`app/review/second_look.py`）：第 18 章他说好午时以前回来，回来已是下半晌，一个字也没有交代。四位审计员都提了，复判说“他是被塌塘绊住了”，两回都撤掉。现在写明：人物在这一章里说好了什么时候做，到了时候既没有写他做、也没有写他误了，就是漏写。
341. 主角做关键选择以前，读者看得见他舍不得什么（`app/review/weighing.py`，`app/director/final_fixes.py::weighed_draft`）：计划里写着他“放弃”“承担”什么，正文却只写他把东西交出去就往下走，十七章里有六章这样，读起来像办事。问模型“有没有写出代价”，它总说有；问“是哪一句”，就答得准，偶尔漏看，所以问两位，两位都说没有才补。补法是另问一次：先写舍不得的是哪一样（照正文里的叫法，写明出在哪一句），再补一两句 20 到 60 字，插在他动手以前三段之内，别的一个字不动。头一版十七句里有十句只写他手停了一停，读者看不出他舍不得什么，还有一句让他想起自己没见过的人；现在由程序把关：句子里要有舍不得的那一样，要写出这样做了它会怎么样，不许写“想起”“他知道”，不许添前文没有的数目和人，不许插进别人说到一半的话里。前几章想过的不再想一遍，说法也不许重样：第二版的要求里写着“或者不这样做，眼前就省了什么事”，十五句里就有八句带着“眼前省”，现在要求里没有这半句，分句的开头和前四章用过的一样也退回去重写。补完照样审，和前后文对不上就带着原因再试一次，还不行就不补。用的那一句记在计划上，删字的编辑不会再把它当成说破删掉。最后拿真模型给二十二章的要紧选择都补一回，补上的 15 句里有 11 句还是一个模子，所以这一步默认关着，想给某一章加分量时再打开。
342. 排练对白，先排戏重的人（`app/writing/dialogue_rehearsal.py::_parts`）：一章最多排四个人，以前按人物卡的先后挑，排在前面的都是主角的朋友。第 6 章韩敬斋当面逼主角停测，全章最重的一场，他却是第五张卡，没有排到；第 14 章来收私记的邬书手也没有。现在看场景安排：这一场是谁挑起来的、挡在前面的头一个是谁，场次越重分量越大；只是被提到的（“拿钟四娘全家连坐相逼”）不算在场。
343. 待修清单真的交到改稿的人手里（`app/review/repair_list.py`，`app/director/refinement.py::_do_what_was_asked`）：整卷回顾、小毛病清单、“前一章改过了”都会往清单上写要求，按钮上写着“让 AI 自动处理这 12 条问题”，精修却只是把那几章从头审一遍，碰上什么改什么，审完把十二条全部打勾，没有一条给人看过；上一轮打勾的十二条里，有十条的原句还一字没动。“前一章改过了”的几条更早，下一次重建清单就因为“这一章已过审”被划掉。现在精修先照清单改：责任编辑拿着编了号的全章，一条一条照要求改；另一位核对的人看每条“原来怎么写、现在怎么写”，三选一（做到了、做了一半、没做到），做到了的要从现在的正文里抄出一句来，程序核对真有这句，说删掉了的核对真的短了。没做到的把改动撤回，带着原因再改一次；两次都没做成的留在清单上，写明原因，只在选了这一章时才再试。然后才审校。审完再看一遍：后来的改动把哪一条又改了回去，那一条也留在清单上。原来已经过审的一章，照清单改过反而过不了，就整章退回原样，几条都留着。
344. 作者边读边记，精修先改（`/api/project/repairs/add`，“精修任务队列”里的“读的时候发现哪里不对？写一条加进清单”）：读完觉得哪里不对，以前只能自己改，或者整章重写。现在写一句要改什么，下次精修排在最前面。改成了的，记进这一章的章节合同（“作者读完这一章以后要求改过的，和下面哪一条对不上，都以这里为准”），审校、改稿、删字的人都看得到，不会照着原来的计划再改回去。精修弹窗里的“额外要求”也走同一条路：以前只有审不过、要整章重写的章才看得到它，过了审的章等于没有这句话。
345. 一条要求说到几章的，几章都记（`app/review/volume_review.py::_for_each_chapter`）：“第2章、第9章、第12章三处‘厅上认不出左手字，半册不算’改为不同说法”以前只记在第 1 章名下，而第 1 章没有要改的。现在要求里点了名、正文里又真有那句原话的章，各记一条。
346. 主角的从前不止一句（`app/planning/old_days.py`，`app/story/old_days.py`，写作设置里的“从前的小事”）：主角的来历、没好的旧伤、压在心上的旧事，人物卡上各有一句，隔得久了就递给写手提一回。二十章里他想起从前十来回，回回都是同一句“十四年”“晚了二十分钟”，因为递过去的就是卡上那一句。现在开写以前请模型照着卡上写死的几件事，另写一批看得见摸得着的小事（一只磕了瓷的缸、一双晾着的胶靴），记在人物卡的“从前的小事”一栏，作者可以改可以添；每写一章换着递一件，写明碰上什么的时候容易想起来，用过的不再递，快用完了再续。只写卡上已有的事的细处，不添新人、新数目、新因果；和卡上、前文对不上的由程序退回去。
347. 照清单改过的地方，另请一个人从头读一遍（`app/review/repair_list.py::_confirmed`）：拿真模型试第 343 条，十九条意见改成了十几条，可是有几处勾打错了，还有两处改出了新毛病：句子单看是对的，放回原处接不上前后文，或者和后面几章的日子打架。现在核对的人知道一个人有几个叫法（叙述里叫孟川，旁人叫他宋九），引的话由程序先查一遍还在不在；另一个人只看改过的地方前后各几段，说接不接得上、有没有和别处重样、和前后几章的日子合不合，说有毛病的要抄出对不上的两句话，第三个人看这两句是不是真打架。没做成的一条，为它动过的字全部还原，带着原因从原文再改一次；还不行就留在清单上，正文是原来的样子。要把整段挪到别处的，直接写明得由作者来改。
348. 复判只认一半的，改稿的人也只照那一半改（`app/review/second_look.py`、`app/review/focused_critics.py`、`app/review/chapter_edits.py`）：第 20 章有一条意见，说李阿六不该在第一行，“应在第八至十一行”。前半句对，后半句是猜的；复判只认了前半句，可是改稿的人和核对的人看到的还是整条意见，于是第三行的李阿六被挪到第九行，第三行空出来添了一个没有的人。现在复判每认一条都要写明认定的是哪一处、照前文该怎么改，改稿和核对只看“复判认定”这一句。同一章里最后一遍审校已经看出名单错了，它引的前文前面带着“第19章：”，程序对不上原文就当没有依据放过了；现在先去掉这样的出处再查。
349. 上一章末了撂下的事，下一章要有人接（`app/story/matters.py::left_behind`，`app/planning/reader_tasks.py::_aftermath`）：第 20 章收在塘丁大喊“宋九从石槛水沟进的塘，我记下了”，第 21 章韩敬斋带人上门，一个字没提；第 18 章末了的停测令，第 19 章也没有下文。没办完的事一直记在账上，可是账上一共十几件，写手分不出哪一件是刚刚撂下的。现在程序挑出来：上一章才有动静、写在末尾、牵着主角以外的人、这一章的路线又没有说到的，最多一件，排在“还没有交代”的头一条：到这一章怎样了，谁知道了没有、怎么处置，写明白；要是有人故意放着不提，也让读者看出来为什么。计划没有安排的，动笔以前就会被点出来。
350. 拦路的人多拦几手（`app/planning/standoff.py`，写作设置里的“重头戏先排一遍”）：把二十一章的文学点评放在一起看，十九章说的是同一句话：拦主角的人一回就让，紧张泄得太快。写手早就被提醒“挡他的人至少再拦一次”，可是计划里一场只写得下一次拦、一次选、一个结果，写出来自然一拦就过。现在动笔以前，替这一章最重的一场把两边一手一手排好：正好六手，拦的人占单数，第四手才拿出真正管用的，第五手他看见了还是不认。走法有四种（亮得晚、话被拿住、先吃亏、旁人插手），哪种最久没用过就用哪种，免得章章一个样；在场不到三个人，不排“旁人插手”；帮他的那个人要有名有姓、自己要担干系，不能是随便一个旁人。同一个理由说两遍的、把以后的事当成眼前一手的、添了资料里没有的数目的，程序退回去重排。拦的人为什么停手也要写明白；对白排练时各人只看得见自己的几手。结果还是计划写好的那一个。他做的每一个动作都由对方的前一手逼出来：第 25 章的计划写着“撕掉空白角”，没有写为什么要撕，写出来就像没来由的一下。现在排的时候给它一个来由，不另添人和东西；谁撕、砸、摔、烧一样东西，前一手只是问话的，程序退回去：前一手要动了手，来夺、来抽，那一下才是逼出来的。
351. 什么话不能当着谁说（`standoff.py::settle_rounds`，`app/story/chapter_contract.py::unsaid_lines`）：来回多了，说漏的也多：他当着要拿他的人，把夜里私自量的潮时说出了口。现在排来回以前先列一张单子：身份来历、背着人做的事、手里的东西、心里的数，每样最多两条，一条只写一件事，写明谁当着谁不能说。对方早就在场听过、见过的不算（八章以前当面数给他看过的绳结，不用再瞒他）；这一章正要当面告诉他的也不算；视角人物自己还不知道的事也不列：对手瞒着主角的底牌要到第 25、26 章才揭开，写进单子就等于提前递到了写手手里。说法不一样、程序对不出来的，另问一次模型（`_still_kept`）：把书里写过的、和被瞒的那个人有关的几行摆出来（别人背着他说的不摆），问有没有哪一行让他早就知道了，答“早就知道”要照抄那一行，对得上原文才从单子上划掉。一条写着当着几个人的，一个人一个人地问，早就知道的从里面去掉，一个不剩才整条划掉；今早、昨夜才做的，还打算做的，以前的章不可能讲过，不问，照旧瞒着。钟四娘三回到闸口核过他量的潮时，单子上却写着“每日私测潮时”不能当着她说，这样的不再列。排完请一个什么都不知道的人听一遍，他从哪一手听得出底细，那一手就换掉重排一次；重排只许换手，单子照头一回的，免得换几件别的秘密交差。这张单子跟着章节合同走，写手、审校、改稿的人都看得到；计划页里也能看到。
352. 代价落在眼前（`app/planning/price.py`）：一连几章，主角每回付出的都是“差役记下他的名字”，当场什么也没少。现在程序数一数前几章的代价，大半只是有人记一笔的，点出来，请规划的人换成当场就少了的一样东西、一条路、一个人的信任；同时把后面两章要办的事递过去，免得丢掉的正是明天要用的。
353. 说了要办的事，要落到场上（`app/planning/plan_review.py`）：计划的线索一栏写着“裴让之知道他抄过残页”，三场戏里哪一场都没有这件事，写手自然也没有写。现在程序逐条去场次里找，找不到的点出来，请规划的人放进最合适的一场。
354. 书里记着的东西多到递不完时，先递这一章要用的（`app/story/continuity_state.py`，`app/story/memory.py::nearness`）：第 23 章里，他自己私记的潮册和替赌坊抄的五册抄本写成了一本。查下去，账上那时已经有 58 件东西，每次只递得下 30 件，挑的办法是数共有的字：十来张名字里带着“官历”“六月”的旧清页排在最前面，廖三手里的六册抄本、他自己的潮册、铜漏都落在后头，没有递到规划、写作、审校任何一个人手里；东西一过 30 件，连没长好的伤也被挤掉了。现在先递这一章点了名的、在场的人手里的、最近几章动过的；同一种东西只列最近两件，别的并成一行；伤写在最前面，不占东西的名额。“已经确定的事实”“没办完的事”“谁知道什么”“全书底线”和给审校的依据也不再数共有的字，改成越少见的词分量越重、越长的句子要对上越多：第 9 章当面约好的“八月核账，五册抄齐”，以前同样没有递到第 23 章。
355. 照清单改完，新旧两稿逐句对一遍（`app/review/side_by_side.py`，`app/review/repair_list.py::carry_out`）：真模型照清单改了 51 条，逐条读下来，大半改得好，可是删一句带走了旁边一句，新写的话三段以后又说一遍。这些没有人问，也就没有人看见。现在旧句子和新句子一句一句对：少了的，现在哪一句还在说，是谁要求删的；多了的，是照哪一条写的。一句话里六成以上的字在另一稿的同一处还连着在，算改过的句子，不算新添，也不算丢了，这由程序认：头一版叫读的人自己认，22 遍里把 12 句只换了几个字的原话说成多出来的，编辑照着删，把原稿的好句子删掉了。头一版还问“这一句里有没有要求没说的实事”，问出来的二十来条，不是要求里本来就要的，就是无害的小动作，也去掉了。新写的话和隔着几句的别处有七个字以上一样的，程序直接点出来。这些随第二遍退回去改；改不成，第一遍的稿子照留。编辑说“本章不用动”，可是要求里引的原话就在这一章里的，不算做完，要再看一遍；作者自己写的意见，推掉一次也要再看一遍。
356. 从前的小事，由现在碰得上的东西勾起来（`app/planning/old_days.py::_life_now`）：第 346 条备出来的小事，一半是吃的，还有几件要靠书里那个年月没有的东西才想得起来。现在把前面几章进出的地方、手边的东西一起递过去，想起来的那一刻要写在这些地方、这些东西上；吃的喝的最多三件，没有干过的行当不写。
357. 只精修几章，不算全书的一轮（`app/director/refinement.py::_what_was_refined`）：书写到一半，挑一章精修，完了却说“连续 3 轮精修，定稿分仅变化 -11 分，请人工处理”。那是给全书精修看的话，几回分开挑的几章不该算成三轮。现在挑着精修的、没写完的书，只说每一章从多少分改到多少分；是不是该停，只拿全书精修的几轮来比。
358. 两样相像的东西各是各的（`app/planning/things.py`）：第 23 章里廖三来点替他抄的五册，翻开的却是主角私记的潮册，还按住作废的那一页问是不是拿来糊弄他。根子在分卷的路线，那时就把两本写成了一本，逐章计划照抄，审计划的人又把唯一分得开两本的“私记”二字删了。直接问“计划有没有写混”，模型总说没有。现在先认清楚计划里每样写着字的东西：全名、是谁的、里面是什么、计划里怎么叫它；再把只说了“那一页”“那一行”的单独列出来，每一处分两头各问各的：写上去的时候那人在办什么事、这种事前面几章一直记在哪一样里；后来翻到它的人是来看哪一样的。两头对不对得上由程序判。单子上要许它写计划没有点名的那一本：一叫它“计划里没提的不写”，偏偏漏掉的就是计划忘了的那一本，九遍只认对三遍；先问“那一页”再列东西也不如先列，两头常常答成同一本，十八份对十三份，先列东西对十七份。让模型想过再答更差，想来想去总能把两头说圆，六遍只认对一遍；直接答价钱只有十分之一，一次问两遍，有一遍看出来就算数。计划写“五册”，事实里有七月交走的“六册”，它会拿六册的名字去顶，由程序照计划的数目改回来。翻自己的东西不算写混，那一行自己写明了是哪一本的也不算。改计划要先想再写：照他自己的算盘，他翻看这五册真会按住不放的是哪一处，对方拿什么答他；不叫它想，它就随手换成一块墨渍，还把主角私下量的数写进了别人的册子。交给它的只有计划里和这个人有关的那几处（叫他名字的，和接着叫“他”的），前面的字一个不给动；它自己先列出改完不该再有的说法，程序逐处核对，还有的、没有改的、添了数目的退回去重写一次。手也不能伸长：“谁还不知道什么”说的是他不知道的事，改前改后都对，又是读者等着揭的扣子，编的一本小书里“周敏不知道座机夜里会响”就被它换成了不相干的一句，章末那一问也跟着没了；这几行现在不拿给它，别的行里找不到那一页的影子，它改了也不收，它把同一行前面的话又说一遍的，由程序去掉。改不成的写进“不能发生”，提醒作者；作者锁定的路线不动，只提醒。认出来的全名和计划里的叫法跟着合同走，两样都这么叫的不写，写手和审校都知道“那一页”是哪一本里的。写作设置里的“分清相像的东西”可以关。
359. 章章都停在有人提笔写一行上（`app/writing/worn_words.py::another_end`）：写完的 23 章里有 9 章这样收尾，第 20 到 23 章连着四章都是塘丁在窄条上添一行、坐回原处。头一回是威胁，到第三回读者已经合上书了。现在程序看前三章的最后一段：有两章停在有人写字、记账、合册子上，就在写最后一场时告诉写手是哪几章，叫他停在别的上面；一章之内，上一场刚这样收过，下一场也提醒。合同里写明要动笔的不算。
360. 头一回说破，听的人先接住（`app/planning/confided.py`）：主角瞒了二十三章，第 24 章才对人说出自己是谁、六年前误了谁，用三种力气各写了一遍，两遍里听的人开口就问误了工谁来担。来由在写前排戏那一步：他说的话在那里只是一张牌，而拦路的人照规矩看见了牌也不认，谁也没有想过她听了会怎么样。现在先逐场认一遍：他自己的来历、做过的亏心事、亲眼看见却不肯说的事，头一回当面说给不知道的人，才算说破；对方早就知道的、只是报信传话的、话到嘴边没有说的，都不算，还要逐字抄出计划里他说出口的那几个字，抄不出来不算。认出来的，再替听的人想五样：头一个念头把它当成什么（只从他自己过的日子去想），追问哪一处，对方怎么用他懂的话答，从此待他哪里和先前不同。排戏时这一场换一种走法：说破放在第四手，第五手必须先接这件事本身；说的人就是拦路的人，次序对调。这几样同时交给写这一场的人和两个人各自的对白排演，写进合同由审校核对接住了没有。用真模型试了十份，又改了四处：他有两件事要说的（自己是谁，又误过谁），不让他一口气说完，头一件有人问过了才说第二件，这一场排八手，不然听的人总是只接后一件；追问写成“凭什么信你”的，程序认得出是先前拿来拦人的老话，退回去换一问；抄来的那几个字换了人称也认，编了台词的退回重答；请人办事、报查到的结果单列两类，不再混进来。再试一回，六份里听的人都先问“原来那个人哪去了”，再问晚了多久；又收两处：旁边有听不得的人，开口以前先把人支开，不靠一路咬耳朵；头一问的回答里已经带出第二件的，退回重想。主角自己说破的那一场就是这一章的重头戏，篇幅跟着给足；别人说的不挤掉主角那一场。计划里“说”字到处都是，所以平常只看“说出、坦白、认下、告诉”这样的话，这一章要揭一个悬念、靠谈心推进的，有个“说”字就问。对白排演时，章末那句话只告诉说它的人：另一个人先知道了，会抢着替他说掉。照这样正式写了一章，听的人接住了，第二件却乱了次序：计划只说“停一停再说第二件”，没有人逼他，写手就让她先问“为什么非再核一遍不可”，他才把那件事讲出来，等于她问了一件还没有听过的事。现在多想一样：听的人拿自己正担着的人和事逼回来哪一句，他绕不过去才说第二件，那一句里不许有第二件的影子；这一场排十手。听完第二件的回答只答没听过的那一点，把刚说过的又说一遍的退回去；“二十分钟”这样听的人不会数的长短，要么换成刻，要么让她当场问。正文里真的问早了的，程序自己认得出（`app/story/asked_too_soon.py`），先问后说的两句都抄出来，叫改稿的人把次序换回来。
361. 每章下多少功夫（`static/js/features/settings/effort.js`）：写一章要花多少钱、等多久，原先散在十几个开关里，作者看不出哪一个贵。同一章用三种力气各写了一遍再量：什么都不先想，一章七美分、两分半钟；都先想，二十六美分、二十分钟，多出来的钱六成花在审校先想那一项上；只有规划和正文先想、审校合起来读一遍，十二美分半、七分多钟，写得不比全开的差。现在“模型设置”里有省着写、标准、细写三档，选一档就把审校预算、三个“先想”、排重头戏和文学评审一起调好，每一档写着量出来的价钱和时间；这几个开关单独改过、和哪一档都对不上的，照实说是自己搭配的。各开关后面写的价钱也照实测改过。
362. 照要求删掉的，不再催着写回来（`app/story/taken_out.py`）：整卷回顾要第 11 章删去一段插在争执中间的回忆，改稿的人删了，计划里却还写着“眼前的事让他想起那一晚”，审校照合同说少了这一样，后一步就在廖三算账的中间又补了一段，比原来还突兀；清单上因为原话不在了，照样打了勾。现在删掉的话跟着这一章留下来：合同里写明这是照要求删的，没写到不算缺失，也不要换个地方补；计划里还催着要它的那几条松开；打勾以前再看一遍，新添的句子里有没有把删掉的那件事换个说法又讲一回，讲了就留在清单上，写明搬到了哪里。删的只是重复的一处、别处还在说的，不算。
363. 等着的人自己来了，东西给没给要说一句（`app/planning/face_to_face.py`）：钟四娘传话说全页不拿来就不谈，书手连夜誊清压在砚下，第二天她自己上门，头一句就问全页，听说压在砚下，后来谁也没有再提，空着手走了。规划把“送去旧闸口”留到了后面，没有想到等的人已经站在眼前。现在审计划时程序对一遍没办完的事：东西已经备好、还没有交到手里，欠的人和等的人又在同一场见了面，计划里就得有半句：当场给了、收在哪里，或者为什么这一回不给、改到什么时候。
364. 能算的不交给模型算（`app/story/time_words.py`、`app/story/gap_slips.py`）：他晚报了二十分钟，听的人只懂时辰和刻。叫模型换成她的说法，它写“一支香烧到一半那么长”，多算了一半，或者原样留着。现在按书里的尺度由程序换算好摆进输入，二十分钟是一刻多，一支线香的三分之一；答完还留着分钟的，程序替他换过来。官历和真潮一天比一天差得多，计划却写“七月初十和八月十一两回实测都差十刻”，头一回其实是五刻：凡是写明了哪一天的差数，程序都照尺度表核一遍，计划、排戏和正文三处都看，差一刻以内算量得不准，不报。他自己的误差、别人报的数、比昨天晚多少、往年的事，都不是这一样，不去碰。二十三章旧稿里一处都没有冤枉。
365. 他说出第二件，要答上她问的那一句（`app/planning/confided.py`）：她问“凭什么叫六十二户听你的”，他讲六年前有个人因为他没有回来，动人，可是没有回答。现在问的是凭什么，计划里就得多写半句：出过那样的事，眼前这一件他要怎么做、拿什么去担；写在最后一手，写手也看得见。问法里不给现成的开头：给过一句“有过那一回”，八份答案七份照抄。应下一件事、说自己认什么担什么，另外算一类，不再当成头一回说破。
366. 一处小瑕疵不丢掉整场的排法（`app/planning/standoff.py`、`app/planning/amounts.py`）：“八月十一两回实测”被读成“十一两”，说是编出来的数目，两次都退回，一整场重头戏就照原计划写了。日子现在不算数目；一手写长了、又来一遍、差数不对这样的毛病仍旧退回一次，再不改就用瑕疵少的那一份，只有手数不对、替人泄底、数目凭空来的才不用。一句话收了两回后引号、只开了一回的，写完当场补好，不占审校一轮。
367. 人物卡上写他眼下要什么（`app/story/authority_text.py::goal_line`）：写手拿到的卡片早就写着“当前目标”，规划、排戏和审校看的那一张却一直是开篇的一条，八月里廖三还想着“六月三十前收齐四十贯”。现在两边是同一行：眼下想办的是什么、从哪一章起，一开始想要的又是什么；重写前面一章的时候，只给那一章以前的。
368. 说破的那一场，谁拦着由程序定（`app/planning/confided.py::in_the_way`）：计划的“受阻”里写了两个人，塘丁坐在门槛上，钟四娘只认绳结。让模型自己挑谁拦，塘丁占了五手，最该追问的她只剩一手，没有人逼，他自己就把旧事说了。现在拦的人写进输入，单数的手都归他，在场的别人做什么写进对面那几手；只排一场的，场次号写错了也认。
369. 时候长短，一出口就用听的人的说法：让他对她说“二十分钟”，她听完只顾问那是多久，最重的一问花在一个数上；写成“一刻多”的几份，她问的是“为什么不先喊人撤”。现在计划里就换好，追问挑那件事里最重的一处；写手也看得见换算，原来的说法留在他心里。提到好几天的差数，程序先把那几天各差多少列出来（`gap_slips.py::gaps_note`），“两回实测都差十刻”这种没写日子的话事后没法核。
370. “她记住了”不是又记一笔账（`app/planning/price.py`）：代价总是记一笔的检查把“他是谁这句话交到她手里，她记住了”也算进去，叫改稿的人另找一样当场就少了的，它就让她拿自己的麻绳把要来取的那一页捆住，说十五以前不许解。
371. 改了期也算交代（`app/planning/face_to_face.py`）：“十三他送”“塘丁拦着，改到八月十五由老周送去”已经写明没给、为什么，写在后一句里的程序没认出来，改好的计划反被退回。现在连着看两句，认得日子加送、交、给。
372. 过期的差事只问结果，不给选项（`app/story/matters.py::CAME_OF_IT`）：原来写的是“办成了、宽限了，还是误了”，改稿的人挑了中间那个，凭空多出一句“底下批的是宽限一日”。现在问办成了没有、因为什么，前文写过缘由的照前文说。
373. 早先问过的，等他开口那一章顺带答上（`app/story/long_quiet.py`）：第 2 章问过“崔守拙为何准宋九明晚自己上台挂灯”，往后每一章的计划都看得见它搁了几章，可每一章都有更急的事，一搁十六章。隔得久不是理由，轮到他说话才是：一条问某个人缘故的旧线索搁了八章以上，路线里写着这个人说出、承认、开口的那一章，就把它列成要交代的事，一两句带出来，不另开一场，不添旧事；全书最后三章，他在场就算。总纲定了哪一章揭开的不在内，同一条最多要两回。
374. 回头重读前面的章，看得见那时候的悬念（`app/story/as_it_stood.py`、`temporal_context.py`）：一条伏笔是一行，哪一章推进了它就把原来的话盖掉。精修第 8 章时，行里已经是第 22 章的话，后面的事这时还不能知道，程序就把整行收起来，第 8 章看到的是一张空单子，于是照着正文把老问题又立了一遍。精修完 22 章，多出六条换了名字的，往后三章的八个位子被它们占去，欠的债和封着的纸卷反倒没有人提醒了。现在每章在自己的结算里留下它写过的那几句，要看某一章以前的样子，就从前面的章拼回来；人与人之间的关系一样处理。旧书没有这份底子，伏笔照当初立下时的话显示。
375. 后面的章已经立过的，不许换个名字再立（`memory_extraction.py::thread_state_block`）：重读中间一章的记忆时，除了那时开着的伏笔，再给一张后面各章已经记着的题目，只有名字，不说后来怎样；正文里露出来的是同一件事就填那一条的编号。
376. 同一件事记成两条，合成一条（`app/story/same_question.py`）：“另外半块潮牌在谁手里”和“半块‘宇十七’木潮牌的来历与另半块下落”，字面上重合得太少，程序认不出是一件，却认得出它们挨得近。现在故事弧收尾和每次精修完，由程序挑出挨得近的几对，模型对每一对写下读者两边各在等什么，再从“一件事、一前一后、两件事”里选一个；云端模型同时问三遍，两遍说是一件事才合并。被并掉的那条多问的半句接到留下的一条后面，什么也不丢。作者自己定的问题永远留着，分清过的一对不再问，还没写的章里提到旧名字的一并改过来。
377. 揭晓的那一章，每一场都问一遍有没有说破（`confided.py`）：计划写的是“认下自己不是宋九”，程序只找“说、讲、告诉”，全书最重的一场就没有问过听的人怎么接，她听完只把原来的要求又说了一遍。现在凡是揭晓、谈心、了结伏笔的章，每一场都交给模型看，有没有由它说；别的章仍旧先由程序筛。
378. 一回说话不摊成一整天（`app/planning/long_stay.py`）：计划里她早上从后檐溜进来，午后把话说开，入夜才走，三场连起来其实是一刻钟的事，照着写就成了一个见不得人的人在屋里坐了一天。现在程序认出这种排法：一个人在这一场才进来，隔了四个钟头以上的一场里还在原处，中间没写他走过；审计划的人只要定下他是几时来的，后面几场自动接着往下写，日子不许动，时间地点那一行由程序照场次重写。
379. 出场的人，卡片一张也不丢（`app/story/authority_text.py::render_people`）：排“谁拦谁、听的人怎么接”的那几步，人物资料只留三千多字，按谁先被提到排，放不下的整张不给，还落在“本章没有提到的人物”下面。二十四章的计划重跑一遍，十九章丢过人；孟川说破身份那一章，丢的正是听他说的钟四娘。现在按戏份排，主角在前；放不下就从戏份最少的开始写短：设定、不可写偏、性格、说话方式、秘密、现状和眼下的目标都在，只去掉长长的已知清单；再放不下才写成一行，也注明他这一章在场。云端模型读得快，这几步和写前核对一样给足篇幅。
380. 还没揭开的谜底，谁也不能先知道（`app/planning/learned.py`、`app/story/epistemics.py::not_yet_known`）：人物卡是知道全部底细的人写的，主角的卡上写着“原来的宋九是被人推下望潮台的”，旁边另有一栏写着这件事他“后来才听人说起”。这一栏从前只在第 1 章给写手看，因为往后有一半他已经知道了；于是第 24 章钟四娘问起原来那个人，三份计划里有两份让他答“被人推下来的”，而前面二十三章没有人告诉过他。头一版把卡上三十七件全交给模型去查谁还不知道，它有二十件答错：天天在台根听鼓的人，成了不知道这座台要敲鼓。书里不会专门写一句“他知道有鼓”，查不到不等于不知道，而一个人忘了自己早知道的事，比说漏嘴更坏。现在只看住一种：和全书哪一道谜底是同一件事的，到揭开它的那一章为止；别的一概不说。有没有人提前告诉了他，仍然让模型对着书里同他有关的各行去找，指得出是哪一行才算，云端模型同时问三遍，过半说没有才写上卡；没有写到他的新事，就不花这次调用。每一个读人物卡的步骤都看得见“书里还没有让他知道的事”，重写前面的章时按那一章的时候算；可以起疑、去查，不能当成已经知道的来说。
381. 说漏了就退回去（`epistemics.py::gives_away`、`confided.py`、`standoff.py`）：排好的问答和一手一手的对峙，凡是他嘴里说出了自己还不知道的事，程序指出来退回一次；说破那一场再改不掉，就换成“他照实说，这个他也不知道”。只问不答不算说漏，“另外半块牌在谁手里”本来就是他要问的。
382. 上一场还在的人，这一场也在（`confided.py::others_there`、`long_stay.py::goes_on`）：塘丁坐在门槛上，写在前一场和后一场里，中间说破的那一场没有提他，也就没有人想他听不听得见。现在同一处地方紧接着的两场，前后场里的人都算在场，要先有一件看得见的事把他支开，或者两个人挪到听不见的地方。
383. 改了时候，别处跟着改（`long_stay.py::stay_message`）：一回说话从一整天收成一个时候以后，后面还写着“当夜回塘”。现在程序把写着时候的几处一并点出来，和新定的时候对不上的同时改；真模型三遍里三遍没有理会“当夜”，所以改到白天以后，“当夜回、当晚走”这一种由程序直接改成“当天”，问的是从前哪一夜的不动。
384. 核对记忆和分步提取的字数上限放宽（`memory_check.py`、`memory_extraction.py`）：对照正文核一遍记忆，六十三次里有十七次想到一半就被截断，花了钱没有结果。
385. 自己讲不清的来历，不替他讲清（`confided.py::_explained`）：主角醒来成了另一个人，头一回说给人听，三份计划里三份让他顺口带一句“醒来就在这身子里”。这是全章最奇的一句话，听的人却没有反应，接着问官历；有一份她还反过来问“这身子怎么落到他手里”，而没有人对她这样说过。现在凡是这一类主角说起来历，只写他睁开眼看见的、旁人管他叫的，怎么会这样他也不知道；听的人只能从他说出口的那几个字里去问。计划里明写着要说破附身的，不管。
386. 悬念的名字和要答的事，过了那一天还得读得通（`thread_ledger.py::lasting_title`、`still_wanted`）：第 2 章立下的“崔守拙为何准宋九明晚自己上台挂灯”，到第 24 章还叫这个名字，读起来像明天的事；要答的里面还留着“七月初十头批是否过关”，那时已是八月中。现在立名字时去掉“明晚、今夜、昨日”这样的字；立下以后又过去了的那一天、只问那天是否如何的半句，不再递给排章的人，底账里照旧留着。说着“那夜”的旧案、“起逐日”的长事不算过期。
387. 前一场演过的，重头戏不从头再来（`standoff.py::_picked_up`、`_seen_in`）：第 24 章的计划里，钟四娘在第 2 场按着麻绳问“凭什么让六十二户撤”，孟川翻开潮簿念水痕；第 3 场是重头戏，排出来的头两手又是这一问一翻。排的人看得见全部场次，又被告知“先拿受阻写的那一样拦住他”，就从最顺手的那句开始。现在前一场挡着他的人这一场还在，程序把那一场停在哪里写给它，叫它从那里往下走；排出来的一手和前面哪一场的受阻、选择、结果有一半以上的字重合，又不是这一场自己要演的，就点名退回一次。
388. 章末那句话，不在前一场里先说一遍（`plan_review.py::_unstaged`）：伏笔里写着“她拿绳结压话，说报晚了绳上还得添结”，程序在各场里找不到，就要求补进一场，其实那正是章末的最后一句，于是她在第 2 场说一次，走的时候又说一次。现在章末结果也算落到了场上。
389. 改了叫法，全章跟着改（`plan_facts.py::_renamed`、`_followed`）：写前核对把两场里的“午时初刻那页”改成“今日酉时六刻那页”，冲突、转折、态度变化和“哪样是哪样”里还是旧叫法，写手手里同时有两页。现在各场都不再用的旧叫法，讲整章的几行和路线一起换掉。只认“某时某刻那页、某日那夜、第几行那条”这种拿时刻、日子、数目当名字的；单说一个时刻的不动，官历写的和实测的本来就是两个。作者锁定的行不改。
390. 当天该办的小事，过几章就不再催（`matters.py::OWED_FOR`）：第 12 章一句“酉时前还钥匙”，正文没有写还了没有，十二章以后的计划还被要求“本章要带一句”，于是编出“钥匙仍未还，两个人都不敢提”。现在头三章照旧提醒，再往后改说“用不着它就不提，也不另编一个结果”；写着多少贯、多少册的不在此列，欠的债没有人会忘。
391. 接住了就了结，不再算欠账（`hook_ledger.py::hook_state`）：章末留下的事，下一章接着往下走了，账上只把期限往后挪两章，再过两章没有人提，它又成了“欠账”。写到第 24 章，二十三个章末样样都有下一章接住，账上却欠着七条，写手被要求“本章结尾不要再开新的悬念，优先兑现上面这些”。现在有一章接住（兑现或推进）就了结，还没说完的事归伏笔账去跟；只有始终没有哪一章接的才算欠账。
392. 等的人自己来了，从前没送到的缘由就不作数（`face_to_face.py::_lies_ready`、`plan_review.py` 的“当面没有交”）：全页誊清了压在砚台下，因塘丁守门没有送出去；她自己从后沟翻进来，计划却照抄这条缘由，说塘丁守门她带不出，改天他自己送。现在问题里只说东西已经备好、她来了，不再把旧缘由递过去，改法也只有一条：当场交到她手里，收在哪里，跟前有不该看见的人就怎么避开。只被提到、还在路上的那一场不算她来了。
393. 刚哄过他，转头又当着他的面露了馅（`app/review/in_hearing.py`）：计划里写着“塘丁不知那叠纸是六十二户的名单”，主角刚哄他说是“草纸”，邻人就隔着他的头顶问“全页呢”，主角答“誊清了，压在砚台下头”。四位审校都看过那一行，都没有发觉。试过三种问法都不成：叫一位读者去找“离这件事最近的一句”，他抄来的是“草纸”，正好是遮掩的那一句；把两句都摆出来，问他“听到这里明白了没有”，四遍都答没有，因为他没有听见“六十二户”这几个字；叫他先给十六句话逐句写明“说这句话时他在哪里”，他十六句都写成“他自己说的”，把“他”认成了主角。现在不问他知道多少，也不说“他”。正文里说出口的话，凡是和“他还不知道的事”有字词相合的（数目整个算，人名连同别称，东西连同计划里的别名），由程序一句句找出来，连同它的问或者答；同一件事的先后两句由程序配成一对，每一对单独问，句句写出这个人的名字：先前那几句里他当面听见过的最后一句是哪一句（照抄，不填号码：填号码时八遍里七遍写成了段号），后来这一句是当着他对别人说的，还是对他说的，两句合不合得上，听见以后他有没有觉出来。“他还不知道的是什么”不给读者看：给他看了，隔着两间屋说的话他也算成听见。当着他对别人说的、和他先前听见的合不上、那以后正文里他又没有反应的，单独再问一次：那句话说出口时他还在不在跟前，有没有觉出来。叫读者自己去找他在哪里，八遍里六遍抄来的是后一夜的“塘丁在门槛那头坐着，隔着值房，看不见后檐”，因为那一句写得最明白；现在由程序往前找，把露馅以前最后一回写到他的那一句（引号里提到他不算，人物卡上的别称算）摆在问题旁边，只问这两句之间他走开了没有，抄来的句子不在这中间就退回去重答；前面一回也没有写到他，就是还没有到，不问。两样都站得住才算问题，不再交给一般的复判：复判拿计划里“塘丁不知怀里那叠纸是全页”去量，说他没有把两样并成一样，所以不矛盾，八遍里报对的六遍都让它撤了。配不成对就不问。跟“逐段校读”一起开关。
394. 读者已经读过的原话，不是改稿的依据（`story/evidence.py::told_before`、`review/chapter_edits.py`）：审校说“这一句和上一章重复”，依据一栏附的是上一章的那一句；改稿的单子上，依据一律写在“以此为准”下面，改稿的人就把上一章那句一字不差抄了进来。录下的答案里，这样的单子有三十三条，五处越改越像。现在这一类写明“读者已经读过的原话，这一处要写得和它不一样”；改出来的比原来更像那一句，退回一次，再犯就不采用。这类问题也不再记进“写错、还没有改的地方”递给下一章。
395. 没有人挑毛病的句子不顺手改（`chapter_edits.py::_to_the_point`）：改稿的人看得见合同，常把好好的一句拉回合同里的原话：“晚了一刻多”改成“晚了二十分钟”，章末那句“绳上的结我自己添”改成前面说过的一句。以前问他“这是为哪一条改的”，他随手写一个号码就过了关。现在由程序认：落在这条问题的位置或同一段里的，换掉的字词在问题里说到的，或者跟着这条问题别处的改动走的，才算；都不沾边的不采用，事件里写明有几处。照“读后意见”改稿不受这一条限制，那里有自己的核对。
396. 要揭开的那件事，不会被当成读者早就知道（`planning/reader_tasks.py::known_before`）：第 25 章要让读者明白“另半块宇十七牌是废闸闸官半牌，收存人韩敬斋”，规划却被告知“第 21 章讲过，不当新发现”。第 21 章只说过那是废闸的旧牌：后半句去掉人名剩三个字，太短，从前就不去找了，凭前半句就算讲过。现在每一个分句都要在前文同一处找得到，短的也算，点了名的那个人也要在那里（用哪个别称都行，主角除外，叙述里他常常只是“他”）。真书三十条路线里，从前判“讲过”的三条错了两条，现在只剩对的那一条。另外，手动规划后面的章时，前面有一章还没有写，这里会报错，也改好了。
397. 见过的东西，不会被说成“明确不可知”（`story/epistemics.py::kept_from_him`、`_kept_lines`）：记忆里标了“私下”的事，凡是没有写明谁知道的，从前一律算作别人都不知道。第 25 章要找另外半块牌，规划却被告知，验过牌的巡使、收过牌的闸官、比过牌的通判都“明确不可知”那半块牌：知道的人被写成不知道，正是“人物忘事”。现在只有三种才算：事情本身写着瞒着、没说、贴身藏着、只在心里想过的；作者锁定的；他当时不在跟前、事情里也没有他的（这一种只说“书里没有写过他听说”，不说他不知道）。他自己的知情里已经有意思相近的一条，就不再列，字词越少见的越算数。同一件事从前在每个人名下各抄一遍，九个人就是九遍，现在写成一张表：一件事一行，后面写明谁不知道。二十四章合起来，这一段从一千多行减到一百多行，规划、写作、审校看到的是同一张。
398. 一只手只有一处伤，旧伤好了就不再算（`story/continuity_state.py::injury_states`）：“右手两指断伤”和“右手两指断伤（裹布）”从前记成两处；第 3 章磕破的膝盖一直“恢复中”到第 21 章，第 22 章又磕了一回，却写成“新伤（第 3 章受伤）”。现在括号里的话不算伤的名字；隔了三章以上又写“新伤”的，从那一章重新算起；轻伤五章没有再提，就当已经好了。
399. 挪动过的一句话，两头一起改、一起退（`app/review/moved.py`、`page_reading.py::taken_back`、`chapter_edits.py::_whole_moves`）：第 24 章改稿时，“他起身把通后檐的板门掩上”从说破身份之前挪到了报时辰之前。放进去的那一处，校读的人说和前面接不上，单独退了回去；拿出来的那一处没有人管，门就再也没有人掩，他敞着门说破了身份。现在退回一处改动时，先看它是不是一次挪动的一头，另一头也一起退；改稿时有一头没改成（引号不成对、位置重叠），另一头也先不动，并且告诉改稿人两处要一起改。
400. 上一章不总是昨天（`story/day_count.py::day_names`、`matters.py::yesterday_line`）：第 24 章在八月十二，第 25 章在八月十四，日子表上明明写着“2 天前”，计划里塘丁还是问“昨夜屋里谁说话”。上一章不是昨天时，日子表上写明“昨天”“昨夜”说的是哪一天、上一章那天夜里该叫什么；写前核对时，把计划里带“昨”字的几行点出来，逐行看说的是哪一天的事。
401. 自己弄明白的事，一步一步揭开（`app/planning/found_out.py`，跟“重头戏先排一遍”一起开关）：全书问了二十四章的“另外半块牌在谁手里”，第 25 章由主角自己对出来，写出来却像念清单：牌一按上去，“收存人三字：韩敬斋”跟着就报了，主角自己也没有停一停。别人开口告诉他的事，`confided.py` 早就排好听的人怎么接；他自己看到、对上的，计划里没有一处写它是怎样揭开的。现在凡是有一条悬念在这一章兑现，动笔前先问：路线写着这一章要让读者明白的那件事，他是自己查实的，还是只起了疑心、碰了壁、听人说的、到章末还不知道。起先凡是叫“揭示”的章都问“他查出了哪一件”，每一章它都排得出一件来：第 17 章把“牌账一时核不了”当成答案，第 20 章提前五章把韩敬斋认了出来；所以没有哪个问题在这一章有答案的，不问。只有自己查实的，才往下排次序：在这以前他当是怎样，先看到的是哪一样、只对得上哪一半，接着哪一下让他落到那几个字上，那一刻身上看得见的停顿，谁不能看出来，然后做了哪一件事。程序核对：那几个字从路线的那几行里抄，“先看到的”里不能出现，“接着”里一定要有、而且不能是旁人念出来的，写在纸上的字不能写成摸出来的，停顿不能是哪本书里都有的那几样，也不能把后头才做的事提前做了（刚认出名字，“空白角已经撕到一半”），然后做的事要照抄计划（不抄，它让主角当面去问巡使“大人是来查历错的？”）。次序立得住、只是小处不好的，再问一回，还不好就把那一小处去掉。排好的次序交给写这一场的人（揭开以前这一场里不出现那几个字）、交给合同（“自己弄明白”一条，审校照着查），也交给排交锋的一步：认出来的那一下单独占一手，不和撕、抢、递挤在一起，也不由别人先说出来。计划页上看得见。只管我们跟着看的那个人；有人当面告诉他，或者这一章里主角要说出自己瞒着的事，就不排。
402. 替别人传的话，不占重头戏的地方（`confided.py::_his_own`、`price.py::main_scene`）：主角头一回说出自己瞒着的事，那一场就是全章的重头戏，不管计划给它多大。第 25 章里主角只是把豆子夜里看见的转告裴让之，也被当成了这样的一场：六手交锋排给了它，来帮忙的裴让之因此成了拦路的人，计划里标着“重头戏”的那一场倒没有人替它排。现在程序看他说出口的那件事说的是谁：说他自己的，才算；转告别人的见闻，照样排好听的人怎么接，重头戏还归计划里标的那一场。
403. 这一章就要让他知道的事，这一章里他说得（`story/epistemics.py::kept_past`）：“还没有让他知道”的清单，到揭开它的那一章开头还留着，排交锋时他听完再提起，就被当成“说出了他自己还不知道的事”退回去。现在排场次的三步只看住这一章以后才揭开的。
404. 当着众人、当着仇人的面作证，是另一种走法（`confided.py::_third_there`、`_testimony`）：第 26 章里守台人要当众说出他看见是谁推的，被指的那个人就站在跟前，说他左眼瞎、看不清。照原来的排法，说的人和听的人里总有一个算拦路的，旁边的人还要先支开：真正不认的那个倒没有位置，“当众”也写不成了。现在程序看计划里“受阻”写的是谁在动作：既不是说的人也不是听的人，单数的手就归他，照“作证”的次序排八手（他有第二件要说就是十手）：压下来、摆出来不认、加码、说出口、当众拆这句话、听的人接住、拿自己管得着的一样压下来、说出口的话收不回去。计划里写了“当众、当堂、当着谁的面”的，不再叫把人支开。
405. 从前那句没有照实说的话，由他自己认下来（`confided.py::_said_otherwise`、`epistemics.py::take_back`）：守台人第 13 章对主角说过“剩下那个没看清脸”，第 26 章却说看见了是谁。人物卡上只写着“真话谎话都算，再提起时要和那次说得一样”，写手于是两头都写，读者只当作者忘了。现在有人说破一件事以前，把他从前当面说过的话（听过的人今天在场的才算）和今天这一件摆在一起，逐条问能不能都是真的，对不上的那几个字要逐字抄出来，程序核对过才算数。写手、排练和合同都收到这一条：他自己认下来，只用半句说那时候为什么；审稿也不再当成前后矛盾。这一章定稿以后，那句旧话记着“已经认下”，后面的章不会再照着它说。
406. 没写月份的“初十”，跟着前面那个日子认（`app/story/bare_days.py`）：八月十二那天他说“七月初三、初七，你拿水痕对过。初十我到旧闸口当面报数”，说的是七月初十；审校手边正好有八月初十那一章，报成前后不符，复判也认了，好好一章扣掉 8 分，还把“应当写成什么样”留给了后面的每一章。现在同一段里前面写过的月份由程序往下推：比前一个日子大的是同一个月，小的是下一个月，还没到的不算；推出来不是本月的，写在编了号的正文下面告诉每一位审校，写过那一天的章号也一并给出。
407. 核对伏笔时，摘录带上前后两段，进展里提到的人要真的在场（`thread_repair.py::_backed`）：“他出来递过去：‘全页。’”没写递给谁，单看这一段，模型把上午来过的邬书手写成了收下名单的人，后面每一章的计划都照着这个来。现在摘录带着上一段的末尾和下两段的开头；写进账本的那句话提到的人，要在引文前后十段里出现过，或者本来就是这条线上的人，不然只留原文那一句。
408. 一章跨两天，“昨夜”照那一场自己的日子算（`app/story/scene_days.py`、`matters.py::yesterday_line`、`plan_facts.py::yesterday_rows`）：第 25 章记在八月十四，头一场却是八月十三傍晚。程序对谁都说“昨夜是十三”，于是写对了的“昨夜”被改成“前夜”，三轮审校都没有拦。现在程序照每一场的时间往下推（写着次日的加一天，没写的接着前一场），一天一行，告诉写手、审校和计划核对：这一天说“昨夜”指的是哪一夜。计划还没有时先说一句，要是有一场排在前一天，那一场里的“昨夜”说的才是上一章那天。
409. 约好的事没有办成，后果跟着来（`matters.py::CAME_OF_IT`）：第 23 章说定“三日实测缺一日，具文不发”，第 25 章塘丁堵了门，十三日的潮没有量成，第二天具文照样送到，一个字也没有提。到了日子的约定，现在要写明办成了没有、因为什么；没有办成，说好的后果就跟着来，后面的场次不能照办成了写。
410. 从前说过的话，拆成一小截一小截来问（`confided.py::_said_otherwise`）：整句拿去问“哪一句对不上”，模型在“除了他还有两个人……剩下那个没看清脸”里挑的是说得通的前半句，三份计划没有一份提起他说过没看清。现在程序按标点拆开、编号，每一截都要答“对得上／没有照实说／没有说到”；挑出来的那一截再回正文里找原话，写手拿到的是他当时嘴里说的那几个字，不是账本上的转述。主角自己从前瞒过的话，只有当时听见的那个人就是今天听他说的人，才要他认。
411. 被指的那个人，才是拦在跟前的人（`confided.py::_third_there`）：计划里写“韩敬斋以他左眼瞎为由不认；崔守拙怕连累豆子，不敢开口”，两个名字都在动作，程序就当成说的人自己跟自己过不去，被指的人站在一边看了十手。现在先看他要说的那件事指着谁：那人在“受阻”里有动作，就是他。说给这个人听的话算两边的交锋，不再当成谈心。
412. 当面作证的那一场就是重头戏，计划里另写了“论辩”也一样（`confided.py::settle_confidences`、`price.py::main_scene`、`standoff.py`）：有一份计划自带论辩稿，三步排法全都跳过，最要紧的一场只剩提纲。论辩稿现在只在路线点名要论辩时才算数；别的时候把对方那几条站得住的理由留下，交给排交锋的人去用。
413. 后面几章才亮出来的东西，这一章先别亮（`same_matter.py::shown_early`、`beats.py::reserved_notes`）：袖子里那张推算原本，从第 15 章藏到第 27 章大潮那天才摊开，第 26 章的计划却顺手把它也亮了。程序现在拿后面三章“亮出、摊开、交给”的东西，和这一章各场亮出来的比：全书没有人拿出来过、本章路线也没有点名的，提醒计划核对留到那一章。交给写手的“别提前写”，下一章的事排在最前，照它最接近的那一句算，不再因为整章事件太长而漏掉。
414. 本章路线点名要写的，不为后面的章让路（`plan_facts.py::_asked_here`）：第 26 章里守台人开口，只因为主角把写着午时初刻的那页私记摊在他面前；核对看见第 27 章要把全部实测交给知府，就把这一页从五处一起改掉。现在凡是理由出自“留给后面各章的事”、又把本章路线自己写着的东西改没了的，连同同一个理由的其他几处一起退回，记进核对记录。
415. 到了揭开的那一章，就说破（`core_facts.py::render_core_facts`、`opening.py::author_block`）：全书的底里，还没有揭开的一条后面写着“第 26 章揭开之前读者和人物都不知道，只能照它埋线索，不能说破”。这句话以前每一章都原样给，第 26 章自己的计划核对也看见它，就把守台人嘴里的名字改成“没看清脸、不肯指认”。现在规划、排交锋、核对都带上自己是第几章：正好是揭开的那一章，写的是“就在这一章揭开：该说破的说破，写明是谁、做了什么”。
416. 说破谜底的那一场是重头戏（`answer_scene.py`）：四份计划里有一份，守台人在普通大小的第二场里就把话说完了，被他指着的人到第三场才来不认，重头戏给了第三场，两场都没有排交锋。现在程序拿这一章该揭开的谜底和各场对：哪一场说出来的，重头戏就归哪一场；被指的人要是晚一场才来，请计划把他提前叫到跟前，当面不认。模型没有改的，程序自己把两场的轻重换过来。
417. 名字写全（`cast.py::in_full`、`plan_facts.py::names_in_full`）：计划为了省字常写“韩以崔左眼瞎为由不认”，程序按名字找人，这一句里就一个人也找不到，也就不知道是谁拦在跟前。35 份计划里有一百多处。现在动笔以前，凡是全书只有一个人姓这个姓、又几乎不作别的字用的，都补成全名；作者的路线一个字不动，“韩家、老韩、韩大人”也不动。
418. 后面的底牌，由程序从计划里拿掉（`same_matter.py::kept_for_later / left_out`、`plan_facts.py::held_back`）：413 条只是提醒，模型照着提醒去改，不是没改，就是把旁边那页这一章非亮不可的私记一起改没了。现在“摊私记与推算另纸”这样并排写着的，程序只去掉后面那一样，私记留着；单独成一句的，仍旧交给核对去改。排好的交锋也照样过一遍。
419. 做了那件事的人，不算头一回听见（`confided.py::_accused`）：有一份计划把“推宋九的是韩敬斋”写成说给韩敬斋听，他早就知道，没有什么可接的，交锋就排到别的场去了。现在这样写会退回一次，要换成在场头一回听见的人；还是没有换的，把他当成拦在跟前的人。说到他的东西、别人瞒着他的事，仍旧算是说给他听。
420. 转述不是谈心，收走的东西要有着落（`confided.py::passed_on / _testimony`、`standoff.py`）：主角把差役夜里看见的事转告巡使，程序当成他自己在交底，拦在柜子前面的书吏就成了旁观的人。这样的转述现在按平常的交锋排。当面作证的那一场，对方第三手要收走一样东西、带走一个人，后面必须写明到底收没收走、带没带走。
421. 差几刻，差的可能是上一句里的时刻（`clock.py::clock_slips`、`fact_slips.py::_as_worked_out`）：“巳时两刻。历上那一行，十八日未时三刻，今日午时五刻，差十一刻”，十一刻说的是刚量到的巳时两刻和今日的午时五刻，写得对。程序只拿同一句里的两个时刻相减，报成“应当差六刻”，改稿的人照着改错，错的又记进了书里。现在这一句和上一句里任何两个时刻对得上就不算错；这一章动笔前由程序算好的差数，也不算错。
422. 说他“不该知道”的，不把那件事的原话摆在“以此为准”后面（`chapter_edits.py::_beyond_him`）：审稿查出主角心里冒出了韩敬斋从没说过的顾虑，给改稿人的依据正是人物卡上那句顾虑，他照着“以此为准”一字不差抄进了正文，三轮都没有改掉。现在这一行写明“他还不知道的就是这一件，正文里不写出来”；改完的句子里要是反倒多出那句话，程序把多出来的那句去掉，去掉就什么也不剩的，退回去重改。
423. 核对改出来的字，也不许提前亮后面的底牌（`plan_facts.py::not_brought_out`）：计划原来写“从私记翻出推算页”，核对想起第 15 章把推算原本掖进了袖里，就改成“从袖里摸出推算另纸”，比大潮早了两天。现在核对改出来的一行，凡是原来没有、改完却把后面章才拿的东西拿了出来的，退回原样。
424. 两份稿子一场一场比，只比改稿改不出来的东西（`app/writing/scene_choice.py`）：关键章写两份挑一份，挑的人被问的是因果、能动性、计划交付，他就数错漏：“时间线清楚”“重复”“前后矛盾”。一本书十二对稿子，七对两次投票打平，打平就看字数。结果全书奔着去的那场大潮，留下的是“水头不高，撞在石脚上闷响一声”，扔掉的是“塘面上除了水，没人”。错漏后面有人逐条改，一场戏没有分量改不出来。现在按计划的场次切开，每一场两份并排、换个先后各看一回，只问三样：拦的人难不难对付，最要紧的那一下重不重，看完记不记得住；先从两份里各抄一句最有分量的、一句最弱的，程序核对原文里有，再说差多少。重头戏和读者等的那一天算三份，末一场算两份，过场算半份。场次切不开、票收不齐或者打平，才照旧整章比（怎样算一票见 431）。
425. 读者等了很久的那一天，要有来的样子（`app/planning/awaited.py`）：作者写死的日子（决战、考试、祭典）到了，计划里写的是“只冲走祭器”，写手就照着写轻了。现在程序看这一天是第几章头一回说起的，隔了五章以上，就找出它落在哪一场，告诉那一场的写手：从第几章起读者就在等，先有来的动静再到跟前，写看得见、听得见的，“只坏了什么”是事后点出来的结果，不是说它来得轻。那一场的篇幅也比普通的多一半。
426. 对手最硬的一句话没有人说出口，复判不能撤（`debate.py::left_unsaid`、`second_look.py::_known_to_be_unsaid`）：当众论辩的一章，计划写明对手会拿断指、字歪、误差两刻压他，正文里没有一个人提；审稿查出来两回，两回都被复判撤了，头一回说“属交锋详略，非事实矛盾”，第二回说“断指见 P6”，那是旁白。现在程序自己把全章说出口的话翻一遍，这条理由没有哪一小句有人说过，就算坐实，直接交给改稿的人。
427. 说过了的，不能还写着“没跟任何人说过”（`app/story/told_since.py`）：作者原文、人物卡、规则写的都是开篇时的情形。主角第 24 章已经对同伴说出了旧事，往后每一章的“不可违背规则”里仍旧是“主角未对任何人说过”，照它写，两个人就一起忘了。原文和规则一个字不动，程序在旁边注明这句话从第几章起变了、是谁对谁说的（谜团已经收束的章次，或者“谁对谁说”的记忆，两样都由程序比字得出）；规划、写手、审校和旧记忆里都一样。没有听见的人仍旧不知道。
428. 日子已经过了的目标，要说它过了（`app/story/outlived.py`）：大潮第二天，三个人的卡上还是“稳住祭典”“赶在祭典前”“留下等十八日午时”。揭开、了结一件事的那一章，很少顺手写下各人接着要什么。现在目标里带着日子的那半句（八月十三、明日、月底前、十八日午时、作者写死的那几天的名目），日子一过就在旁边写明；没有日子的那半句不动。从某天“起”的、“连测十五日”这样的长短不算。
429. 当众摊开过的，不再算瞒着（`epistemics.py::_laid_open`）：第 15 章把推算掖进袖里，第 27 章当着知府摊开，第一条记忆还在，后一天的计划就仍旧不许看过那张纸的人知道它。现在后面章里写明同一个人把同一样东西摊开、亮出、呈上的，那一章里在场的人不再列进“不知道的人”。顺带改正：“没有交给某人”原来被当成那人已经拿到。
430. 拦路的人为什么这么做，要从他自己嘴里说出来一回（`app/story/his_reason.py`）：对手压下死人数是有道理的，“报了实数，朝廷就停修塘银子，塘不修下回死更多人”，这句话写在全书规划里、他的人物卡上、三条谜底旁边，可他拦了九章，正文里一个字也没有，读者只看见一个会背规矩的人。写手拿到的是他手里有什么招，没有人告诉写手读者还没听过。现在程序翻已经写出来的正文，看全书规划里每个人的“道理”有没有哪几段挨着说到；没有，他又亲自拦在场面上的那一章（计划的受阻一栏里是他本人，不是“照他的令”“他的差役”），就请计划安排他当面说一句自己顾着什么，只给他卡上怕什么、守什么的那半句，不带他还瞒着的；路线写明他认下来的那一章，请他把整个缘故说出口。没说到，下一回再问，隔三章，最多问三回；说到了就不再问。没说到不算审校错误。这一回他说的是道理，不是认账：曾经当成“头一回说破”去排，主角追问“压着不报，死的人就少了？”，他答“账上少，银子才拨得下来”，下一章当众认账那一场就没有话可说了，所以“听的人怎么接”那一步（`confided.py`）不再替这一句排问答。
431. 挑稿子，前后调换两遍都选它才算数（`scene_choice.py::compare_scenes`）：同一场先看甲再看乙，换过来再看一遍，五十一场里有二十六场是谁排在前面就选谁。两票抵消剩下的一分半分，原来也加进总分，整章就被这点零头定了。现在两遍不一致的场次算平，一半以上的场次没有收齐两遍才退回整章比；同一批稿子重算，该挑的两回都挑对，本来就差不多的几对变成了平。抄来作证的句子只要原文里一字不差，再短也认，“他没答。”本来就是最弱的那种句子。
432. 约好的日子快到了，不能从清单上掉下去（`matters.py::open_matters`、`_pressing`）：第 21 章说好“八月十三当众验牌”，第 24 章还有人提“明日十三，验牌、取册都挤在一处”，第 25 章从十三写到十四，验了没有，一个字也没有。来由有三处。摆给规划和写手看的未了的事只有十二行，按“最近一次说起”排，十一、十二两天它已经被没有日子的零碎事挤了下去；日子过了要不要补交代，也只在这十二行里找；就算找到了，“隔了三章没人说起就算了”是从最后一次说起算的，四章以前约好的事一到日子就算过了时。现在三天之内到期的、刚过期还没有下文的排在最前面；补交代在全部未了的事里找；隔几章从那一天过去算起。约了很久、早已没有人等的仍旧不提。
433. 等了很久的那一下，自己占一场（`app/planning/arrival.py`，跟“重头戏先排一遍”一起开关）：八月十八的大潮，全书倒数了二十四章。计划里它排在“逼知府撤人”那一场的结果末尾，“知府喝令敲锣；民夫退尽；潮午时初刻到，只冲走祭器”。第 425 条提醒了写手要写足，两位写手还是把整场的力气用在知府身上，潮水只有一百六十个字，知府、巡使、通判都还围在香案旁边，水漫到台阶就退了。另一份稿子里潮头“高过塘面半人多，拍在石塘上”，却落选了：挑稿子一场一场比，这一场里知府那一半写得没有它好。所以现在写前多问一次（只在这一天到来的那一章）：先分清它是自己到跟前的，还是靠人一步一步办成的，审案、婚礼、比武归“重头戏”那一步管；再把这一场里的事一条一条分成“它来以前就办成的”“它来了才有的”和“它过去以后人接着做的”，程序照着拆成两三场，前一场照旧争，中间一场只写它，后一场从它留下的样子写起（主角要紧的那一下在它过去以后，才另立后一场）；那一天说在问句里（“八月十八大潮究竟何时到？”），答句只写“潮头午时初刻到”，照样认得出来，字面上对不上的，由那一问来看它这一章到底来了没有；同时排好它到的时候各人在哪里（先定它来得最凶时漫到哪里、哪几处它上不去，人再退到上不去的那几处，一个不留；刚撤空的那块地方一定整个在它底下）、头一个动静、近了、到跟前、碰上什么、带走什么、过去以后剩下什么，主角这时候在做什么。程序守着几样：写它到了的那一条不能算在“以前”，在场的人一个不能少，丈尺人数不能凭空添，后一项不把前一项再写一遍，不许说它来得轻，也不打比方：试的头一轮，计划里一句“快得像有人伸手扯走案上铺布”一字不改进了正文，大潮成了一块桌布。它到的那个时刻跟着它走，前一场的漏还没有指到那一格。两场各有各的篇幅，挑稿子时也各比各的。来过一回以后，当天夜里、第二天的章不再当它还没有来排好以后另有一问，由没有写它的人照字面核对：站在那几处的人它够不够得着，要是没有撤，原先站着的人会怎样，写着“还在原处”的东西说不说得通。原先只叫它在每个人后面填“它够不着”，它就照填，人全留在祭台的石阶上，潮头却“翻过石阶卷进塘里”；也因为人站在那里，潮头只敢“高过石脚”。主角盯着、守着的那样东西也问一句在不在他跟前：有一份计划里人已经退上高坡，还隔着老远盯着泡在水里的铜漏。五个人站在同一段石阶上，核对的人头一回只认出两个，所以脚下是同一块地方的跟着算，站在刚撤空那块地方的一角一级（祭台台基、祭台高处石阶）也算；“祭台后高坡”不算。对不上的连同缘由退回去重排一遍，再对不上，程序把人挪开、把说不通的半句删掉。主角那一下自己写明了是在它以后做的（“潮头冲走祭器后，他把左手按在湿沙上”），怎么归的段都算“过去以后”，不再和它挤在一场。前后两段也各归各的：正说着的旧日子（“八月十三那天没办成”）、它来以后才做的事，不留在它来的那一场里，也不提前写进它来以前的那一场；拦着主角的人和主角要紧的那一下在同一段；“祭台后石脚、台阶”说的是同一座台子，不算撤到了别处。
434. 过了日子还没有下文的约定，把后来前文里和它有关的话一起递过去（`matters.py::heard_since`）：“八月十三当众验宇十七牌”过了期，程序只说“那天的结果还没有交代”，计划就自己编了一个，“牌上旧水痕与私记合，六十二户定上高墩”；前文第 25 章写得清清楚楚，牌是十四日在柜前对上收存签的。现在那一行后面跟着后来各章摘要里说到同一件东西的一两句原话（除去日期和人名，至少三处两字相同），要求写的结果和它们合得上；还没有人说起过的，照旧只问结果。
435. 不许先想的核对，答案要写得长（`structured_output.py::structured_completion`）：“标准”一档里审校、核对不先想再答，它就把该想的写进答案里。《替声》开书时，拿七张人物卡对谜底，照先想过的分量只留了 2000 字，写到一半断了，放宽一倍再写又断，七张卡一张也没有核对，日志却写着“人物卡和世界书已经和谜底对过：人物卡没有和谜底核对”，标成成功。现在凡是本来会先想、这回没有想的（开关关着、模型不会想、想太久改成直接答），答案的上限一律放宽一倍，断了重写时再翻一倍；没核对成的单独说、标成提醒（`card_answers.py::NOT_CHECKED`）；一次最多报 10 条，先写最要紧的。
436. 说话的样子听作者的（`voices.py::offered`）：作者写了“少用比喻”，主角却被定成“打比方”，“借伞这事，就像门轴没上油”。作者对文字有要求的，把那几句交给定说话方式的那一步，写了少用比喻的，“打比方”这一种就不拿出来挑。可挑的样子从十种添到十四种（较真、打圆场、探口风、说轻巧），“算账”只给天天跟数目、货物打交道的人：七个人挑十种，总要有一个人排着数说话，禁军校尉也成了账房。
437. 说不出话的人，不给他开口的样子（`voices.py::MUTE`，两张人物卡的提示词里也写明）：《替声》写的就是一个哑了的皇帝，卡上却定了“开口先顶回对方一句，再反问”。现在哑的人写他拿什么代替说话、怎么叫人明白，卡上第一句就是“说不出话，自己从不出声”，三句样话注明是他比出来、写出来的意思；写漏了嘴的退回去重写。
438. 改了什么，要让人看得见（`text.py::where_changed`）：“分卷规划有 21 处……已改正”，列出来的改前、改后两段一模一样，因为都在不同的地方以前就截断了。现在从第一个不同的字前面几个字起，各截一段。
439. 作者写死了的，到最后一页都是那样（`app/planning/limits.py`）：《替声》的作者写“半年前一场高热以后，他再也说不出话”，又写正月十五皇帝要当着百官亲口念祭文。规划给的谜底是：有人换掉每天送的药，皇帝天天练，那一天“用气声把祭文逐句念完”。题没有解，是把题改了，全书最后要写的“让所有人看见他自己怎么说”也就没了着落。来由有三处：归类作者原文时，把谜团问成了“皇帝如何亲口念祭文”，问句里已经带了答案；专门想谜底的那一步只看到这一问，没有看到他哑了是改不了的，也没有看到头一步写对了的结局；后面四遍通读比的是数目、日子、人名，没有哪一遍问过这一句。现在归类时就把“谁、再也做不到什么”挑出来（写了“再也……不”的由程序自己认，刚结痂的伤、不许进门的规矩不算），用作者的原话写进作品硬规则，注明到全书最后一页都是这样，作者在规则里能看见，也能改掉、删掉、自己加；问句不许自带答案；想谜底的那一步带着这一条和开头定下的结局去想；谜底、全书规划、分卷再逐行对着它核一遍，只问一句程序写好的话：照这一行写的，他做到了吗？说做到了的要抄得出原文，抄得出才退回去改，改的时候先到作者原文里找别的办法。核过两遍还留着的，写明是哪一行，请作者看。没有这种事的书，一次也不多问。
440. 一句话不说两遍，一卷书不全靠把柄（`comparisons.py::said_once`、`volume_checks.py::hold_notes`）：两遍通读各补了半句，大纲里就成了“话到‘那碗药’便停住，未说全。话到‘那碗药’便停住，未说全”，改过的字段现在把挨着重复的整句去掉。分卷纲要里“把柄、反制、钳制”一卷写了二十二处，人人都是被人捏着短处才让步；程序数出来超过三处，就请写分卷的那一步换成别的缘故：差事、脸面、心疼谁、算错了、认了。
441. 当众论辩的一场，也要一手一手先排好（`standoff.py::argued_in`、`IN_PUBLIC_COURSE`）：第 27 章逼知府撤人，是全书最要紧的一场争论。重写的一稿里，知府喝叉，韩敬斋说一句修塘银子，香烧过半，知府就敲了锣。来由有四处。一是计划里标成“论辩”的场，只列了两边的理由，没有先后，却被当成“自己有次序”，跳过了排来回那一步；现在它有自己的走法：官面上最硬的一条、他自己也说不圆的一处、真出了事谁担，一手一条，做主的人为他亲眼看见的东西改口，不是被说服，对手哪条最强的理由没有排进去，程序当场指出来。二是“误差两刻没有归零”这条最难接的理由，全章没有一个人说出口，审校报了三回，复判三回都以“属详略，不是事实矛盾”撤掉（`second_look.py`）；缺一句话本来就不和谁矛盾，现在只看有没有人当面说过，程序查过没有的直接认定。三是程序原先把全章的话倒在一堆里找，头一晚主角对塘丁说的“差两刻”也算数，于是认为有人说过了（`debate.py::left_unsaid`）；现在要一个人在一段话里说出来才算。四是大潮那一场是写前新拆出来的，篇幅却从别的场里扣，争论只剩九百来字；现在到了那一天的章多给两成，前一两天的事只当过场写（`reader_tasks.py::scene_lengths`）。
442. 做不到的是哪一件，要说准（`author_facts.py::deed_of`、`limits.py::SURE_SYSTEM`）：哑了的小皇帝在第二回规划里没有再开口，可是到了太庙，他连手势也不比了，背着手站在一边，成了女官“译”一双没有动的手。来由是第 439 条那一问只写着“再也说不出话”，没有说清是哪一件事，“让每一句看得见出自他的手”就被当成他又能说话，改稿的人照着把它拿掉了，拿掉的正是作者写这本书的那一场。现在由程序从作者那句话里认出是哪一件（出声说话、听见声音、看见东西、自己走路，只坏一边的写明哪一边），问的只是这一件；挑出来的几行再单独核一遍“他在这几个字里做的是什么，是不是那一件”；改的时候写明“他自己的那一份还在他手里”，谜底那一步也写明还做得到的由他自己做。人物条目里直接写明聋、哑、瞎、瘸的，不靠模型认，程序自己记；写明是装的、只在夜里看不见、后来治好了的不算。
443. 作者立的规矩，规划自己也要守（`rule_breaks.py`、`own_questions.py::out_of_nowhere`、`doubts.py::_put_off`）：设定里写着“故意说错叫矫诏，斩”，第 7 章女官当着满朝认下改过话，首辅几个人“不愿闹大”，往后谁也不怕这条律了；写着“知道他真哑的只有四个人”，第 14 章老太监当着百官宗室说了出来，隔两章还写“仍只有四人知道”。通读规划的几遍都没有说什么，直接问“有没有违反规矩”，小模型一律答没有。现在程序从作者的条目里挑出要罚的规矩和“只有谁知道”的事（一卷最多看六条），一条一条、一章一章地问：这一章有没有人做了，谁当场看见，因此怎么样了；抄的字由程序对原文，罚没罚也由程序看有没有抄出来。没有下文的写成追问，请排大纲的那一步定：罚成什么样，还是谁为了什么按下来，还是当时本来没有人在。同一步再查两样：结局那一章和后面几章里，有人“翻出”一部有名字的书、一张前面谁也没见过的凭据来救场，要问前面哪一章让读者先见过它；这一章结尾说“明日辰时见”，下一章的日期却还是同一天，也指出来。已经写好的章只读不问，本机模型不问。
444. 想谜底的那一步，同时想两份、取毛病少的（`affair.py::design_affair`、`doubts_about`，`answers.py::_not_guilty`）：整本书都建在这一步的答案上，可是同一份提示词，一次两条谜底挤在同一个场面里揭开，一次整份作废。作废是程序自己误拦：谜团问的是“皇帝念不出祭文怎么办”，答案里自然有皇帝，他又确实瞒着人，模型就把“害过人、瞒过人”那一栏勾了，核对的人当他被写成了凶手，两回都退回去。现在只有问“是谁”的谜团、或者答案里真有一件害人的事落在他头上，才算把作者写明清白的人冤枉了；只是顺带提到一个名字的，问一遍就算。云端模型同时想两份，程序各数一遍：作者写死的事拿掉了没有，有没有两条在同一个场面里揭开，有没有哪一条差不多都是作者写过的话，将来那一关是不是一个人都不拦就过去了；取数得少的一份，剩下的毛病请它再改一遍，改完更差就用原来的。本机模型只想一份。
445. 靠旁边一个人翻过来的章，那一下单独占一手（`standoff.py::turned_by`）：第 28 章的转折是巡使把收存残签按在闸桩石上，通判看见自己的名字才改口；写前排好的六手里却没有巡使，残签倒由一个塘丁随口提了一句，通判像是忽然就认了。六手原来只分“拦的人”和“要过关的人”，第三个人没有位置。现在程序先看计划里的转折是谁做的：这个人在场、不是主角、也不是拦路的人，而且是他动手做，不是他看见听见才改了主意，就走“旁人插手”的走法，第 4 手写明是他、写明做什么；排出来没有这一手的，退回去再排一遍。
446. 只有几个人知道的事，不写成人人看得见的老例；问也只问一句（`rule_breaks.py::told_to_all`、`_nearest`，`limits.py::_same_way`）：作者写“知道他真哑的只有四个人”，补世界书的那一步却添了一条“传话女官立于帘边，听皇帝手势后向殿上诸臣出声转述”，等于满朝文武天天看着皇帝比手势，结局救场的礼典条文就是从这一条长出来的。现在把作者写明只有谁知道的几句放到补设定的人眼前，补完再一条一条对一遍，说漏的重写。第 443 条的追问也照真模型的答法改了三处：老太监说破一件事，“谁知道他哑”“谁看得懂手势”“她到底是谁”三条规矩各问了一遍，现在一件事只留最贴近的那一条问；犯了规矩没有罚、只写了一句“不愿闹大”的，单独问这个缘故够不够重；作者写死的事被拿掉时，有的行只写了打算（“好让他能练气声”），看的人两遍都放过，现在由程序拿改掉的那几行里作者没有用过的词去找，一起交给改的人。
447. 两边争的时候，旁人自己的大事也要一步一步做出来（`underway.py`，`standoff.py::rounds_note`，`reader_tasks.py::scene_lengths`）：读者等了二十多章，等盐户段长当着通判把一百一十八个死者一结一结念完。写前排好的六手，三手是通判那边的，三手是主角的，没有一手是她的，写正文的人就把整场写给了那六手；写完她还没有念到末一结，审校查出来，补了一句“一结一结往下念，念到第一百一十八结”，一个名字没有念，一个人没有应。现在程序看这一场“想要”的头一个人：两边的手里没有他，他要做的又不是一下就成的事，就给这件事排 3 到 5 步，插在各手中间，每一步写做到了哪一处、在场的谁因此动了一下。前文做过一回的，把那一页原文放到眼前，这一回要往前走一步；人名、数目得在资料里找得到；最重的一步和做的人、或者和拦的人自己有牵连，他卡片上一直没有对人说过的事可以从那里露一句。这几步进正文提示、台词排练和章节合同，这一场和整章的篇幅也跟着放宽。“当众争”的走法同时改了两处：第三个人动手的那一下归第 4 手；末一手先接住对方问的那一句，答不圆就认答不圆。讲道理的手归管事的人，听差跑腿的只动手、传话。
448. 缺了这一章的大事，补一段，不补一句（`chapter_contract.py::unfinished_items`，`chapter_edits.py`）：审校只说目标“部分完成”，不说缺哪一件；改稿的规矩又写着缺什么补一两句。现在判“部分完成”要照任务的原话写出缺的是哪一件，程序核对这几个字确实在任务里；目标、转折、上一条说的那几步，只用一句话交代了结果、看不见谁怎样做的，也算没有写到，补的时候写成一小段，看得见谁在做、在场最要紧的那一个怎样应他（第 469 条）。几处审校都读到接不上、复判的人自己也说“只是没有写出来”的，不再撤掉，降成小毛病，补半句（`second_look.py`）。
449. 旁枝不挤在最紧的那一刻，章末停在他还看得见的地方（`reader_tasks.py::reader_note`、`_chore`，`plan_review.py::_out_of_sight`）：通判的手指刚按住签上自己的名字，忽然讲起十二章以前锁进案匣的一卷纸，再接着认数，因为“早先问过的”和“过了期没有交代的”两笔账都催到了这一场。现在这两种账写明是旁枝：放在两边争起来以前，或者事情定下来以后。过了期的差事按日子和那件事的字认，“十三日验牌，没验成”就算讲过了，后一场不再催第二遍。计划的末一场先在一处、后到另一处，章末的画面却在前一处的（印留在闸口石上，他已经给押到了城里），动笔前就退回去改：他停在前一处，或者那边的事先写。
450. 从头就知道要受的罚，落到身上时有自己的几步（`penalty.py`，`steps.py`，`rule_breaks.py::rules_to_keep`）：作者立了规矩“私自推算潮时，查实杖八十、刺配”，读者在第 3、6、15、26 章都听人说过，一路担着心；到了真挨的那一章，计划里只在末一场的结果里占“当堂受杖八十、革去差事”几个字。大潮和念名字的那两场都是这样写薄的：在计划里只有半句，写出来也就一句。现在程序拿作者规矩里写明的罚（杖八十和八十杖算同一样，数目不同不算）去对这一章各场做成的事，读者至少五章以前就听说过的，才问模型：先从计划里逐字抄出它当场落到人身上的那几个字，只是判了、念了、拿来吓人的都不算；再排 3 到 5 步，落下来以前他放下了什么，受着的时候他拿什么撑，旁边的人谁动了一下，完了以后哪一件天天做的事眼下做不成了。人人都会写的“一声不吭”“皮开肉绽”退回去重写。和 447 条那几步共用一套核对（`steps.py`）：人名、数目得在资料里，一步不说两遍，前文说过的话不再说。它也进正文提示、章节合同和这一场的篇幅；同一条规矩只排一回。
451. 知道他底细的那个人，合上书以前和他再照一回面（`last_meeting.py`，`reader_tasks.py::ReaderTask.staged`）：主角在第 24 章对盐户段长说破了自己是谁，全书只对她说了，从此没有旁人时她改口叫他本名。最后一章的路线里，他披枷出城，路过敲鼓的老人、数台阶的孩子、讨债的人，她只在“债不转给她”里被提到半句。排规划的时候问过“合上书他自己在哪里”“别人的去处”，没有一遍问过他们两个还见不见面。现在程序从前面各章的计划里认出他头一个说破的人，全书最后一章的“还没有交代”里把这一面排在最前头：人来，或者托人带一样前文写过的东西，一两句话就够，不抢主角最后自己做的那件事。它是要演出来的，不是要讲明白的，所以正文提示里单独写成“这一场里还要写到”；合同照旧逐项核对。
452. 只在要紧的几章细写（`app/core/effort.py`，`candidate_selection.py::read_plainly`，`static/js/features/settings/effort.js`）：细写量了 28 章，一章平均四十美分、二十来分钟，其中一大半花在审校先想那一项上；标准十二美分、七八分钟。作者只能整本书选一档，要么三十章都细写，花十几美元、等十来个小时，要么开篇、大潮、揭开谜底的几章也只合起来读一遍。现在多一档“重点细写”（`thorough_chapters` 取 `key`）：开篇、卷末、高潮、答案揭开的那几章和最后一章照细写，别的章审校合起来读一遍、核对不先想，和标准一样。哪几章要紧，用的是挑候选稿的同一个判断，计划排好以后按计划再认一次。底下的审校、排戏、核对都不知道自己在哪一章，所以只在外面说一次：导演写到哪一章、精修到哪一章、作者在工作台里点开哪一章，就在那一章外面标上，和记账按章分开是同一个办法。为全书做的事，像整卷动笔前的核对、滚动调整后面的路线、故事弧整理和整卷回顾，不管落在哪一章后面，都照样先想。单次任务里自己指定的审校预算仍旧算数。默认还是每章细写。
453. 一百章以上的书不再卡住（`story/epistemics.py::_said_there`、`_worth`，`story/knowledge.py::name_book`，`story/retrieval.py::_next`，`review/manuscript_quality.py::_repeated_runs`、`_in_planning`，`storage/project_store.py::has`、`_for_storage`）：拿一本 120 章的样书接着写，没有出错，但每写一场以前软件要停五六秒，这段时间里页面点什么都没有反应。停在程序自己的整理上：在场的每一个人，都要拿全书几千条记忆一条条互相比过“是不是同一件事”，同一句话因此被拆成词几百遍（量了一处，300 条记忆、5 个在场的人，同一句拆了 458 遍）；人名每问一次就重排一遍名册；找用滥的说法时，把每一章每一段四到十二个字的组合全数一遍；只想知道“这本书在不在”，也把整本书读出来。现在每句话只拆一次，先查最少见的那个词，凑不够分量就不往下比；名册排一次大家用；长的组合只在它的两半都常见时才数；在不在只问一声。挑出来的东西一个字也没有变：同一批书、五章的提示词和检索结果，新旧两版逐字对过；`tests/test_long_books.py` 拿每一种快的办法和最笨的办法对答案。120 章的书每场之前从五六秒减到一两秒，300 章的也能写下去。
454. 回答的样子不对，先理顺，理不顺再问（`core/schema_validation.py::into_shape`、`shape_of`，`llm/structured_output.py::shape_shown`、`_hold_against`，`story/memory_extraction.py::_stage_validator`，`llm/errors.py::planning_exception_detail`）：拿假模型故意乱答（缺字段、空值、该写数字的地方写成一串、答一半断掉、网关的错误页），三成到六成的回答是坏的，跑了三十多轮。起初有六处会让整本书停下来，报给作者的是一句 Python 的英文“unhashable type: 'list'”。来由是各步的核对只想到自己列出来的毛病，核对的时候自己绊倒了，就不算“回答不合格”，也就不会再问一次。现在一处管住所有的步骤：提示词里给模型看的那个例子，就是回答该有的样子（调用自己带了结构的，照那个结构），数字写成“第3章”的读成 3，一句话给成一串的接起来，读不出来的当作没有写，交给核对去发现缺了什么；核对绊倒也算不合格，带着原因再问一次。真的没有料到的，作者看到的是中文，来龙去脉写进日志。录下的真回答重放了 539 份，一个字也没有变。
455. 夜里断了，自己接着写（`app/director/again.py`，`runner.py::_run_from_checkpoint`，`app/core/awake.py`）：从前任何一步两回都答坏，或者断网十来分钟，整本书就停下来等人点“继续”，夜里挂着写的，第二天早上才发现半夜就停了。检查点里什么都在，点“继续”做的事它自己也会做。现在连不上模型的，隔 1、3、10、30、30 分钟各试一回；答坏了的，隔 10 秒、1 分钟各试一回；都不行才暂停，并写明自己试过几回。换了一章从头数。账户没钱、内容被拦、上下文放不下、地址没填这几种，再试也一样，照旧立刻停。刚点下去两分钟以内出的错也立刻告诉他，人多半还坐在屏幕前。等的时候随时可以点暂停。实测时电脑到点自己睡了，正在排的规划就断在那里：写的时候请 Windows 先别自动睡眠，写完、暂停就交还；屏幕照常会黑，合上盖子照常会睡。
456. 念到谁，叫得出名字；认账只认一次（`planning/underway.py::underway`、`called_by_name`，`planning/standoff.py::_not_yet`、`turned_by`，`planning/penalty.py::_with_a_lame_hand`）：真模型重排第 28 章，三回里有两回把“念一百一十八结”当成两边争的六手里的一手，占了一手的人程序就不再给他排步子，写出来又是一句话。现在只占一手的人照样问一遍要不要做上一阵子；一个一个数过去的事（一百一十八结、四十二户），不管谁做、占了几手都排步子，模型答“一下就成”就退回。排出来的步子写的是第三结、第七十结、第八十七结，全是数目，可是八章以前同一个地方人人都报过自家死者的名字。现在程序到做过这件事的那一章里去找“第八行，郑小五”“周大勇，我兄弟”这样念出来、认下来的名字，连着书里说过他的那两句原话一起给排步子的和写正文的，至少两步要叫出其中的名字。又一条：对手第 4 手已经“改口叫停，认数”，第 5 手又问银子谁担，劲泄了。来由一半在程序：从“转折”里取第三个人做的那一下时，“韩伸手按了按纸，改口说自己认”没有认出换了人，一起算成了他的事。现在先把简称写全再断；末一手以前写着对手改口、认数、松口的半句由程序去掉，他只在 `yields` 里认一次。受罚时“右手断指裹布攥紧”也退回：卡上写着这只手不能弯。
457. 全书等的那一天，先认得出，再留给它自己（`story/calendar.py::span_dates`，`planning/beats.py::_inside`，`planning/answers.py::crowded_day`，`planning/schedule.py::long_silence`，`planning/stalemates.py::same_table`）：第二本试写的书从腊月初一倒数到“来年正月十五”，同一份设定排了三遍规划，三遍都没有把这一天当成全书的大日子。作者没有给它写年份，程序拿它和第一卷“腊月初一至腊月十二”一比，在初一以后，又在十二以前，就当成第一卷里已经过去的一天，第二卷于是没有“大日子排在第几章、后面留几章收尾”这一套。现在前后两段加起来不许比整卷还长，括号里“（紧接前卷腊月十九）”也不再算成卷末。认出来以后还查三样：别的谜底不许挤进那一天（皇帝好不容易当着百官自己抬手，那一章的转折却是认出一个宫女听不见），回头再问一次，叫它早几章或者晚一两章换一件事揭开；倒数的日子不许空掉一大半（腊月二十一下一章就是正月十四，连年都没过），转折和逐章的安排各查一遍；同一个人接连三章在同样几件东西上做文章（首辅摊开旧档比对了三回，中间还跨着卷），只留最重的一回，前一卷定了的那章不动，要后面的换人换事。拿三份旧规划和《潮信》的两卷核对，点出来的都是真毛病，《潮信》一处没有误报。
458. 满朝亲眼看见的事，不再算“只有四个人知道”（`planning/open_secret.py`，`story/core_facts.py::is_over`、`render_core_facts`，`story/told_since.py::seen_since`，`planning/rule_breaks.py::_known_from`）：作者写“知道他真的哑了的只有四个人”，结尾那天皇帝当着百官不开口、自己用手比完了祭文，三份规划里有两份的结局照样写着“仍只有四人知道”“首辅仍不知皇帝失声”，有一份连老太监都当众说了出来。模型把作者说的开头抄进了结尾；这句话又列在“不能写反的底”第一条，最后三章的写手和审校人人都拿到“别人都不知道”。现在全书规划定稿以前，程序把作者几句“只有谁知道”和全书最后那场大事摆在一起，一句一句分开问：在场的人看见了什么、听见了什么；说他们看完还蒙在鼓里，得把书里给他们的另一个说法照抄出来，抄不出就是心里明白了。真模型核对过：一句一句单独去问，“编过一套手势，只有他们两个懂”三回里有两回答成了皇帝失声的事，两条会抢着改同一句，所以放在一起问，让它自己认出哪半句说的是哪一件；“懂”和“会”是本事，看一眼学不来，不拿去问。明白了的，这条底管到那一章为止，从那一章起换成“在场的人都明白了”，写到以前不给写手看；结局和人物弧线里“仍不知”的半句换成他明白以后拿它怎么办。作者的规则和人物卡上“不知道皇帝真哑”这样的话原样留着，从下一章起旁边注明哪一章当着众人发生过。逐章核对“谁又知道了”时，从那一章起不再追问。
459. 照前文改对，不把前文那一幕搬过来（`review/chapter_edits.py::_told_in`、`_to_the_point`，`director/prose.py::told_so_far`）：第 28 章念绳结，念到第五、第六个名字次序颠倒了，审校说得对，换个次序就行。改稿的人手里另有一行“以此为准”，写的是第 19 章的原文“第六行，又是半字。瘦高盐户凑过来，磕磕巴巴补念……”，它照着抄，叫那个盐户把八章以前的动作又做了一遍；下一轮审校说这张纸早就誊清了，又改成一句“清页第六行已誊出某某，凑近确认”。全书等了二十多章才当众念出来的名字，有两个就这样改成了账目。现在依据是从前面哪一章来的，由程序去认（引的话里说话的部分不算，叙述的部分有一半以上原样在那一章里），认出来的写明“读者看过了，只拿来对次序、名字、数目、谁做的、东西在哪”；改好的句子里，凡有十个字以上连着和那一章的叙述一样、原句里又没有的，退回去再改一回，还是那样才收下，因为错的那一点总算改对了。人物当时说的话不在此列：约好的话本来就该一字不差。拿真模型改过的 56 回重放，274 条意见里有 49 条的依据来自前文，只有 5 处改动会被退回，5 处都是真的照抄。
460. 书里自己定下的记号，头一回什么样，往后就是什么样（`story/memory_extraction.py::marks_as_facts`，`MEMORY_STAGES` 的 `facts` 一步）：第二本试写的书第 3 章教了八个手势，隔一天“照着纸上记的形”再比，样子全换了；翻出记忆来看，这一章记下的是“描下八个手势，编号一至八”，哪一个怎么比、什么意思，一个字也没有记，往后每一章只能现编。暗号、口诀、招式、阵法也是一样：越是书里自己定下的东西，越没有别处可以查。先是让记事实的那一步多带一栏 `marks`，拿真模型记过两回，同一章头一回记下 5 条、第二回一条也没有：那一步已经要记八条事实，多出来的一栏就时填时不填。现在它是单独的一步（`MEMORY_STAGES` 的 `marks`），先想再答：头一回写明样子的那一章记下“叫什么、什么样、什么意思”，一个一条，不合并，照正文写全，没说意思的留空，一章最多记 24 条（先定的是 12 条，一章教了十七个手势的，回回漏掉五个）；存成一条普通的事实，带“记号”这个标签，写手和审校碰到这个名字就看得到，和别的事实走同一条路，下一回问的时候也先把已经定下的给它看，样子没有变的不再记。正文里“暗号、口诀、手势、招式、阵法”这样的词不到三处的章不问，多数书、多数章节一回也不会问到；正文在服务商的缓存里，问一回不到一厘钱。
461. 章末该停在哪一眼，最后一场就按那个次序写（`planning/plan_review.py::picture_last`）：第 28 章的章末结果是“韩敬斋解下的印留在闸桩石上，没人收”，最后一场的结果却写成“韩敬斋印留石上没人收，孟川被押回潮房”。写手照结果的先后一件一件写，印没人收写在中间，后面跟着走回去、路上碰见书吏、院门推开，全章停在塘丁一句“进去。”。现在计划定下来以后，程序把最后一场的结果和章末结果的末一句对一对：说的是同一眼（除去人名，共有的字对占一半以上），后面又跟着别的事的，把那件别的事挪到前面去；接着说同一个人的半句不拆开。不问模型。翻看写过的 30 来份计划，动了 6 份，每一份都是挪对了的。
462. 要一个一个来的事，句子自己会说（`planning/counted.py`，`one_by_one`、`told_once`）：第 29 章的计划里，主角要“当堂把私潮罪认在自己身上，不牵六十二户”。程序看见数目后面跟着一样东西，就当成要一个一个来的事，叫模型排出步子；模型说这是一下就成的，还被退了回去，它没有东西可以数，就抓了案上那根麻绳，从第一结起又报一遍名字，而前一天那一章刚把一百一十八个结当众念完。现在要句子里真有人去“数、念、点、解”它们，或者写着“一户一户”“挨家”，才算一个一个来；“不牵六十二户”“摊开一百一十八结的麻绳”“宇十七牌”“三十六贯”都不算。前两章里刚从头到尾过了一遍的（单个的次序出现过四个以上，末一个也在里面），这一章不再排步子，计划的“不能发生”里添一条：只写数目对不对、有了什么结果，一句话带过。拿写过的 29 份计划核对，只有第 29 章添了这一条，第 28 章念结的步子照旧。
463. 大日子换了章，“从那以后都知道了”跟着换（`story/core_facts.py::_on_its_day`，`planning/open_secret.py::facts_after`）：第二本书的总纲把太庙那场放在第 15 章，程序据此写下两条事实：“只有四个人知道”管到第 15 章，“在场的人都明白了”从第 15 章起。随后排节拍，这一场挪到了第 14 章，两条事实没有跟着动：第 15 章开头，刚刚亲眼看过的满朝文武又得装作不知道。现在这两条事实记着它们是哪一个谜底的那一章（`answer`），读的时候照那个谜底现在排在第几章来算，句子里的“第 N 章”也一起换；谜底没有了，就停在原来的地方。
464. 罚落到身上，自己成一场，不在争执里先受掉（`planning/penalty.py::struck_apart`、`undergone`、`_done_over`，`planning/scenes.py::one_more`）：第 29 章重排计划，“孟川当堂受杖八十”写在知府审他那一场的“代价”里。两边六手争下来，第六手就把八十杖受完了；另外排的受杖四步，头一步又把第二手推过去的潮簿再推一遍。现在争的那一场要是写着他已经受了（“受、挨、领、毕”，不是“判、要、该”），排几手以前就把那一句连同它后面的结果分出来，紧接着自成一场，往后各场的号一起挪；排几手的那一步知道罚另外排了，写到“受杖八十”的那一手退回去，停在判下来为止；排受罚的步子要是把前面哪一手做过的事又做一遍，也退回去。计划里本来就分开的、只判没有受的，一个字不动。
465. 拦路的写当场说了算的那一个（`planning/standoff.py::_sent_by`）：同一份计划里拦着的成了书吏，他每一手凭的都是“知府命先录判词的吩咐”，该由知府说的“功不抵罪”就没有人说。现在问法里写明几个人都拦着就写说了算的那个；书吏凭谁的吩咐、谁又就在这一场里，程序查出来就退回去改成他，书吏只在他那几手里记和传。发话的人不在场，照旧算书吏拦的。
466. 刚数过的，不写数目也不再数（`planning/counted.py::gone_through`、`counts`，`planning/underway.py`）：第 462 条看的是数目，“交绳重数并核旧契”里没有数目，一百一十八个结第二天又从头数到尾，排了五步。现在前两章里过完一遍的东西，这一章再写“重数、点数、从头点一遍”，这半句不算一件要做上一阵子的事，剩下的那一半够写才排步子，步子里至多一步提到数目。名字也只给点名的事：当众拆一封旧契，不再要求叫出两个读者听过的名字。
467. 前一场准了的，后一场不能再拿来拦（`planning/granted.py::granted_before`，`plan_review.py` 的“准了又拦”，`planning/standoff.py::_blemishes`）：第 29 章两份计划都是这样，第一场知府已经“命书吏开抄目柜取旧契”，隔一个时辰的第二场，书吏又拿“绳结旧契仍得压后”来拦，六手里有三手耗在这上面。问模型两行话矛盾不矛盾，它看不出来，所以由程序找：一句话写着“压后、不给、等……再、扣着”，前面哪一场的结果写着“命、叫、准了”去取去开，两句里有同一样东西（人名不算，当中又收回去的不算），就退回去叫它从已经准了的地方往下走，换一样还没有办成的。拿手头 40 份存着的计划试过，只挑出这两份。
468. 收尾那一段，屏幕上说得出在做什么（`director/final_fixes.py::with_word`）：拿旧书精修第 12 章，从 79 分改到 86 分用了二十分钟，一处一处改、复查、再改，状态栏一直停在“第 2 次审计完成”，看着像卡住了。现在每一步动手以前先在状态栏写一句：正在改剩下的毛病、正在复查、正在删讲了两遍的话、正在看关键选择写出分量没有。只换状态栏的话，不进事件列表：那里只留最近一百条，要留给前几章。
469. 补一段的时候，不挨个写谁没说话（`review/bystanders.py::quieter`，`chapter_edits.py` 第 6 条，`chapter_contract.py::AT_LENGTH`）：改稿的规矩里写过“看得见在场的人怎样应、谁没有应”，它就照着满堂点名：“书吏没有催；钟四娘没有出声；知府也没接话。裴让之没有开口。”第 29 章四处改动添了十来个这样的半句，前九章每章不过三个。现在规矩只要应得最要紧的那一个；程序再看一遍换上去的字，整句只为了说某人没开口的，一处改动最多留一句，全章已经有三处的一句也不添。后面跟着动作的（“没有答，把折子推了回来”）、说得出缘故的、原来就有的、审校点名要的，都不动。拿最近五章真模型写的 483 处改动试过，只动到这一章的 7 处。数“没接话、没动”的那条规矩（`worn_words.py`）也认得“没有开口、没有出声”了。
470. 整章检查的人按句数分，不只按字数（`focused_critics.py::search_portions`，`SENTENCES_AT_ONCE`）：负责一段的人要拿每一句去和资料对。满是对话的章，字不多，句子多：一个人六十到八十句的，三十六回里有九回想到长度上限也没有答案，提醒以后重想，一回要等两三分钟；五十来句以下的，十四回里只有一回。现在一个人最多五十句左右，一章多一两个人同时读，资料是同一段，只收缓存价。
471. 最后一面不只问一句公事（`story/last_meeting.py::only_business`，`plan_review.py` 的“最后一面只谈了公事”）：最后一章的计划里，头一个听他说破身份的人在街口等着，他“只问旧契入卷没有”，她答一句就走，换个书吏来答也一样。规矩里写着“一样递到手里的东西就够”，计划没有照着写，也没有人看出来。现在程序看那一场的选择、结果和代价：没有一样东西从一个人手里到另一个人手里，就退回去改半句：公事一句带过，把前面写过的、和两个人都有干系的一样东西交到他手里，或者说一句旁人听了只当平常的话。
472. 作者自己排的、改过的计划，照它写（`story/own_plan.py`，`director/chapters.py`，`static/js/features/planning/own-plan.js`）：停在一章前面，作者可以在“这次想怎么写”里写几句话、点“AI 细化本章”，也可以在计划页改一行再保存。可是自动导演接着写的时候，只要正文还没有动笔，就把这一章重排一遍，他要的东西不声不响就没有了。现在页面在计划上记下是他排的、那时候前面写到第几章：改过的，一律照它写；只是叫软件排的，中间没有再写新的章也照它写，写了别的章就带着他的要求重排一次。事件列表和计划页都说一声。
473. 改了场次那几行，写的时候真的照改过的写（`own-plan.js::scenesOf`）：计划页上一场戏是一行字，写手照的却是 `scenes` 里拆开的每一项。原来改了那一行只存下那一行，写出来的还是老样子。现在改过的那一行按“想要、受阻于、选择、结果”拆回去；作者用自己的话写的一行，就当这一场发生的事；没有动过的几场原样留着。拆法和拼法两头用同一批数据对着测。
474. 坏了、丢了的是那一件，不是那一类（`story/since_then.py`，`continuity_state.py::item_line`，`plan_facts.py::_of_another`）：第 22 章台上摔坏一盏灯，当晚就“另取一盏红灯点上”，物品账上却一直写着“灯盏：已毁坏”。八章以后排最后一章的计划，核对的人照这一行把目标、两场戏和章末一共六处的灯全改掉了，全书最后那盏亮着的灯成了一只空钩子。现在程序在坏掉以后的正文里找“另取、换了、新做”同一类的另一件，找到了就在账上那一行写明“没了的只是这一件，第几章又有另一件在用”，连原话一起给规划、写正文、审稿的人看；拿这一行去改计划的，不改，在事件里说一声。书里只有那么一件的，照旧改。正文用了同名的另一件，本地检查也不再报“已毁坏却又使用”。
475. 账上记过以后正文又写到的，带上最近一次的原话（`since_then.py::written_since`，`continuity_state.py::out_of_date`）：灯绳第 18 章交给守台的人，第 19 章已经又在孩子手里，账没有跟上，十二章以后还说在守台的人手里。现在一件东西最近一次写到是哪一章、那一句怎么说的，跟在它那一行后面，它在哪里、在谁手里以那一次为准；那一句里拿着它的（抱着、揣着、递过去，不是想起它）已经是另一个人，照旧账改计划的就不改。同名的有两件以上时不带，因为说不准写的是哪一件。
476. 作者交代的话，人人都看得到（`own_plan.py::his_words`、`wish_lines`、`names_in_wish`，`chapter_contract.py` 的“作者交代”，`plan_facts.py`）：“这次想怎么写”里的几句话，从前只有排计划的人看得到，后面核对计划的、排两边交锋的、写正文的、审稿的都不知道，核对的人把他点了名要的那盏灯拿掉，排交锋的让解差去喝斥他说过不要为难的孩子。现在这几句逐条写进本章合同，和别的哪一条对不上都以它为准，写手照着写，评审逐条核对；一处改法会拿掉他点了名的人、东西、地方，这一处和同一个缘由的几处都不动，计划页和事件列表写明哪几处和前文对不上、依据是什么，由他自己定。数目和日子不算点名，算错了照样改正。
477. 他改过的计划，路线调整不再碰（`rolling_replan.py`，`own-plan.js::mark`）：每写完一章，软件会照正文把后面几章的路线调一调，调过的那章计划就标成过了期。作者后来重新排了、改了，这个标记却没有拿掉，自动导演写到那里还是重排，手工写也以路线为先。现在他一排、一存，标记就拿掉；计划是他改过的那一章，路线也不再替他调。
478. 最后一面看的是她在场的那一场（`last_meeting.py::only_business`）：前一场里“债不转给她”提了她两回，程序就把那一场当成最后一面，白白退回去重想了一次。现在只认她自己开口、动手，或者有人迎着她、对着她的那一场；两个人从前说过的一句话（带着引号写在计划里的），也算是只有他们两个人懂的。
479. 引号里的话拿正文对，不拿记忆里的转述对（`plan_facts.py::_word_for_word`）：她第 24 章说的是“报晚了，结我自己添”，计划一字不差地引了；记忆里存的是缩短了的一句，核对的人就照那一句把计划里三处都改短了，还标着“原话”。现在计划里引号中的话，前面哪一章的正文里有一模一样的，就不许改；引号里只是一个钟点、一个数目的不算谁的原话，写错了照样改正。
480. 排错了早晚的，改时候，不改事（`plan_facts.py` 的改写要求）：设定写着白天敲鼓、夜里才挂灯，最后一章却排在上午，结尾停在台顶那盏亮着的灯上。核对的人看出来了，它给的改法是把灯改成“搁在灯架上待夜”，全书最后一眼就没有了；把起解挪到天亮以前，灯、数台阶的孩子、正在落的潮就全对上了。改写要求里写明了：事情没有错、只是那个时候做不成的，改那一场的时候，日子不动。光写这一句没有用，见第 481 条。
481. “那个时候没有这件事”由程序认，时候单问一回（`app/planning/another_hour.py`）：第 480 条的那句要求写进去以后，拿真模型对着同一份计划又试了八回，它报了四回，四回都还是把灯改没，一回也没有去改时候。现在改法依据的是设定里分早晚的一条规矩（白天怎样、入夜怎样，“以后”管到天亮，“以前”管到那时候），程序自己查：这一行写着的东西，规矩里只在别的时候才有，而那一场偏排在这个时候。动到的是本章路线、标题或者作者点名要写的，这些改法就一条也不用，另问一句“只挪时候，挪到哪里合得上”，带上规矩、当天算好的钟点、上一章停在哪里；答案要每一场都有、还是同一天、先后不乱、挪过去以后规矩真的说得通，才收下。挪过以后整份计划再核对一遍，因为中午说得通的事夜里不一定说得通。作者自己写明了钟点的不挪，只提醒；挪不动的照旧改事情；只是规划顺手写进去的一笔，也照旧改事情，不多问。拿那三十二回的真答案重放：灯一回也没有丢。
482. 标题里写的东西不许改没（`plan_facts.py::_title_gone`）：最后一章叫《白灯还亮在第四十一级》，核对时拿“台顶横杆五只铁钩”去改“挂回第四十一级”，说的其实是一处地方，结尾改成“白灯亮在台顶横杆”，标题就落了空。现在一行和标题有三对以上相连的字一样，改法就不许把其中任何一个字改没；这样的改法不用，同一个依据改的别的行也不用，记下来提醒。翻了一百三十八条真的改法，只拦下一条，那一条正是改错的。
483. 你交代过的，审计划的人也看得到（`plan_review.py::_fixed`、`_edits`）：第 30 章的交代里写着“钟四娘来送，只把那句话再说给他听”，计划照着排了；审计划的那一步嫌没有一场是主角先动手的，就把这一场改成“孟川先开口拦钟四娘要她说完”，写出来成了他讨一句、她照念一句。现在那一步的“已定稿，不能改”里也列着“作者交代”，谁来、谁先开口、说哪句话都照它，要改就改它没有说到的那一场；程序再把一道关：交代里点了名、原来由他先动手的那一场，不许换别人先动手，跟着换的那几行也一起不收。
484. 最后一面，有一样就够（`last_meeting.py::last_meeting`）：原来写的是“一两句话、一样递到手里的东西就够”，写手读成了两样都要，叫钟四娘从台阶根现捡了一块碎瓦片递给他，全书没有这样东西。现在写明：一两句只有他们两个人懂的话，或者前面写过的一样东西递到手里，有一样就够，临时捡来的不算。
485. 旁白不抢在人物前头说破（`said_again.py::told_first`）：最后一章留着一句最要紧的话，写手先让旁白把它的意思讲了一遍，“他到了配所，记潮的差事照旧做下去便是”，紧接着他才开口说“到配所，照旧记潮”。现在程序数得出来：人物说出口的一句，紧挨着的旁白里已经有了它六成以上的字眼，就列给只许删字的那位编辑，留他说出口的那一句。拿手头 229 章正文试过，只数出这一处，没有误报。
486. 能挪到哪两头，程序先算好（`another_hour.py::ways`）：第 481 条那一问拿真模型试了四回，三回说挪不动：一回说孩子夜盲，只能白天抱灯（这话是规划自己写的，设定里没有），一回说解差是清早来的；第四回把最后一场单独甩到晚上，两个解差押着人干等了一天。现在程序照那条规矩算出两头，“往前挪，落在寅时六刻前后（天亮以前）”“往后挪，落在戌时两刻前后（天黑以后）”，叫它挑一头，紧接着的几场一起挪；场与场之间比原来多空出四个钟头以上的退回去，同一天里比上一章停下来的时候还早的也退回去。它要说挪不动，得把设定里写着时候的那一句逐字抄出来，抄不出来就重想一回。拿真模型再试十二回，灯一回也没有丢，可两头都摆着，十回里有八回挑了晚上：前一章明明念过“明日一早起解”，它就编出解差等文书、等账清，拖了一整天。现在前一章给这一天说定了时候的事（`settled_hours`），离得远的那一头不摆出来；核对的人自己只挪了一场、和别的场接不上的（`moved_alone`），照样连别的场一起重排；挪好以后再核对的那一遍，不许把哪一场单独挪回去。
487. 排错了早晚，程序先指给核对的人看（`another_hour.py::elsewhen`）：同一份计划，八回里有四回他根本没看出来。现在哪一场当场写着的东西，设定里只在别的时候才有，就连同那一条设定列进“钟点”那一栏，让他判断是当场真有，还是只是说起它。翻了手头 41 份计划，只多指了一处，那一处写的是“往后该挂灯时”。
488. 早有一章答过的，不算欠着（`thread_repair.py::_moves`）：全书写完，核对线索的那一步说“定波四年决口到底死了多少人”没有回答，其实第 28 章韩敬斋当众说了“实死一百一十八人。我认。”。那一章在账本上写的是“推进中”，后面两章又提到它，核对的人手里就只有第 30 章的五段摘录。现在每一章写到这条线索时自己记下的那一句，连同正文里的原句，都按章列给他看；并进来的重复线索也算；旧书没有记那么细，就从记了名的那几章里各找一段最相关的。
489. 回头改前面的章，先看后面怎么说（`app/review/said_later.py`、`repair_list.py`）：整卷回顾看出“八月十三当众验牌”没有下文，给第 25 章列了一条，顺口举了三个例子，“如韩敬斋未到、塘务厅不肯开柜、会勘文书未下”。精修把三个例子原样写成一句话，得了 100 分；可是第 28 章塘丁念过那天的窄条，韩敬斋是来了的，要收牌，被人挡了回去。改稿的人手里只有这一章，审稿的也只对前面的章。现在动手以前，程序按清单上那一条的字眼到后面已经写好的章里找，说到同一件事的几句（越少见的字眼越算数，日子也算字眼）连同章号一起给改稿的人看，写明要和它们说的是一回事；改完把新写的几句和那几句两两摆在一起，问照字面能不能同时是真的，打架的退回去重写，两回都对不上就不改，缘故记在清单上。

490. 不联网搜索：专业工作台里原来有一个检索框，默认的免密钥搜索三回里三回都不对题，查到的也到不了写手那里。试过一版每章写之前自动查、对过网页原文再交给写手的做法，真搜两回，五件事只查到一件，还夹着认错的字，没有证据说正文因此更好，所以整套拿掉。考据资料由作者自己粘贴，提取和批准事实照旧。
491. 测试连通不等于保存（`model-settings.js`）：测试成功以后关掉窗口，填的 Key 就没了，作者一天里碰上两回。现在测试成功而有没保存的 Key 或地址，就写明“还没有保存”，旁边直接放保存按钮。
492. Key 存一次，所有书共用（`secret_store.py`）：Key 原来跟着单本书存，旧书要一本本重填，删掉那本书 Key 也没了。现在设置页保存时按接口地址另存一份，不属于任何书；打开书时按它自己的地址取，地址不同绝不借用；还没配过模型的书直接用上次选的接口和模型。只有设置页能改共用的 Key，普通保存带的可能是旧 Key，不算数。清除就对所有书生效。以前存在单本书里的 Key，更新后第一次启动时自动转成共用。
493. 换了服务不带旧 Key（`model-settings.js::serverOf`）：原来改了接口地址又没填新 Key，测试和保存都会把上一家的 Key 发给新地址。现在协议、主机、端口有一样不同就不带；那个地址以前存过 Key 的，测试时由后端按地址取出来用（`use_saved`）。改地址不算清除，换回去旧 Key 还在；恢复到地址不同的旧版本时也不带。
494. 数整类写法，不数单个用旧的词（`app/writing/measure.py`）：三十章测试书里“按”“压”两个字写了三百多次，“左手”却比旧版少了六成。点名哪个词用多了，模型就换旁边那个，动作一个没少。现在每章数四样：手上的小动作、写心里想什么的话、句子长短、三十个字以上的对白，和《骆驼祥子》《啼笑因缘续集》里数出来的比（小动作每千字 26 处对 2 到 4 处，心里话 1 处对 10 到 14 处）。差出好几倍的，写下一章时告诉写手缺什么。根子在提示词：“判断后立刻用动作落地”一类的要求散在六处，都改掉了。不扣分。
495. 难处不只是有人拦（`app/story/obstacles.py`、`scenes.py::room_note`）：测试书三十章里有二十六章都是有人挡路或者有人逼他，读者说中段章章一个样。用的办法每章都不同，所以原来的比对看不出来；而路线和计划的提示词又写着“具体人物采取什么行动阻止”。现在难处可以是天气、活计、钱和工夫不够、两头只能顾一头、自己人误会、自己拿不定主意；前四章里有三章都是被人拦，就要求这一章换一种。排计划时还会告诉它这一章多长，三千字排两场，最多三场，不再把事情挤成一句一件。
496. 让步以前，先有一样东西他答不上来（`standoff.py` 的 `undone`）：对手一条一条驳了五回，第六回忽然认了，因为计划里写的缘故是四条道理凑在一起，三条刚被他说过不算数。现在要写明是哪一样，它得在交锋的某一手里真的出现过，他先前没有驳倒过它，缘故也只留对着它的那一条；写手拿到的提示要求松口以前给这一刻单独一小段。
497. 谁早就听说过（`app/story/heard_before.py`）：主角八月十六就当面报过数，十八那天当众再报，在场的人都像头一回听见，读者问他为什么拖到今天。那一章的原文其实就在规划手里。现在程序按同一个数、同一个时辰、同样的字眼去翻前六章，把谁在哪天听谁说过单独列出来，要求写明听过的人这几天拿它怎么办了、说的人为什么今天又说。
498. 读者会问的，书里要有人讲（`app/story/unexplained.py`、`long_quiet.py::asked_aloud`、`own_questions.py::once_before`）：“为什么一向没有人说破”写在设定里，每一章的写手都看得到，都照着做，却没有一个人讲给读者听。现在程序查正文里有没有讲过，没有就交给一章，由天天碰得到它的人用自己的口气说三五句；最多请两回，讲过就不再提。书里自己问出口的问题记着没有回答的，到了写同一件事的那一章要给答案。排大纲时多问一句：从前也有过的那几回是怎么过来的。
499. 纸上写着的字，再拿出来还是那些字（`app/story/on_paper.py`）：第 12 章残页第四行是半个“陈”字，第 19 章念出来成了完整的“吴二狗”。现在计划里要再拿出来的纸，先从前面的正文里翻出哪一行写着什么、缺哪一处，交给规划和写手；写完以后逐行对一遍，同一行前后不一样就报出来，两章的原句并排。
500. 删完了，看看剩下什么（`app/review/stumps.py`）：删重复时把一段的后半截删了，剩下“他在海边测潮测了十四年。”孤零零夹在两个人的对话中间。原来只核对删掉的，不看留下的。现在一段删到只剩一句，而且和前后文没有一个共同的字眼，当场退回去；已经写好的章也查，只认解释某人来历、却没头没尾的那种句子，三十章里只报出这一处。
501. 前面的章写过的话（`app/story/read_before.py`、`said_again.py::read_again`）：测试书三十章有四十二句旁白在更早的章里差不多原样写过，人写的两本小说加起来五句。每章单看都没有毛病，所以逐章审校看不见。现在写完一章就和前四十章的旁白比，十二个字以上、六成相同的列给只许删字的那位编辑，附上前面那一章的原话。人物说的话不算，第二次说往往正是要紧处；名字、日子、数目也不算。
502. 旧事一回比一回隔得久（`anchors.py`）：主角心里那件旧事，原来每隔两章就请规划再想一回，三十章里七章提了同一件，句子也差不多。现在第一次以后隔四章，再隔六章、八章、十章；写手会看到前面用过的原句，不许照搬；这一章没有安排他想起来的，编辑可以删，原来“这是人物的心事，不许删”的保护不再管它。
503. 从前那一行要派上用场（`own_questions.py::other_life`、`anchors.py::his_own_eyes`）：穿越来的主角除了第一章，没有一处情节用得上他从前的本事。现在排大纲时要答两句：他从前会的在哪里帮了忙，又在哪里行不通或者害了他；写每一章时要有一处心里话是只有他这样的人才会那么想的。写普通故事、没有前后两种人生的，不问。
504. 写好的章免费从头再查一遍（`app/review/look_again.py`、`POST /api/project/repairs/found`）：审校只在写完那天看一次，后来新添的检查管不到旧章。第 11 章的引号错乱，查它的那条规则比那一章晚了三天。现在打开“项目体检”，程序把全书从头查一遍，不调用模型，三十章半秒，查出引号错乱、孤零零的一句、同一行字前后不一样各一处，正是读者挑出来的那三处，没有误报；另外列出前面写过的句子、书里问过没有回答的问题，还有第 494 条的四个数。勾上的进精修清单，不勾就什么也不动。
505. 写满小动作的句子，一句一句摆出来（`measure.py::busiest`、`tightening.py::_busy_hands`）：只在写之前说“少写动作”，拿不掉已经写在纸上的。现在一章的小动作超过人写的好几倍时，挑最满的八句列给编辑：局面没有因为它变样的整句删，几个动作连着的只留变了样的那一个；东西到了谁手里、放在哪里，后文用得上的留着。
506. 写出来的不占材料的地方（`budget.py::room_to_read`）：拿三十章逐章重排一遍提示词，到第 25、28 章材料放不下了，最先裁掉的是前两章的原文和近几章的摘要，因为 6.4 万的预算里先扣了八千给正文。模型装得下多少有文档可查的，现在正文也另算，三十章没有一处再被裁。看材料的上限还是作者定的那个数；临时补进来的几句（提醒、退回的答案、已经写出的半页）允许超出四分之一，不再因为差几个字整章报错。

## 发布形态

- `dist/InkForge` 是带齐运行环境的便携版，适合完全离线分发。
- `dist/InkForge-Deploy` 是体积更小的自动部署版，首次启动按需安装 Python 和锁定依赖。
- 两种形态都把作品、凭据、日志和备份放入用户数据目录，不写入只读安装目录。
- 自动部署启动器对官方 Python 安装包校验固定 SHA-256，依赖环境由应用版本和 `requirements.txt` 指纹隔离。

## 如何新增 / 删除一个功能

新增：

1. **后端包**：确定归属包（规划 → `app/planning`，写作 → `app/writing`，审校 → `app/review`，故事事实 → `app/story`，导入导出 → `app/io` …）。纯规则写成无 I/O 的函数；需要调用模型时接收 `completion` 回调或使用 `app.llm`，不要导入 `app.api`。项目 JSON 新字段在 `app/storage/schema/project.py::ensure_project_defaults` 里只做加法默认值。
2. **路由**：在 `app/api/routers/<功能>.py` 写 `create_<功能>_router(...)`，依赖通过参数传入（`lambda: container.store` 等）；请求模型放在路由文件或 `app/api/schemas.py`。
3. **注册**：在 `app/main.py::register_routers` 中 `include_router`；需要跨路由共享的回调放进 `app/api/container.py`。
4. **前端脚本**：新建 `static/js/features/<区域>/<功能>.js`，末尾用 `Inkforge.register("<功能>", {...})` 注册公开函数；按钮的事件绑定写在 `static/js/bootstrap.js`。
5. **样式**：新建 `static/css/features/<功能>.css`，颜色只用 `base/tokens.css` 的令牌。
6. **index.html**：按顺序加入 `<script>` / `<link>`，地址带 `?v=<APP_VERSION>`；新增按钮或面板入口。
7. **测试**：在 `tests/` 增加单元测试与 API 测试；运行 `python -m pytest -q`、`ruff check .`、`python scripts/check_static.py`、`python scripts/check_project.py`。`tests/test_architecture.py` 会检查依赖方向和静态资源引用。
8. 修改 HTTP 契约时同时提升 `app/core/config.py::API_SCHEMA_VERSION` 与 `static/js/core/state.js::REQUIRED_API_SCHEMA`。

删除：

1. 删除后端模块、路由文件及其在 `app/main.py` / `app/api/container.py` 中的注册和回调；`grep` 功能名确认没有其他导入。
2. 删除前端脚本、样式、`index.html` 中的引用、按钮与 `bootstrap.js` 中的绑定；`tests/test_architecture.py` 会发现未被引用的静态文件。
3. **不要删除作品数据**：项目 JSON 与 `project_extensions` 中该功能写过的键保持原样，确保旧作品照常打开；如需清理，另写幂等迁移。
4. 删除只覆盖该功能的测试，保留共用测试；更新 README 功能列表、发布说明和本文档。

长篇评测指标、基准集与运行器见 [长篇评测体系](evaluation.md)；实现位于 `app/evaluation/longform.py`。
