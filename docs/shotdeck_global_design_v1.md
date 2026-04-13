# ShotDeck 图片归档与元数据采集全局设计（V1）

## 1. 文档目的

本文档用于定义 ShotDeck 图片采集与本地归档的统一落盘规范。  
目标不是只下载一批图片，而是建立一套可长期维护、可人工浏览、可程序检索、可后续扩展的本地资料库。

本设计适用于后续基于浏览器自动化方案（如 Playwright）实现的图片采集流程。

---

## 2. 设计目标

### 2.1 核心目标

1. 将截图按**电影维度**进行归档，方便人工直接浏览。
2. 为每张截图保存完整的**结构化元数据**。
3. 保留每次采集时的**筛选上下文**，避免后期丢失来源信息。
4. 避免同一张图被重复保存多次。
5. 为后续二次筛选、导出、统计分析提供基础索引。

### 2.2 设计原则

- **人工浏览优先**：目录结构要直观。
- **元数据完整优先**：图片不能脱离字段信息单独保存。
- **一图一份原件**：同一图片不重复下载、不重复存储。
- **索引驱动分类**：复杂分类依赖元数据，不依赖手工分文件夹。
- **可追溯**：能回溯图片是在哪次任务、什么筛选条件下被采到的。
- **可扩展**：字段可以逐步扩展，不破坏现有结构。

---

## 3. 总体方案

采用“**按电影分目录 + 单图元数据 + 电影级索引 + 全局总索引**”的方式进行本地归档。

### 3.1 组织层次

- **一级组织**：按电影名称归档到独立文件夹。
- **二级组织**：每部电影内部拆分为 `images/` 与 `metadata/`。
- **局部索引**：每部电影生成 `index.csv`。
- **全局索引**：全库生成 `_manifest/manifest.csv`。
- **运行记录**：每次采集写入 `_manifest/runs/*.json`。

---

## 4. 根目录结构

```text
shotdeck_archive/
  _manifest/
    manifest.csv
    runs/
      20260410_001.json
      20260410_002.json
    errors.jsonl

  Her (2013) [title_8271]/
    title.json
    index.csv
    contact_sheet.jpg
    index.html
    images/
      000001__shot_a1b2c3.jpg
      000002__shot_d4e5f6.jpg
    metadata/
      000001__shot_a1b2c3.json
      000002__shot_d4e5f6.json

  Drive (2011) [title_1042]/
    title.json
    index.csv
    contact_sheet.jpg
    index.html
    images/
    metadata/
```

---

## 5. 目录命名规则

电影目录统一使用如下格式：

```text
{movie_name} ({year}) [title_{title_id}]
```

### 5.1 示例

```text
Her (2013) [title_8271]
Drive (2011) [title_1042]
Suspiria (1977) [title_553]
Suspiria (2018) [title_8912]
```

### 5.2 命名要求

1. `movie_name` 使用详情弹框或详情页中的正式片名。
2. `year` 使用上映年份；若缺失，使用 `UnknownYear`。
3. `title_id` 使用站点内可获取的唯一标题标识；若暂时无法获取，先用 `unknown`。
4. 文件系统非法字符统一替换为 `_`：
   - `/`
   - `\\`
   - `:`
   - `*`
   - `?`
   - `"`
   - `<`
   - `>`
   - `|`
5. 连续空格合并为一个空格。
6. 尽量保留原始可读性，不强制转为全小写 slug。

### 5.3 示例转换

原始片名：

```text
Spider-Man: Homecoming
```

落盘目录名：

```text
Spider-Man_ Homecoming (2017) [title_3321]
```

---

## 6. 图片与元数据文件命名规则

### 6.1 图片文件名

统一格式：

```text
{seq:06d}__{shot_id}.jpg
```

示例：

```text
000001__shot_a1b2c3.jpg
000002__shot_d4e5f6.jpg
```

### 6.2 元数据文件名

与图片文件保持一一对应，仅扩展名改为 `.json`：

```text
000001__shot_a1b2c3.json
000002__shot_d4e5f6.json
```

### 6.3 命名目的

- 保证同一电影目录内排序稳定。
- 便于图片与元数据快速对应。
- 便于断点续跑与重复校验。
- 避免只用 `1.jpg / 2.jpg / 3.jpg` 导致后期混乱。

> 说明：`seq` 是该电影目录内的顺序号，不是全局顺序号。

---

## 7. 电影级文件设计

每部电影目录内至少包含以下电影级文件：

