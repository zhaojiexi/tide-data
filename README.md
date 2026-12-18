# 海克斯大乱斗统计数据

潮汐海斗自 0.1.7 起优先从腾讯云 COS 检查更新，失败时可回退到 GitHub。仓库的 `data/manifest.json` 记录游戏版本、统计日期、批次和 `stats.json` 的 SHA-256。[客户端仓库的 COS 同步任务](https://github.com/zhaojiexi/tide-client/actions/workflows/cos.yml) 每小时第 47 分钟检查一次，核对数据后按需发布到腾讯云。

## 统计口径

胜率和出场率均为 0 至 1 之间的小数。单卡按综合、第 1 至 4 轮排列，`null` 表示该轮缺少记录。组合只收录上游公布的配对。

采集修订号 03 新增「命运之武器」首件装备统计。每位英雄的 `destinyItems` 包含零条或多条 `[装备 ID, 胜率, 场次]`，装备名称见顶层 `items`。采集器读取 ARAMKit 英雄详情中的 `items.unfiltered.slots["1"]`，只收录 `augmentSpecific` 中 `id=3081` 且 `slot=1` 的记录，按上游顺序保留全部结果。场次和胜率取自该符文的专项记录，不混入普通装备或三件套路线统计。上游仅公布部分组合，缺少记录的英雄保留空列表。

采集修订号 02 新增两项英雄统计。

- `spells` 的每条记录为 `[[技能 ID, 技能 ID], 胜率, 场次, 出场率]`。技能中文名见顶层 `spellNames`。
- `starters` 的每条记录为 `[[装备 ID, …], 胜率, 场次]`，保留重复购买的装备。采集器对比各流派三件套路线的场次，只取场次最多的那条路线下的出门装统计。这些胜率只代表走该路线的对局。

单个英雄缺少某项时保留空列表。如果整批缺少上述任意一项，出现无法识别的技能或装备 ID，或同一英雄出现重复的命运之武器首件记录，任务会在发布前停止，保留原有数据。

## GitHub 自动更新

公开仓库为 [zhaojiexi/tide-data](https://github.com/zhaojiexi/tide-data)，默认分支为 `main`。客户端可以匿名读取[更新清单](https://raw.githubusercontent.com/zhaojiexi/tide-data/main/data/manifest.json)和[统计数据](https://raw.githubusercontent.com/zhaojiexi/tide-data/main/data/stats.json)。

将 `.github/workflows/sync.yml`、`scripts/collect.py` 或 `tests/test_collect.py` 的变更推送到 `main` 时，GitHub Actions 会先运行离线测试，再执行一次同步。定时计划为北京时间每天 00:17、04:17、08:17、12:17、16:17 和 20:17，实际启动时间可能延后。要立即检查，请在 [Sync Tide statistics](https://github.com/zhaojiexi/tide-data/actions/workflows/sync.yml) 页面点击 **Run workflow**，选择 `main` 并运行。

任务使用 GitHub 提供的临时 `GITHUB_TOKEN`，仅申请 `contents: write`，仓库需启用 Actions 并允许工作流向 `main` 推送。每次仅提交有变化的两个数据文件，数据提交不会再次触发同步。若分支在采集期间更新导致推送冲突，重新运行即可。[GitHub 权限说明](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions)

## 本地维护

安装 Python 3.10 或更高版本后双击 `refresh.cmd`，也可在仓库根目录运行 `python scripts/collect.py`。脚本使用标准库，按批次缓存到 `.cache/`。成功后将两个数据文件一起提交到 `main`。

脚本先检查 [ARAMKit 版本清单](https://data.aramkit.cn/data/versions.json)。统计批次、中文资源批次和采集修订号都相同且本地文件通过校验时，直接结束。遇到新批次后，按该版本的中文英雄目录低并发读取详情。读取失败、批次倒退或校验失败时，流水线停止发布，客户端可以继续使用上一批数据。

客户端兼容字段 `publicDate` 与 ARAMKit 的统计日相同。`publicSeq` 由八位统计日期和两位采集修订号组成。若修改了输出内容并希望同一上游批次重新生成，请递增 `scripts/collect.py` 中的 `COLLECTOR_REVISION`。资源批次记录在 `resourceRevision` 中。

## 数据来源

全分段英雄、单卡、轮次、组合、召唤师技能、出门装、出装与加点统计均来自 [ARAMKit](https://aramkit.cn/zh-CN)。采集器按版本清单中的 `resourcePath` 读取 `zh-CN/resources/` 下的 `champions.json`、`augments.json` 和 `items.json`，并在本地生成英雄中文名称和称号的拼音首字母。召唤师技能中文名按[腾讯技能目录](https://game.gtimg.cn/images/lol/act/img/js/summonerskillList/summonerskill_list.js)整理并内置，采集时无需访问腾讯接口。[ARAMKit 使用条款](https://aramkit.cn/zh-CN/terms)
