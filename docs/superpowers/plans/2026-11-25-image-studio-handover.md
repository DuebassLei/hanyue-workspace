# 图片工作室交付与运行说明

> 状态：开发与验收进行中，**不是发布批准或完整验收证明**。本文记录截至 2026-11-25 的已知事实与操作边界；并行改动完成后，应重新核对源码、测试结果和资源清单。详细阶段证据与历史记录见 [基线记录](2026-11-25-image-studio-baseline.md) 和 [重构计划](2026-11-25-image-studio-rebuild.md)。历史记录中的状态可能已经被后续记录更新。

## 1. 使用范围与当前入口

- 当前工作区正式页面为 `/images`，需要 `images.use`；旧 `/image-studio-preview` 入口重定向到新页面并保留查询参数与锚点。**工作区改动不等于已部署**。
- 工作台的项目页保存、提示词预览、单页/批次任务及历史以当前源码为准；生图和 AI 策划可能产生供应商费用。用户尚未授权本次真实付费供应商测试。
- 服务端目录提供分类、查询、分页和需要 `images.use` 的缩略图；前端通过认证请求加载图片。选择项描述是文字条件，不能将缩略图预览误称为模型收到参考图或保证视觉一致。
- 明确上传的参考图如模型不支持，不能静默忽略；内置风格的纯文字回退应向用户明确说明。不同供应商的支持范围及实际费用尚需单独验证。
- 原图与本地文字叠加导出品应分开标识；文字排版已有独立版本记录，但切换素材、页面离开及并发交互的保护与完整浏览器验收应以最终集成测试为准。
- 角色、贴图、分镜和文章目前共享图片任务入队边界，**不等于**它们已共享完整编译、能力适配和结果回写链；旧生图页面源码及兼容 API 尚未退役。贴图重画及投递顺序修复已有隔离测试，独立复审与最终集成复测仍在进行。

## 2. 素材来源、授权和完整性

当前本地资源包位于 `apps/api/app/resources/image-studio-reference/`，清单位于其中的 `MANIFEST.json`。导入脚本为 `apps/api/import_image_studio_assets.py`，收集本地参考项目 `assets/`、`gallery/` 和 `NOTICE.md`；不从网络下载。

- 用户在 2026-11-25 声明素材均已获授权并允许全部复制；清单将此记为**用户声明**，不是独立授权证明，也不替代上游许可证。
- 原 `gallery/LICENSE` 保留了图库的非商业限制；`assets/handraw-LICENSE.txt`、`NOTICE.md` 及清单中的来源、署名信息均须随适用素材保留。具体商用、修改、再分发的权利范围仍需由权利人授权文件和适用许可证核实，不能凭本说明扩大授权。
- 本次导入报告为 **12,204 个源文件、346,167,560 字节**，对目标逐文件重读的 SHA-256 核验报告为 0 项不匹配。清单自身不计入源文件数量。运行时目录将清单用于资源路径白名单，并不在每次访问时重新计算文件哈希。
- 动漫服装记录引用的远程图片未下载或代理，相关目录项可能无缩略图；资源包不是所有外链图片的离线副本。人像部分源记录共享文字描述，不能保证不同缩略图对应不同文本或生成效果。
- 素材数据包、其许可证及授权证明应作为发布审批的一部分；若证据不能覆盖实际用途，则不要分发、商用或启用相关素材。不要用测试通过替代权利核验。

### 离线导入

脚本要求源目录已有 `gallery/LICENSE`、`assets/handraw-LICENSE.txt` 和 `NOTICE.md`；要求目标父目录存在、目标路径不存在，拒绝源中的符号链接，且目标不得位于源目录内。**不要对现有资源包执行覆盖、删除或重新命名**；先确认来源与目标路径，并保留当前包和清单。

在已获许可的隔离环境中，新目标目录示意：

```powershell
python apps/api/import_image_studio_assets.py "<授权参考项目目录>" "<已有父目录>/new-image-studio-reference"
```

