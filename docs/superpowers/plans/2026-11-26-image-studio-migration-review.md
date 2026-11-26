# 图片生成迁移改造核查手册

> 基准日期：2026-11-26。本文依据当时的源码、工作区状态及已记录的验证结果整理，供后续核查，不是发布批准书。本文所涉部分修改尚在工作区、未提交；后续核查须以实际部署版本及 Git 提交为准。
>
> 关联材料：[迁移交接记录](2026-11-25-image-studio-handover.md)、[迁移基线](2026-11-25-image-studio-baseline.md)、[改造计划](2026-11-25-image-studio-rebuild.md)。这些文档包含不同时间的快照；遇到冲突时应核对代码及相应测试记录，不能直接把历史结果视为当前版本验收。

## 1. 范围与入口

本次迁移涉及图片生成工作台、项目与多页面、提示词及素材选择、历史任务、手绘风格、导出与后端任务链。它不等于其他所有图片生成调用方都已迁完，也不代表旧库升级、真实供应商和生产并发已验收。

| 入口 | 当前行为 | 权限/兼容 |
| --- | --- | --- |
| `/images` | 图片生成工作台 | 页面及核心接口使用 `images.use` |
| `/image-studio-preview` | 重定向至 `/images` | 保留 query/hash |
| `/image-references` | 图片资源库，浏览姿势、服装、人像、画风、主题色、版式 | 使用 `images.use`；与用户个人素材图库 `/assets` 不同 |
| `/prompts` | 提示词库 | `prompts.use`；管理操作另有权限 |
| `/handdraw` | 独立手绘风格页，可进入图片生成 | 旧地址保留；前端路由使用 `prompts.use`。手绘 API 自身的权限检查应以各端点代码为准，不应仅凭路由权限推断 |
| `/image-styles` | 旧地址重定向至提示词库的封面图类型 | 保留既有兼容行为 |
| `POST /ai/image-generations` | 返回 410 `endpoint_retired`，不入队 | 仅说明此旧入口退役，不代表所有旧链路退役 |

菜单由后端数据库管理；默认菜单种子在 `apps/api/app/services/rbac_service.py`，前端静态兜底在 `apps/web/src/ui/nav.js`。旧默认名称“图片参考资源库”会在后端播种时改为“图片资源库”，管理员自定义的其他名称不覆盖。核查旧环境时还需确认菜单绑定、角色权限及重启后的实际显示。

## 2. 用户可见功能与预期

### 工作台

- 可临时创作，也可新建/打开项目；项目包含页面和版本，提供页面切换、复制、增删及排序。
- 项目编辑包含自动草稿和显式“保存项目版本”。草稿不等同于已保存的正式项目版本；批量生成和导出以已保存版本为准。跨页面、项目切换、草稿冲突及失败重试需要按实际界面验证。
- 提示词库通过弹窗选择，可替换或追加内容；内容仍来源于现有提示词库，不因素材库拆分而迁移或删除。
- 选择姿势、服装、人像、画风、主题色、版式时，通过弹窗浏览搜索并回显所选信息。项目旧默认值与页面覆盖值仍有继承、显式禁用和自定义三种语义。
- 工作台只有一个新的“画风”选择入口。旧项目的 `sceneStyle` 是独立历史字段，后端仍会将其编译进提示词；若存在，界面显示历史场景画风，可单独清除或在存在默认值时恢复，不能静默丢弃。新旧字段并存时要核查最终预览，避免误认为只使用一个风格。
- 手绘风格有自己的选择/合成流程。切换模型可能触发重新合成；是否附带参考图取决于模型能力和服务端计划。

### 素材与历史