### 7.1 `title.json`

保存电影级基础信息。

#### 示例

```json
{
  "title_id": "title_8271",
  "movie_name": "Her",
  "release_year": 2013,
  "media_type": "Film",
  "folder_name": "Her (2013) [title_8271]",
  "source_title_url": "https://shotdeck.com/...",
  "first_seen_run_id": "20260410_001",
  "last_seen_run_id": "20260410_001",
  "shot_count": 248,
  "created_at": "2026-04-10T12:00:00Z",
  "updated_at": "2026-04-10T12:30:00Z"
}
```

### 7.2 `index.csv`

保存该电影下所有截图的结构化汇总信息，便于 Excel、表格工具或脚本读取。

### 7.3 `contact_sheet.jpg`

电影目录的缩略图总览图，用于人工快速浏览该电影的整体视觉风格。

### 7.4 `index.html`

电影目录的本地静态浏览页，用于展示缩略图及主要元数据字段。  
该文件不是必需，但强烈建议生成。

---

## 8. 单张图片元数据结构

每张图片对应一个 JSON 文件，结构如下。

### 8.1 示例结构

```json
{
  "shot_id": "shot_a1b2c3",
  "title_id": "title_8271",
  "movie_name": "Her",
  "release_year": 2013,
  "sequence_in_title": 1,

  "detail_url": "https://shotdeck.com/...",
  "image_url": "https://...",
  "local_image_path": "images/000001__shot_a1b2c3.jpg",

  "file_sha256": "d6d4f3...",
  "image_width": 1920,
  "image_height": 1080,
  "downloaded_at": "2026-04-10T12:05:33Z",

  "fields": {
    "tags": ["close up", "reflection", "mirror"],
    "genre": ["Drama", "Romance"],
    "director": ["Spike Jonze"],
    "editor": ["Jeff Buchanan", "Eric Zumbrunnen"],
    "colors": ["Blue", "Teal", "Skin Tone"],
    "actors": ["Joaquin Phoenix"],
    "shot_time": ["Night"],
    "time_period": ["Contemporary"],
    "frame_size": ["Close Up"],
    "shot_type": ["POV"],
    "composition": ["Centered"],
    "lens_size": ["Medium"],
    "lighting": ["Low Key"],
    "lighting_type": ["Practical"],
    "interior_exterior": ["Interior"],
    "number_of_people": ["1"],
    "gender": ["Male"],
    "age": ["Adult"],
    "ethnicity": []
  },

  "capture_history": [
    {
      "run_id": "20260410_001",
      "browse_url": "https://shotdeck.com/browse/stills",
      "search_term": "",
      "sort_by": "Random",
      "active_filters": {
        "genre": [],
        "time_period": [],
        "colors": []
      },
      "seen_at": "2026-04-10T12:05:20Z"
    }
  ],

  "raw": {
    "modal_text": "原始弹框文本内容...",
    "modal_html_path": null
  }
}
```

### 8.2 字段分层说明

#### A. 基础标识字段

- `shot_id`
- `title_id`
- `movie_name`
- `release_year`
- `sequence_in_title`

用于标识该图片属于哪部电影、在电影目录中的顺序是什么。

#### B. 文件与来源字段

- `detail_url`
- `image_url`
- `local_image_path`
- `file_sha256`
- `image_width`
- `image_height`
- `downloaded_at`

用于定位本地文件、记录下载来源、做完整性与去重校验。

#### C. 图片真实属性字段 `fields`

`fields` 中保存的是该图片本身的结构化标签，例如：

- `tags`
- `genre`
- `director`
- `editor`
- `colors`
- `actors`
- `shot_time`
- `time_period`
- `frame_size`
- `shot_type`
- `composition`
- `lens_size`
- `lighting`
- `lighting_type`
- `interior_exterior`
- `number_of_people`
- `gender`
- `age`
- `ethnicity`

这些字段用于描述“这张图本身是什么”。

#### D. 采集上下文字段 `capture_history`

`capture_history` 保存的是“这张图是在什么条件下被你抓到的”，包括：

- 来自哪次运行
- 来自哪个浏览页
- 当时的搜索词
- 当前排序方式
- 当前激活的筛选条件
- 被发现时间

这部分信息不等于图片真实标签，不能与 `fields` 混用。

#### E. 原始字段 `raw`

保存原始弹框文本或原始 HTML 信息，方便后续：

- 回溯解析错误
- 补充新字段
- 修正提取规则