命令只创建新目标，不会自动替换产品目录；应先审阅输出清单、逐文件核验、许可证与目标目录，再决定后续发布流程。并发创建目标目录的竞争行为和本机无法创建符号链接时的相应测试尚未充分验证。禁止把占位符原样当作实际路径执行。

## 3. 容器和配置注意事项

`apps/api/Dockerfile` 以 `apps/api` 为构建上下文时使用 `COPY app ./app`；静态检查表明 `apps/api/.dockerignore` 没有专门排除参考资源包，因此资源存在于构建上下文时理论上会随 `app/` 复制。**未完成容器构建、镜像内容与干净环境启动验证**，不能据此声称发行包包含完整资源。资源包约 346 MB，需考虑镜像与存储成本。导入脚本在 `app/` 外，不因这条 `COPY` 自动进入镜像。

构建前应确认上下文中存在清单及资源、许可文本、无个人数据和凭据；`.env`、本地数据库、存储目录及虚拟环境不得打入镜像。部署系统的具体上下文和资源挂载方式需单独检查。本文不授权构建、推送或部署镜像。

当前目录服务在缺少 `MANIFEST.json` 时返回空的参考目录并继续提供内置预设；这不是资源完整性校验成功。部署验收需显式检查清单、各数据源、认证缩略图及完整性，不能以页面能打开代替资源校验。

## 4. 数据库迁移和回滚边界

源码中的 `init_db()` 使用 SQLAlchemy `create_all` 建缺失表，并执行附加迁移及模型同步；`infra/postgres/schema.sql` 包含工作室项目、批次、草稿及文字排版相关 DDL。并行开发可能继续修改模型或 DDL；**新库初始化 SQL 不是已经验证的生产升级或回滚方案**。

在任何真实环境操作之前，应由有权限的运维人员在与目标同方言、同版本的隔离库中：

1. 停止或安全排空相关写入和任务，核对正在执行、状态不明的供应商请求；未明确终止的请求可能仍计费，禁止自动重放未知结果。
2. 同时备份数据库和图片对象/存储文件，记录一致性时间点、应用与资源版本；验证备份可读取，并先在隔离环境做恢复演练。
3. 在备份副本上运行经审阅的升级步骤，核对新增表、索引、默认值、owner 归属、资产数量及文章/角色/贴图/分镜引用，测试旧客户端与新客户端并发语义。
4. 如果升级失败，停止新写入并按已演练方案恢复**匹配时间点**的数据库与素材文件；保留故障证据。恢复到旧应用版本可能无法读取或保留新版本新增的草稿、排版与任务数据，不应直接删表或假设代码回退就能回滚数据。
5. 升级、切换、恢复及真正部署均需单独批准。本文不提供已验证的生产回滚命令，不应对现有用户数据库执行试验。

真实 PostgreSQL 的升级、并发及备份恢复尚未验收；SQLite 测试通过不能证明 PostgreSQL 锁语义正确。Redis 多进程批次全局并发及重启恢复也未验收。

## 5. 已知测试与未完成事项

以下为特定时点的记录，不替代最终集成复测：

