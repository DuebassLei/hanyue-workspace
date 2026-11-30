# 图片资源治理与部署分发

记录图片素材的体量构成、已完成的瘦身、压缩实测结论，以及部署分发的三个待选方案。
适用对象：图片工作室参考素材包（`apps/api/app/resources/image-studio-reference`）与手绘资源（`apps/api/app/resources/handdraw`）。

---

## 1. 现状账本

### 1.1 工作区资源

| 路径 | 体积 | 文件数 | 运行时用途 |
|---|---|---|---|
| `image-studio-reference/assets` | 32 MB | 610 | 风格 / 色彩 / 版式 / 影调参考图，`styles.json` 等直接引用 `thumb` 字段 |
| `image-studio-reference/gallery/thumbs` | 44 MB | 5784 | 姿势 / 服装 / 人像缩略图，`costume-zh.json`、`portrait-zh.json`、`pose-zh.json` 引用 |
| `image-studio-reference/gallery/data` | 3.9 MB | 15 | 素材元数据（名称、prompt、缩略图路径） |
| `handdraw/refs` | 19 MB | ~300 | 手绘风格参考图与 `_grid` 组合图 |
| `handdraw/swatches` | 1.1 MB | — | 色板 |
| **合计** | **约 102 MB** | — | — |

`image-studio-reference/gallery/img`（原图 264.8 MB）已于 2026-11-30 移出仓库，归档在
`storage/_archive/image-studio-reference-img/`，运行时不读取。

### 1.2 与代码的比例

```
apps/api/app 目录总计    107 MB
  ├─ 图片资源             102 MB   （95%）
  └─ Python 代码            5.4 MB  （5%）
```

`apps/api/Dockerfile` 第 43 行 `COPY app ./app`，`apps/worker/Dockerfile` 第 44 行同样
`COPY apps/api/app ./app`——**api 与 worker 两个镜像各携带一份完整的 102 MB 资源**。

---

## 2. 已完成的优化（2026-11-30）

| 动作 | 收益 |
|---|---|
| `gallery/img` 原图归档出库（5784 个文件） | 工作区 -264.8 MB |
| `git filter-repo` 重写历史，抹除该路径 | 本地 `.git` 354 MB → 92 MB；GitHub 仓库 → 26.5 MB |
| 删除 `.playwright-mcp` / `.screenshots` / `shots` | -36 MB |
| 缩略图端点加 `Cache-Control: immutable` + ETag/304 | 翻素材目录不再重复传输 |

`.gitignore` 已收录 `shots/`、`apps/api/app/resources/image-studio-reference/gallery/img/`、`.dev-tools/`。

---

## 3. 压缩收益实测（结论：不作为主要手段）

样本来自实际文件，重编码使用 Pillow（`quality` 为 webp 质量，`thumbnail` 为限宽等比缩放）。

| 手段 | 范围 | 效果 | 评价 |
|---|---|---|---|
| `tar.gz` 打包 | 全部 97 MB | 81 MB（-16%） | webp 已是压缩格式，deflate 挤不出空间 |
| thumbs 重编码 q=70 / q=60 | 5784 张，平均 5.6 KB | -11% / -18% | 270×360 已接近极限，降质可见 |
| assets 重编码 q=82 限宽 640 | 610 张 | -9% | 收益低于改动成本 |
| assets 重编码 q=80 限宽 800 | 610 张 | -13% | 同上 |
| assets 重编码 q=70 限宽 512 | 610 张 | -43% | 参考图明显发虚，影响选图判断 |
| assets 重编码 q=88 原尺寸 | 610 张 | +4.7% | 原始编码质量本就更低，重编码反而变大 |
| `zstd` | — | 环境未安装 | 即便可用，对 webp 提升有限 |

**结论**：压缩最多挤掉 16%，代价是画质或流程复杂度。真正的开销在「资源随镜像重复分发」，
应当拆分交付物，而不是压小图片。

---

## 4. 三个待选方案

### 方案 A：资源出镜像 + 宿主机挂载（推荐）

镜像只含代码，资源放宿主机目录只读挂载。**镜像体积 110 MB → 约 30 MB**。

改动点：

1. `apps/api/.dockerignore` 追加（排除资源，保留 `app` 其余部分）
   ```
   app/resources/image-studio-reference
   app/resources/handdraw
   ```