建议至少保留：

- `modal_text`
- `modal_html_path`（如后期实现原始 HTML 落盘）

---

## 9. `index.csv` 列设计（电影级索引）

每部电影目录下的 `index.csv` 建议包含以下列：

```text
sequence_in_title
shot_id
movie_name
release_year
image_file
detail_url
tags
genre
director
editor
colors
actors
shot_time
time_period
frame_size
shot_type
composition
lens_size
lighting
lighting_type
interior_exterior
number_of_people
gender
age
ethnicity
file_sha256
image_width
image_height
downloaded_at
last_run_id
```

### 9.1 数组字段序列化规则

CSV 中的数组字段统一使用竖线分隔：

```text
值1 | 值2 | 值3
```

例如：

```text
Drama | Romance
Blue | Teal | Skin Tone
Joaquin Phoenix | Scarlett Johansson
```

这样便于人工阅读，也方便后续拆分。

---

## 10. `manifest.csv` 列设计（全局总索引）

全库级索引文件位置：

```text
shotdeck_archive/_manifest/manifest.csv
```

建议包含以下列：

```text
title_id
movie_name
release_year
folder_name
sequence_in_title
shot_id
relative_image_path
relative_metadata_path
detail_url
tags
genre
director
editor
colors
actors
shot_time
time_period
frame_size
shot_type
composition
lens_size
lighting
lighting_type
interior_exterior
number_of_people
gender
age
ethnicity
file_sha256
image_width
image_height
downloaded_at
first_seen_run_id
last_seen_run_id
```

### 10.1 用途

该文件用于跨电影维度检索与统计，例如：

- 搜索某个导演的全部截图
- 搜索某种颜色风格的全部截图
- 搜索某个演员的全部截图
- 统计某类构图或镜头类型数量

---

## 11. 运行记录设计（`runs/*.json`）

每执行一次采集任务，都写入一个独立的运行记录文件。

### 11.1 文件位置

```text
shotdeck_archive/_manifest/runs/{run_id}.json
```

### 11.2 示例

```json
{
  "run_id": "20260410_001",
  "started_at": "2026-04-10T12:00:00Z",
  "ended_at": "2026-04-10T12:30:00Z",
  "browse_url": "https://shotdeck.com/browse/stills",
  "search_term": "",
  "sort_by": "Random",
  "active_filters": {
    "genre": [],
    "release_year": [],
    "time_period": [],
    "colors": [],
    "shot_type": []
  },
  "titles_touched": 8,
  "shots_saved": 152,
  "shots_skipped_as_duplicate": 21,
  "errors": 3
}
```

### 11.3 用途

- 记录每次任务的采集范围
- 记录实际采集数量与异常数量
- 便于问题排查与重复任务管理
- 为后续断点续跑提供上下文依据

---

## 12. 错误日志设计

建议使用：

```text
shotdeck_archive/_manifest/errors.jsonl
```

每行一条 JSON 日志，记录失败样本。例如：

```json
{"run_id":"20260410_001","shot_id":"shot_xxx","stage":"download_image","error":"timeout","time":"2026-04-10T12:09:00Z"}
```

### 12.1 建议记录的失败阶段

- 打开列表页失败
- 点击弹框失败
- 提取字段失败
- 图片下载失败
- 文件写入失败
- 哈希计算失败
- CSV 更新失败

---

## 13. 去重策略

去重必须优先设计，否则后续会出现大量重复图片与重复元数据。

### 13.1 主去重键

优先使用：

```text
shot_id
```

### 13.2 次去重键

若无法稳定获取 `shot_id`，则退化使用：

```text
detail_url
```

### 13.3 最终校验键

辅助使用：

```text
file_sha256
```

### 13.4 实际去重规则

1. 若 `shot_id` 已存在，则不重复下载图片。
2. 若图片已存在但本次抓到的字段更完整，则更新对应 JSON。
3. 若同一张图在多个筛选条件下出现，只保留一份图片文件。
4. 新的筛选上下文写入 `capture_history`，不重复落盘图片。
5. 若 `shot_id` 缺失，则使用 `detail_url` 与 `sha256` 联合判断重复。

---

## 14. 分类策略

### 14.1 一级分类：按电影分目录

这是本方案中面向人工浏览的主视图。  
用户在本地文件系统中可直接按电影查看对应截图集合。

### 14.2 二级分类：依赖元数据索引