- 贴图惰性同步 CAS 修改后的后端隔离全量测试快照为 **1329 通过、2 跳过、3 条警告**；这不证明 PostgreSQL、Redis 多进程或真实供应商行为。
- 素材复制测试报告 **4 通过、2 跳过**，跳过与本机符号链接能力有关；目录与权限定向测试 **34 通过**，包含已登录但缺少 `images.use` 时缩略图请求被拒。容器打包及完整浏览器联调仍需验证。
- 前端全量曾出现 **210 通过、3 失败**，包含过期响应和卸载回归红灯；项目只读加载与写入状态分离后，前端全量测试快照为 **220 通过、0 失败**，生产构建成功；随后对旧草稿丢弃、保存等待和侧栏／路由项目切换添加保护；项目与手绘参数组合测试曾出现红灯，同目标请求复用修复后定向测试 **31 通过**。新一轮全量快照 **223 通过、0 失败**，生产构建成功；独立复审及浏览器验收进行中。角色、贴图、分镜、文章及图片提交边界定向测试曾有 **129 通过**；草稿、批次、排版与 schema 定向测试在另一并行快照为 **15 通过、3 条警告**。
- 隔离 SQLite 与环回 mock 的浏览器快照已验证历史、目录搜索与认证缩略图、反推保存冲突，以及草稿自动保存、刷新后重新选择项目恢复和模拟并发冲突时保留本地文本；另在模拟成功任务下验证文字和 4:5 裁切保存并刷新恢复。模拟原图为 1×1，导出视觉质量和排版并发冲突未验证；这些仅证明当时版本的已测路径，不代表当前最终版本或真实供应商通过。
- 批次恢复采用项目版本校验与 PostgreSQL 项目行锁；真实 PostgreSQL 的批次幂等与租约终止已于 2026-11-26 在隔离库实测（见第 5.2 节），但项目行锁在高并发下的争用表现未单独压测，SQLite 也不提供等价的 `FOR UPDATE` 保护。隔离浏览器在初始化锁修改后的快照中验证了延迟项目 GET 时 36 个输入控件禁用、项目及模拟 queued 批次恢复，以及手绘参数并存时无模型的提示和内容保留；后续快照中通过应用页面标签离开至 `/assets`，放行请求后观察 3.5 秒仍在该页且无非 GET 请求或页面错误，但不能证明迟到请求回调实际执行，也未覆盖侧栏入口；该快照之后代码仍在修改。没有验证手绘成功合成、颜色应用或任务终结。路由回滚失败检测已有定向测试；历史与素材预览的初始化锁已补充子组件保存阻断及父组件事件保护，但浏览器测试未能打开带素材的历史预览。项目 GET 期间共用 busy 阻止 SPA 离开的问题已分离只读加载状态并增加定向回归；相关独立复审及浏览器测试未完成，不能视为最终验收。
- 上述三项竞态已修复并补回归：新建项目确认跨项目切换后失效；旧草稿保存失败按 `draftGeneration` 忽略；最新路由完成后接管初始化解锁（旧请求无需完成，并校验卸载与 epoch）。五文件定向测试 **34 通过**，前端全量快照 **226 通过、0 失败**，生产构建成功（`ImageStudioWorkspace.vue` SHA-256 `50e4893B892D522050FB18374020D3ACF96D502F99929D752D5D14BF0DD30541`）。独立只读复审在同一快照上运行 `image-studio-project-navigation` **20 通过**，逐项核对 epoch 单调性、锁所有权、`routeProjectOpening` 复用与清理后**未发现可确认的新竞态**；复审同时指出 `beforeunload` 在只读加载期间不拦截属有意设计、真实 Vue Router/DOM 集成与 PostgreSQL 并发仍未覆盖。对应快照的浏览器联调仍在进行；这些结果不覆盖真实 PostgreSQL、Redis 多进程或供应商行为。
- 隔离浏览器复测（快照 `50E4893B…`，前端 18897 → 独立 API 18898 → 专用 SQLite，禁外连、本地 mock）验证：延迟 A→B 时编辑区整体禁用、B 完成即解锁且迟到 A 不覆盖；下拉 B 与路由 C 竞争时 C 获胜；延迟 GET 期间离开 `/assets` 成功且放行后无写请求；项目+手绘参数并存时参数保留、先项目后手绘、URL 收敛为 `project`；锁定期间历史预览的保存/替换/追加按钮均禁用且无持久化写。**复测发现并已修复**：预览面板“反推提示词”在锁定期间未禁用，真实环境会触发付费视觉模型；现已在 `StudioAssetPreview.interrogate()` 与按钮双重加 `readOnly`，并对主编辑区参考图反推的 `interrogateReference()`/`saveReferenceInterrogation()` 加 `editingLocked` 防御；补充静态与行为回归后，前端全量快照 **228 通过、0 失败**，生产构建成功（`ImageStudioWorkspace.vue` SHA-256 `53738F3F…`、`StudioAssetPreview.vue` SHA-256 `379D22DC…`）。浏览器在 bundle `ImageStudioView-CpzCdbN3.js`（23:40 构建）上复测：锁定期间预览面板反推按钮禁用且强制点击不产生请求、解锁后恢复；导出/排版面板在 fieldset 外但继承禁用，DOM 强制点击不产生 PUT，解锁后保存与重新打开恢复均正常；解锁后预览的保存/替换/追加行为符合预期。该 bundle 早于主编辑区参考图反推守卫（23:42 加入），故该项当时未验证。随后以含守卫的新构建（`race-dist/assets/ImageStudioView-53RsEVgU.js`，SHA-256 `fe440c94…`，源码仍为 `53738F3F…`/`379D22DC…`）复测：锁定期间预览面板与主编辑区参考图反推按钮均 `:disabled`，强制解除后点击均为 0 次 `/ai/image-interrogate`、无反推中状态与文本；解锁后两者恢复，参考图反推发出 1 次 POST 并出现 mock 文本，保存提示词发出 1 次 PUT，替换画面内容生效；导出/排版面板 9 个控件在锁定期全部继承禁用、DOM 强制点击无 PUT。全程无控制台错误。仍未验证：真实视觉模型反推与计费路径、真实键盘/指针在 fieldset 禁用下的交互（以 DOM 注入代替）、下载与导出实际产物、真实模型手绘合成、双窗口并发、真实供应商。
- 图片反推的条件保存使用提示词值比较；A→B→A 的 ABA 更新不能由此发现。冲突会保留反推结果，彻底解决需要版本字段及相关写入路径一致参与。
- 单张成品支持文字与裁切，项目 ZIP 当前只打包原图；多页成品 ZIP 的共享渲染、打包模块及 SQLite 清单原型已实现。工作台已加入「下载成品 ZIP（含文字排版）」按钮（`downloadFinished` → `finished-manifest` → `finishedExport`/`finishedZip`），仅在项目干净且有待导出页时可用，并明确提示与原图 ZIP 的区别。清单接口**不再对 PostgreSQL 返回 503**：已改为 PostgreSQL `REPEATABLE READ READ ONLY` 只读事务快照、SQLite 显式 `BEGIN`；但对应单元测试只校验发出的 SQL 与事务边界（替身 engine）；**真实 PostgreSQL 上的快照隔离与并发已由 2026-11-26 的独立验收覆盖**（240 次并发读无撕裂、只读事务拒绝 UPDATE，见第 5.2 节），而该按钮本身尚未做浏览器下载验收。导出组件及打包定向快照为 **19 通过**，含成品导出用例后前端全量为 **233 通过**。清单复审未发现新增阻塞项，但小连接池路由并发、损坏数据库 JSON 和文件路径并发替换仍未充分验证。打包是内存方式而非流式，数据大小限制不等于内存峰值上限，取消不能中断已开始的解码或打包；不能用原图 ZIP 冒充成品。
- 自动保存草稿、素材切换时未保存排版保护、完整下游迁移和旧链退役仍需集成验收。贴图恢复已针对 Redis 出队后领取前崩溃补充原子队列检查，并对超时 running 贴图避免自动重放；真实 Redis 多进程未验证。取消仅允许原子取消 queued，running 返回 409；迟到成功回写新增任务状态及图片 job ID 栅栏，惰性同步新增 job ID 和非终态 CAS，隔离 SQLite 定向测试报告 **58 通过**；独立静态复审未发现该 CAS 本身的确定性阻塞问题，真实数据库并发及过期 ORM 对象重新读取仍需验证。旧版未绑定 job ID 的链任务不会自动关联结果，需安全迁移或人工核实，不得猜测关联。被拒绝回写的资产可能成为孤儿。结果未知的 running 任务可能停留并阻塞后续链，操作员对账机制未完成，人工重试可能重复计费。
- 旧 NULL 绑定对账的设计边界：仅凭图片 ID 或相同提示词不足以证明历史任务归属；需要可信版本证据、唯一候选、所有权核验和与新任务创建共享的并发栅栏。证据不充分或存在歧义时只展示待核实状态，不自动绑定、不调用或重投供应商。上述是待实现方案，不是已验证的迁移工具。
- 真正发布前仍需完成：可证明隔离的浏览器验收、权限专项、资源/许可审核、生产同方言的**旧库原地迁移与回滚演练**、Redis 多进程验证；真实供应商测试须获得明确授权与费用预算后单独执行并记录。截至提交 `3379250`，后端为 **1332 通过、2 跳过**，前端为 **233 通过、0 失败**，生产构建成功。
- **真实 PostgreSQL 17.7 已于 2026-11-26 单独验收**（详见 [基线记录](2026-11-25-image-studio-baseline.md) 文末「真实 PostgreSQL 验收」）：在独立库 `hanyue_verify_retire` 中实测了建表、版本冲突 409、`finished-manifest` 的 REPEATABLE READ 只读快照与 240 次并发读无撕裂、批次幂等、租约终止、原图 ZIP、文字排版版本控制与 `latest-batch`，共 12 项；开发库 `hanyue` 未被写入。本轮我独立复核了其中可离线验证的部分：PG 17.7 仍在 `127.0.0.1:5433` 运行，日志显示 `hanyue_verify_retire` 于 09:14:32 创建、09:16:26 出现 `cannot execute UPDATE in a read-only transaction`（证明只读快照生效）、09:22:33 多个连接集中关闭，且当前实例上仅存 `hanyue` 库（验证库已清理）。因此「PostgreSQL 并发与只读快照未验证」的旧表述作废；**仍未验证的是旧库原地迁移、回滚演练、进程崩溃恢复时序，以及 Redis 多进程**。

