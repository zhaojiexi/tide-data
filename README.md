# 海克斯大乱斗统计数据

客户端从 `main` 分支的 `data/manifest.json` 获取游戏版本、统计日期、批次和 SHA-256，再读取同目录的 `stats.json`。单卡按综合、第 1 至 4 轮排列，`null` 表示该轮缺少记录。组合只收录上游公布的配对。所有胜率均为 0 至 1 之间的小数。

## 在极狐 GitLab 启用更新

1. 将本目录内容放进项目根目录，默认分支设为 `main`。供客户端匿名读取时，将项目和仓库设为公开。可使用浏览器无痕窗口检查 `https://jihulab.com/命名空间/项目名/-/raw/main/data/manifest.json` 是否直接显示 JSON。
2. 确保项目有能运行 `python:3.12` 容器的 Runner。在「设置 → CI/CD → 作业令牌权限 → 其他权限」启用「允许向仓库发出 Git 推送请求」（Allow Git push requests to the repository）。计划所有者与手动运行人需要向 `main` 推送的权限，受保护分支也要允许相应角色推送。[作业令牌设置](https://docs.gitlab.com/ci/jobs/ci_job_token/#allow-git-push-requests-to-your-project-repository)
3. 在「构建 → 流水线计划」创建计划，选择 `main`、时区 `Asia/Shanghai` 和表达式 `17 */4 * * *`。每天从北京时间 00:17 开始，每四小时检查一次。[定时流水线](https://docs.gitlab.cn/docs/jh/ci/pipelines/schedules/)

需要立即检查时，在「构建 → 流水线 → 新建流水线」选择 `main` 并运行。只有手动和定时流水线会执行采集。任务串行运行，使用 GitLab 自动签发的 `CI_JOB_TOKEN` 写回本项目。没有数据变化时跳过提交。分支在采集期间更新导致推送冲突时，从最新的 `main` 重新运行。

## 本地维护

安装 Python 3.10 或更高版本后双击 `refresh.cmd`，也可在仓库根目录运行 `python scripts/collect.py`。脚本使用标准库，按批次缓存到 `.cache/`。成功后将两个数据文件一起提交到 `main`。已有同版本 AramHex 公开资料时，可附加 `--public-dir 路径` 指向含有 `latest.json` 的资料目录。

两个上游需处于同一游戏版本。读取失败、批次倒退或校验失败时，流水线会停止发布，客户端可以继续使用上一批数据。每四小时检查一次意味着实际数据日期仍取决于上游的发布进度。

## 数据来源

- 全分段英雄、单卡、轮次、组合、出装与加点统计来自 [ARAMKit](https://aramkit.cn/zh-CN)，经筛选和格式转换。[使用条款](https://aramkit.cn/zh-CN/terms)
- 中文名称、稀有度和装备元数据取自 [czgreat/aramhex-data](https://github.com/czgreat/aramhex-data)，经精简与合并，按 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.zh-hans) 署名并限非商业使用。
- 英雄检索关键词和部分海克斯名称来自腾讯公开的 [英雄资料](https://game.gtimg.cn/images/lol/act/img/js/heroList/hero_list.js) 与 [海克斯资料](https://game.gtimg.cn/images/lol/act/img/js/kiwi/kiwi_augments.json)。
