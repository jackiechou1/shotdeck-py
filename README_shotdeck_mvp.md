# ShotDeck Playwright MVP

这版脚本按 `shotdeck_global_design_v1.md` 的落盘规范实现了一个可运行的 MVP：

- 按电影目录归档图片与元数据
- 生成单片 `title.json`、`index.csv`
- 生成全局 `_manifest/manifest.csv`
- 记录 `_manifest/runs/*.json` 和 `_manifest/errors.jsonl`
- 按 `shot_id > detail_url > sha256` 去重
- 为重复命中的截图追加 `capture_history`
- 可选生成 `contact_sheet.jpg` 与 `index.html`

## 依赖

- Python 3.10+
- `playwright`
- `Pillow`
- 已安装对应 Playwright 浏览器内核

## 典型运行方式

首次建议使用持久化用户目录并手动登录：

```bash
python shotdeck_mvp.py ^
  --browse-url "https://shotdeck.com/browse/stills" ^
  --archive-root "shotdeck_archive" ^
  --user-data-dir ".shotdeck_profile" ^
  --manual-login ^
  --limit 50 ^
  --search-term "" ^
  --sort-by "Random"
```

如果站点 DOM 和默认选择器不完全匹配，复制一份示例选择器文件并微调：

```bash
python shotdeck_mvp.py ^
  --browse-url "https://shotdeck.com/browse/stills" ^
  --user-data-dir ".shotdeck_profile" ^
  --selectors-config ".\\shotdeck_selectors.example.json"
```

## 输出结构

```text
shotdeck_archive/
  _manifest/
    manifest.csv
    errors.jsonl
    runs/
      20260411_001.json
  Movie Name (2024) [title_1234]/
    title.json
    index.csv
    contact_sheet.jpg
    index.html
    images/
    metadata/
```

## 设计取舍

- ShotDeck 登录态和已登录后的 DOM 都是时变的，所以脚本把关键选择器抽成了 JSON 配置。
- 默认策略优先尝试直接打开 shot 详情页；拿不到详情链接时退回“点击卡片打开弹层”。
- 只要能抓到部分字段，就仍然落盘，不因为单个字段缺失丢整条数据。
- 每次运行结束后会重建电影级索引和全局清单，优先保证结果一致性。

## 当前 MVP 限制

- 这版没有内置账号密码登录流程，推荐使用 `--manual-login` + `--user-data-dir`。
- `source_title_url`、`media_type` 目前只有在页面显式可提取时才会完整，拿不到时会保留为空或 `Unknown`。
- 如果 ShotDeck 改版较大，你需要更新 `shotdeck_selectors.example.json` 中的选择器。
- 这版主要覆盖“采集和落盘基线”；更细的重试、断点恢复和原始 HTML 落盘可以作为下一阶段继续补。