## 5.1 提交记录

- `3379250`（本地 `main`，**未推送**）：图片工作室重构、竞态修复与授权素材入库，共 12,365 个文件，其中 12,208 个属于 `apps/api/app/resources/image-studio-reference/`（约 346 MB）。`.git` 体积由 28 MB 增至约 416 MB。
- 该提交包含的素材包沿用第 2 节所述授权边界：用户声明不等于上游许可或商用/再分发权利证明。
- 本地验收脚手架（`apps/web/.e2e-*.vite.config.mjs`、`apps/api/.e2e-handdraw-isolated-seed.py`）已随该提交入库；它们固定指向 127.0.0.1 端口与隔离测试账号，不用于生产。

## 5.2 真实 PostgreSQL 验收的独立复核

2026-11-26 的 PostgreSQL 17.7 验收记录在 [基线记录](2026-11-25-image-studio-baseline.md) 文末。本轮从离线证据独立复核（未连接开发库、未写入任何库）：

- `infra/.pgdev/server.log` 记录 `CREATE DATABASE "hanyue_verify_retire" OWNER "hanyue"`，时间 2026-11-26 09:14:32。
- 09:16:26 记录 `ERROR: cannot execute UPDATE in a read-only transaction` 与 `STATEMENT: UPDATE image_studio_projects SET title = title`，与「只读快照事务拒绝写入」的结论一致。
- 09:22:33 多个客户端连接集中断开，与验收结束后关闭 API 进程的时间吻合。
- 只读查询 `pg_database`（仅元数据）确认当前实例只剩 `hanyue` 一个业务库，`hanyue_verify_retire` 已清理，开发库未被额外创建或遗留。
- 注意：`log_min_duration_statement=500` 意味着耗时低于 500 ms 的语句不落日志，因此「日志中没有 DROP 记录」不构成反证；库是否存在的结论来自 `pg_database` 查询，而不是日志缺失。

