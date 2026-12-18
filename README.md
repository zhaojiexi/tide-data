# 海克斯大乱斗统计数据

客户端从 `main` 分支的 `data/manifest.json` 获取游戏版本、统计日期、批次和 SHA-256，再读取同目录的 `stats.json`。单卡按综合、第 1 至 4 轮排列，`null` 表示该轮缺少记录。组合只收录上游公布的配对。所有胜率均为 0 至 1 之间的小数。

## GitHub 自动更新

公开仓库为 [zhaojiexi/tide-data](https://github.com/zhaojiexi/tide-data)，默认分支为 `main`。客户端可以匿名读取[更新清单](https://raw.githubusercontent.com/zhaojiexi/tide-data/main/data/manifest.json)和[统计数据](https://raw.githubusercontent.com/zhaojiexi/tide-data/main/data/stats.json)。

首次将 `.github/workflows/sync.yml` 推送到 `main` 或之后修改该文件时，GitHub Actions 会执行一次同步。定时计划为北京时间每天 00:17、04:17、08:17、12:17、16:17 和 20:17，实际启动时间可能延后。要立即检查，请在 [Sync Tide statistics](https://github.com/zhaojiexi/tide-data/actions/workflows/sync.yml) 页面点击 **Run workflow**，选择 `main` 并运行。

任务使用 GitHub 提供的临时 `GITHUB_TOKEN`，仅申请 `contents: write`，仓库需启用 Actions 并允许工作流向 `main` 推送。每次仅提交有变化的两个数据文件，数据提交不会再次触发同步。若分支在采集期间更新导致推送冲突，重新运行即可。[GitHub 权限说明](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions)

## 本地维护

安装 Python 3.10 或更高版本后双击 `refresh.cmd`，也可在仓库根目录运行 `python scripts/collect.py`。脚本使用标准库，按批次缓存到 `.cache/`。成功后将两个数据文件一起提交到 `main`。已有同版本 AramHex 公开资料时，可附加 `--public-dir 路径` 指向含有 `latest.json` 的资料目录。

两个上游需处于同一游戏版本。读取失败、批次倒退或校验失败时，流水线会停止发布，客户端可以继续使用上一批数据。每四小时检查一次意味着实际数据日期仍取决于上游的发布进度。

## 数据来源

- 全分段英雄、单卡、轮次、组合、出装与加点统计来自 [ARAMKit](https://aramkit.cn/zh-CN)，经筛选和格式转换。[使用条款](https://aramkit.cn/zh-CN/terms)
- 中文名称、稀有度和装备元数据取自 [czgreat/aramhex-data](https://github.com/czgreat/aramhex-data)，经精简与合并，按 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans) 署名并限非商业使用。
- 英雄检索关键词和部分海克斯名称来自腾讯公开的 [英雄资料](https://game.gtimg.cn/images/lol/act/img/js/heroList/hero_list.js) 与 [海克斯资料](https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json)。