- 图片资源库按类别展示目录、搜索、分页、图片或文字预览；手绘风格通过独立入口访问，数据模型未强行合并。
- 目录记录包含文字描述及可选缩略图。**预览图片不自动成为生图参考图**；目录选择用于拼接文字，实际参考图需按工作台的参考图流程单独提供。
- 主题色和版式的部分内置方案无缩略图，界面现用名称和文字描述替代空白图块。本机服务函数曾返回主题色 46 项、版式 180 项；这只是当时本地数据快照，数量取决于资源包和版本。
- 用户曾反馈主题色、版式空白；完整空白现象未复现，文字方案展示已改善，但不能认定根因已确认或所有环境已修复。后续仍需在实际环境检查列表请求、缩略图请求、权限和资源包。
- 历史任务区分生图与旧版图片处理任务，按游标加载；可用结果显示认证缩略图并打开预览，缺失或失权素材显示不可用。历史记录受用户归属及权限约束，不能把缩略图可用性当作任务成功的唯一依据。

### 导出

- 原图 ZIP 和含文字排版的成品 ZIP 是不同操作；导出依赖已保存的项目版本及其结果清单。成品 ZIP 依赖前端渲染能力；浏览器模拟接口测试不能替代真实后端、真实数据和大图压力验证。

## 3. 技术链路与关键边界

1. 工作台主控 `apps/web/src/features/image-studio/ImageStudioWorkspace.vue` 管理项目、草稿、生成、批次、预览和交互；页面组件位于同目录。
2. 选择器 `StudioSelections.vue`、`StudioCatalogPicker.vue` 和 `catalogBrowser.js` 调用目录接口，处理搜索、分页、认证缩略图、过期请求及对象 URL 清理；图片资源库使用 `ReferenceCatalog.vue`。
3. `apps/api/app/modules/ai_images.py` 提供项目、草稿、预览、目录、生成与批次入口。结构化字段由 `apps/api/app/services/image_studio_compiler.py` 生成提示词；生成时校验模型、参考图所有权、尺寸和预览一致性，并提交任务快照。
4. `apps/api/app/services/image_studio_reference_catalog.py` 合并内置和迁移目录，只对 manifest 列出的本地 WebP 提供受控缩略图；缺少 manifest 时迁移目录不可用，内置文字选项仍可存在。`style` 与历史 `sceneStyle` 共用素材源，但编译字段仍各自保留。
5. 历史查询 `apps/api/app/modules/jobs.py`；历史卡片和图片加载分别为 `StudioLegacyHistory.vue`、`StudioHistoryThumbnail.vue`。资源通过认证接口获取，不应改成无鉴权直链。
6. 成品清单 `apps/api/app/modules/image_studio_finished_manifest.py`；批次恢复 `apps/api/app/modules/image_studio_batch_recovery.py`；输出代码 `finishedExport.js`、`finishedZip.js`。版本、租约和任务快照相关约束不应绕过。

素材包和上游许可说明见 `apps/api/app/resources/image-studio-reference/MANIFEST.json` 及关联交接文档。资源包中的用户授权声明不是对商业使用或再分发权利的独立证明；图库原许可注明非商业限制。使用、分发和部署前须自行确认权利及署名义务，不应复制或分发未获授权素材。

## 4. 核查清单

### 页面和权限

- [ ] 记录待核查版本的 commit、工作树状态、部署环境及测试时间；检查是否包含本文所述未提交改动。
- [ ] 用实际角色检查 `/images`、`/image-references`、`/prompts`、`/handdraw` 的菜单与访问权限；无权时接口和页面均不得泄露受限数据。
- [ ] 检查旧 `/image-studio-preview` 的 query/hash、`/handdraw` 及 `/image-styles` 链接；确认管理员自定义菜单未被覆盖。
- [ ] 试验桌面/移动布局、键盘焦点、弹窗关闭、空/加载/错误/重试状态及深浅主题。

### 项目和生成