仍未由真实 PostgreSQL 覆盖：旧库原地迁移、回滚演练、进程崩溃后的恢复扫描时序、Redis 多进程。

## 5.3 成品 ZIP 渲染与打包的真实浏览器验证（2026-11-26）

工作台按钮已完成端到端点击验收（2026-11-26），导出核心链路也在真实 Chromium 中用**未改动的源码**验证（esbuild 直接打包 `finishedExport.js` + `finishedZip.js`，跑真实 canvas 与 PNG 编码，不经过 API、不调用供应商）：

- 端到端点击：用生产构建 `dist/` 在 Chromium 打开 `/images?project=P1`（`dist` 构建时间晚于 `src/` 全部文件，已用 `find -newer` 校验，不是旧包），在 `fetch` 层 mock 后端（不触供应商），按钮处于可用态后点击「下载成品 ZIP（含文字排版）」→ 触发下载 `image-studio-finished.zip`，**落盘 1895 字节**；JSZip 解出 `01-01-edited.png`、`02-01-edited.png` 两条目录项，页序正确。
- 落盘文件可信：两项 PNG 签名均为标准 8 字节；第 1 页 `square` 源自 64×64 → **64×64**，第 2 页 `original` 源自 48×60 → **48×60**，说明经过了真实渲染与裁切而非原样拷贝。
- 顺带覆盖项目加载路径：这次是带 `?project=P1` 直接进入，真实浏览器里走通 `applyWorkspaceRoute` → `openProject`，侧栏显示「版本 1 · 第 1 页」，`initializing` 正常解锁（下载按钮可点即证明编辑锁已释放）。
- 正常路径（组件级）：乱序输入两页（第 2 页在前）→ 输出 `application/zip`，条目按页序命名。
- 裁切规则生效：`square` 把 48×60 源图裁成 **48×48**；`original` 保持 **64×64**（读 IHDR 得到）。
- 负面路径：素材 404 → `第 1 页素材读取失败：404`；空清单 → `当前版本没有可导出的成品…`；伪造非 PNG → 被解码与签名校验拦下，报 `图片无法解码`。
- 仍未验证：超大图（>8192px 或 >1600 万像素）的内存峰值、取消在渲染中途的行为、真实 PostgreSQL 数据经 HTTP 的完整链路。