2. 仓库根 `.dockerignore` 追加（worker 构建上下文是仓库根）
   ```
   apps/api/app/resources/image-studio-reference
   apps/api/app/resources/handdraw
   ```
3. `infra/docker-compose.yml` 的 `api` 与 `worker` 服务各加一条只读卷
   ```yaml
   - ../apps/api/app/resources:/app/app/resources:ro
   ```
4. 新机器部署
   ```bash
   # 首次：全量同步资源到宿主机
   rsync -avz --progress apps/api/app/resources/ user@host:/srv/hanyue/app/resources/
   # 之后：只传变更，改代码时完全不传图
   ```

风险与注意：

- 宿主机目录缺失时，容器仍能启动。`image_studio_reference_catalog._load()` 在
  `MANIFEST.json` 不存在时返回空目录，素材库表现为空列表而非报错；但用户会看到
  「参考素材加载不出来」。部署检查里应加一条目录存在性校验。
- 挂载为 `:ro`，容器内不可写。缩略图是只读服务，不存在写入需求。
- `docker-compose.lowmem.yml` 若覆盖 `volumes`，需同步补充该条。

### 方案 B：仅 Dockerfile 分层（改动最小）

资源仍进镜像，但排到最后一层，改代码时命中缓存、不重传 102 MB。镜像总大小不变。

```dockerfile
# syntax=docker/dockerfile:1.4
# 代码层：不含资源，改代码只重建这一层
COPY --exclude=app/resources app ./app
# 资源层：单独一层，仅在资源变动时重建
COPY app/resources ./app/resources
```

- 需要 BuildKit（Docker 23+ 默认启用）与首行 `# syntax` 指令。
- `apps/worker/Dockerfile` 需做同样处理。
- 适合「不想动编排、只想让改代码的部署变快」的场景。

### 方案 C：打发布件 + 启动下载

资源打成 tar 包放 GitHub Release 或对象存储，容器启动时下载解压。

```bash
tar -czf reference-pack.tar.gz \
  -C apps/api/app/resources image-studio-reference handdraw
```

- 校验依据：`image-studio-reference/MANIFEST.json` 内含每个文件的 `sha256` 与字节数，
  可逐个比对。`handdraw` 目前无清单，需另行生成。
- 缺点：部署依赖外网可达，多一个失败点；容器启动变慢；镜像里仍需 `curl`/`tar`。
- 许可注意：`image-studio-reference/gallery/LICENSE` 声明**非商业限制**。发布件只能放
  私有仓库或私有对象存储，不可公开分发。

### 方案对比

| 维度 | A 挂载 | B 分层 | C 下载 |
|---|---|---|---|
| 镜像体积 | 110 → 30 MB | 不变（110 MB） | 110 → 30 MB |
| 改代码后部署传输量 | 仅代码层 | 仅代码层 | 仅代码层 |
| 首次部署传输 | 102 MB（rsync） | 102 MB（镜像） | 81 MB（tar）+ 校验 |
| 编排改动 | 需改 compose | 无 | 需加启动脚本 |
| 离线可用 | 是 | 是 | 否 |
| 失败模式 | 目录缺失 → 素材空 | 无 | 下载失败 → 素材空 |

---

## 5. 资源恢复与校验

- 原图归档：`storage/_archive/image-studio-reference-img/`（5784 个文件，278 MB，已被 gitignore）
  - 需要重新生成缩略图时拷回 `image-studio-reference/gallery/img/` 即可。
- 完整性校验：`MANIFEST.json` 的 `files[]` 每项含 `path`、`bytes`、`sha256`。
- git 历史备份：`/d/aicode/_git-backup-hanyue-20261130`（354 MB，filter-repo 执行前的完整 `.git`）。
- 上述两项在确认长期运行无异常后可删除，合计释放约 632 MB。

## 6. 验证清单

改动部署方式后，按此顺序确认：

1. `cd apps/api && .venv/Scripts/python.exe -m pytest tests/test_image_studio_reference_catalog.py tests/test_image_studio_api.py -q`
   —— 应 45 passed。
2. 容器内确认资源可见：`docker compose exec api ls app/resources/image-studio-reference`
3. 素材库页面：切换 7 个分类，缩略图全部可显示（重点看 pose / clothes / portrait / style）。
4. 缩略图响应头含 `Cache-Control: private, max-age=2678400, immutable` 与 `ETag`。
5. 再次请求同一缩略图带 `If-None-Match`，应返回 304。