- [ ] 新建项目、修改名称及页面，分别检查草稿恢复与正式版本保存；切换项目、页面和刷新后确认没有串写或丢失。
- [ ] 对默认选择、当前页覆盖、清除和恢复分别验证；打开含旧 `sceneStyle` 的项目，确认它仍可见，清除/恢复仅影响预期范围，预览反映实际字段。
- [ ] 测试提示词替换/追加、姿势与服装选择、画风选择以及手绘模型切换；分别检查文字选择与真正的参考图上传。
- [ ] 在隔离环境验证预览、单页及批次提交、幂等、任务状态与历史回显；不要在未授权时调用付费供应商。

### 资源与历史

- [ ] 核查目录接口 `GET /ai/image-studio/catalog` 的 `color`、`layout` 列表、分页及搜索；区分文字方案、缩略图加载失败和整个请求失败。
- [ ] 检查资源包 manifest、列出的文件及运行镜像是否完整；对真实用户检查认证缩略图能否加载，查看网络状态码和服务端日志，不记录令牌或敏感信息。
- [ ] 检查成功、失败、进行中和历史处理任务；测试缩略图、点击预览、缺失素材、无权访问及加载更早记录。
- [ ] 核对原图与成品 ZIP 的版本、清单、文件及排版；大图内存和取消行为另行压测。

### 上线前专项

- [ ] 在隔离环境演练同数据库方言的旧库原地升级，以及数据库和对象存储的配套备份、恢复与回滚。
- [ ] 对真实 Redis 多进程、租约、恢复扫描、锁竞争及异常退出进行专项验证；不要用 SQLite 或新建空库结果替代生产场景。
- [ ] 明确旧任务无法可靠关联、运行中结果未知及人工对账方案；不要盲目重投可能重复计费的任务。
- [ ] 真实模型、视觉反推或生图验收须先取得明确授权和费用预算；记录模型、能力、费用与结果，不把模拟服务结果写成真实供应商验收。

## 5. 可复现检查与已知结果

以下命令从仓库根目录执行；后端测试须先确认依赖及测试数据库隔离，不要指向生产数据：

```powershell
node --test apps/web/tests/image-reference-library.test.mjs apps/web/tests/image-studio-selections.test.mjs apps/web/tests/image-studio-overrides.test.mjs apps/web/tests/image-studio-text-catalog.test.mjs apps/web/tests/image-studio-legacy-history.test.mjs apps/web/tests/image-studio-catalog-browser.test.mjs apps/web/tests/image-studio-prompt-picker.test.mjs
npm --prefix apps/web run build
python -m pytest apps/api/tests/test_image_studio_compiler.py apps/api/tests/test_image_studio_reference_catalog.py apps/api/tests/test_image_studio_history.py apps/api/tests/test_image_studio_draft.py apps/api/tests/test_image_studio_finished_manifest.py -q
```

- 2026-11-26 文档整理时，上述第一条前端定向测试实跑 **20/20 通过**。前端生产构建在此前本轮画风合并后通过；本次整理没有重新执行构建或上述后端命令。
- 先前有本地 Chromium 加模拟后端的交互验证，包括资源库移动端分类切换；不代表真实后端、真实账户或供应商全链路通过。
- 先前完整前端测试中，草稿自动保存和手绘路由相关测试存在失败，曾与当时 `HEAD` 源码对照；不能把历史全量通过数字套用到当前工作树。最新完整前后端回归、真实浏览器/账户全链路及生产验收未完成。
- 交接文档记录过隔离 PostgreSQL 测试；其中并发读取脚本可能提前退出，**不能据此声称已完成 240 次并发读取**。隔离新库的结果也不能证明生产旧库升级、Redis 多进程或实际供应商路径通过。

## 6. 后续核查记录模板

复制本节填写；失败或未执行的项目保持原样，不要改为通过。

- 日期 / 执行人 / 环境：
- Git commit、工作树状态、部署版本：
- 数据库和 Redis 环境、隔离方式：
- 检查项目及命令：
- 结果、失败日志或截图位置（脱敏）：
- 模拟接口 / 真实后端 / 真实供应商的边界：
- 素材版本与授权核查：
- 未完成事项、责任人与下一步：