临时 harness 与本地静态服务已删除，未提交。

## 5.4 P6 旧链路退役的静态与测试复核（2026-11-26）

对计划 P6 的验收项逐条落地，均在当前工作树实跑通过，不涉及供应商、不影响生产数据：

- **旧生图入口**：`POST /ai/image-generations` 保留为显式 `410`（`endpoint_retired`），不再解析请求体、不入队、不碰供应商；前端 `src/` 与 `tests/` 中无任何对该路径的实际调用。`tests/test_image_job_submission.py`、`tests/test_optimizations.py` 断言状态码与错误码。
- **旧路由**：`/image-studio-preview` 在前端 `router.js` 中为 redirect → `{ name: 'images', query, hash }`，由 `image-studio-formal-route`、`image-studio-router-behavior` 等测试锁定。
- **角色候选可接受/拒绝**：`test_characters.py` 的 `test_accept_promotes_first_image_to_primary`、`test_reject_deletes_candidate_asset`、`test_regenerating_same_angle_evicts_old_candidate_asset`。
- **贴图锚点与文生图区分**：`test_characters.py` 的 `test_generate_queues_anchored_job_and_tracks_pending`、`test_generate_without_anchor_is_text_to_image`。
- **批量链与失败重试**：`test_image_studio_batch_atomicity / _concurrency / _lease` 覆盖批量原子性、并发与租约；`test_characters.py` 的 `test_character_image_job_failure_marks_pending`、`test_character_image_submission_failure_leaves_no_job`、`test_pending_with_deleted_asset_reports_failed_not_crash` 覆盖失败后待重试与不崩溃。
- **分镜旧任务不覆盖新版本**：`test_storyboards.py` 的 `test_stale_storyboard_job_does_not_overwrite_retry`、`test_breakdown_appends_and_refuses_to_overwrite_scene`。
- **文章封面/正文图片写回**：`test_wechat_mp.py` 走「封面素材 → 正文图 → draft/add」三步，并断言正文占位符被真实图片 URL 替换。
- **旧任务可查看**：`test_image_studio_history.py` 的 `test_history_filters_owner_paginates_and_resolves_old_assets`。