由于同一张图通常同时具备多个属性，因此不建议仅靠目录结构做复杂分类。  
更合理的做法是依赖以下元数据字段进行检索：

- genre
- director
- editor
- colors
- actors
- shot_time
- time_period
- frame_size
- shot_type
- composition
- lighting
- lighting_type

### 14.3 设计结论

- **文件夹负责“按电影看”**
- **索引负责“按属性查”**

这两层结合，既方便人工浏览，也支持后续自动筛选和再导出。

---

## 15. 三层标签模型

为避免概念混淆，建议后续实现中将标签区分为三层：

### 15.1 A. 采集上下文标签

表示“你是怎么找到这张图的”，例如：

- 当前 browse URL
- 当前 search term
- 当前 sort mode
- 当前 filter 条件

这些信息保存在 `capture_history` 中。

### 15.2 B. 图片自身标签

表示“这张图本身具有什么属性”，例如：

- tags
- genre
- director
- colors
- actors
- shot_time
- composition
- lighting

这些信息保存在 `fields` 中。

### 15.3 C. 本地工作流标签

表示用户后续在本地追加的标签，例如：

- favorite
- training_set
- needs_review
- poster_like
- reference_ok

该部分不是 V1 强制字段，但设计上应预留扩展空间。

---

## 16. 为什么不只保存图片

如果仅保存图片文件，而不保存以下信息：

- 电影归属
- 弹框字段
- 筛选上下文
- 去重标识
- 全局索引

那么后续会出现以下问题：

1. 图片只能人工一张张看。
2. 无法快速筛选导演、演员、颜色、构图等信息。
3. 无法判断图片是否重复。
4. 无法追溯这张图来自哪个筛选结果集。
5. 后期整理成本极高。

因此，V1 的目标不是“下载图片”，而是“建立本地可检索图片数据库”。

---

## 17. 浏览友好增强项

以下内容不是落盘必需，但强烈建议纳入实现：

### 17.1 `contact_sheet.jpg`

将电影目录内全部图片拼为一张缩略总览图。  
适合快速浏览电影整体视觉风格。

### 17.2 `index.html`

在电影目录内生成本地静态预览页，展示：

- 缩略图
- 图片文件名
- tags
- actors
- colors
- shot type
- detail_url

这样后续不打开 JSON 也能快速检索与查看。

---

## 18. V1 字段策略

### 18.1 统一原则

1. 页面上能抓到的字段，尽量都抓。
2. 抓不到的字段使用空数组 `[]` 或 `null`，不要整条丢弃。
3. 不因某一个字段缺失而放弃保存整张图。
4. 原始弹框文本尽量保留，方便未来补解析。
5. 新增字段应采用追加方式，避免修改旧字段名。

### 18.2 兼容策略

- JSON 适合扩展字段。
- CSV 适合人工查看和简单统计。
- HTML 适合人工浏览。
- 图片文件负责承载原始视觉内容。

四者各司其职。

---

## 19. 当前冻结的 V1 规范

### 19.1 主目录

```text
按电影分目录
```

### 19.2 目录名

```text
电影名 (年份) [title_id]
```

### 19.3 单张图命名

```text
images/000001__shot_xxx.jpg
metadata/000001__shot_xxx.json
```

### 19.4 电影级文件

```text
title.json
index.csv
contact_sheet.jpg
index.html
```

### 19.5 全局级文件

```text
_manifest/manifest.csv
_manifest/runs/*.json
_manifest/errors.jsonl
```

### 19.6 去重优先级

```text
shot_id > detail_url > sha256
```

---

## 20. 后续实现阶段建议

在本 V1 文档冻结后，后续开发阶段可继续拆分为以下专题：

1. 页面遍历策略设计
2. 弹框解析策略设计
3. 图片下载策略设计
4. 断点续跑策略设计
5. 失败重试策略设计
6. 索引更新策略设计
7. contact sheet 生成策略设计
8. 本地 HTML 浏览页生成策略设计

---

## 21. 最终结论

本方案不采用“仅下载一堆图片、后期再人工分类”的思路，  
而是采用“**按电影组织目录 + 为每张图保存完整元数据 + 建立全局索引**”的结构化归档方式。

该设计兼顾了以下三个目标：

- **人工浏览方便**：按电影目录一目了然。
- **程序检索方便**：索引可按任意字段筛选。
- **后续扩展方便**：字段、导出方式、浏览方式都可继续增强。

该文档可作为后续采集程序实现的统一数据落盘基线。