实跑结果：`test_characters / test_storyboards / test_image_studio_history / test_wechat_mp` 共 **67 passed**；`test_image_job_submission / test_optimizations / test_negative_prompt_pipeline` 共 **52 passed**；`test_image_studio_batch_atomicity / _concurrency / _lease` 共 **16 passed**；前端路由相关五文件（`image-studio-formal-route` 3、`image-studio-router-behavior` 2、`image-studio-handdraw-route` 5、`image-studio-project-query` 1、`image-studio-project-navigation` 20）共 **31 passed**；前端全量 **233 passed**。

仍未在本节覆盖（无法在当前环境验证，不作通过）：旧库就地迁移与回滚演练、进程崩溃后的恢复扫描时延、Redis 多进程、真实供应商链路、素材商用/再分发权属。

## 5.5 独立复审发现的三个缺陷与修复（2026-11-26）

对三处竞态修复与编辑锁守卫做了一次独立只读复审（换一个代理从零读代码，不复用我的结论）。复审确认原修复本身成立（`persistDraft` 代际校验、`applyWorkspaceRoute` 的 finally 只对最新 epoch 解锁、`routeProjectOpening` 不会把 `projectLoading` 卡在 true），但查出三个周边缺陷，均已修复并加测试：

- **加载期间可从弹层改状态**：`StudioHanddrawStyle` 渲染在 `<fieldset :disabled="editingLocked">` 之外，`applyHanddraw` 原先没有锁；项目 A→B 切换的加载窗口里选风格会 `dirty=true`，随后要么向**旧项目 A** 写草稿、要么被 B 的加载静默覆盖。修复：弹层新增 `readOnly` prop（样式按钮/颜色下拉/「使用该风格」禁用，`choose`/`confirm` 函数内再挡一次），工作台绑定 `:read-only="editingLocked"`；`applyHanddraw`/`clearHanddraw` 增加 `editingLocked` 守卫；`persistDraft` 与 `queueDraftSave` 在 `projectLoading` 时跳过；`openProject` 在 `confirmExportDiscard()` 之后复查 `dirty`，若期间被改动则取消切换并恢复地址。
- **瞬时错误造成死锁**：原先任何异常都置 `draftBlocked=true`，于是自动保存停、手动保存被拒、`dirty` 又禁止切换项目，用户只能刷新丢稿。修复：仅 `409 draft_conflict` 置 `draftBlocked` 并拉取服务器草稿填入 `staleDraft`（现有「复制/丢弃旧草稿」入口可用）；网络/5xx 改为指数退避重试（900ms→30s），手动保存不再被误挡。
- **`load()` 挂起永久锁编辑**：`fetch` 无超时，`/image-provider/status` 半死会让 `await load()` 永不返回，`initializing` 永远为 true。修复：`load()` 用 15s `AbortController` 上限，超时明确报错并解锁；`loadRecentAssets` 不再阻塞解锁。

测试：`image-studio-project-navigation.test.mjs` 新增 5 条行为用例（加载中不写旧项目草稿、锁定时不能选手绘、瞬时失败可重试且手动保存可用、409 暴露服务器草稿、挂载加载超时解锁），该文件 **25 passed**；`image-studio-dialogs` **7 passed**；`image-studio-preview-interrogation-race` + `image-studio-reference-save` **5 passed**。

诚实说明：新测试的判别性是按"每条断言对应被改的那一行"推定的，没有用"回退修改再跑"实证——`git stash` 被权限策略拒绝，未用破坏性手段绕过。内存不足导致前台全量测试被系统终止，未重跑全量，故不声称全量通过。

## 6. 本次操作限制

保留工作区中既有未提交改动；未经后续明确授权，不提交、不推送、不部署、不调用付费供应商。遇到权限、授权文件、生产环境或真实供应商测试边界，应停止在该边界并如实记录；不得把 mock、历史版本或尚未执行的检查标为当前通过。
