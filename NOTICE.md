# 数据来源与授权说明

五杀乐队专项数据改编自 [AramHex 海克斯大乱斗统计数据（czgreat/aramhex-data）](https://github.com/czgreat/aramhex-data)，按 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) 授权，使用和转载须署名，仅限非商业用途。采集器筛选上述四种强化，将 `win_rate`、`games`、`low_sample` 压缩为数组，并保留来源、授权、地区、补丁、上游序号和时间。

全分段英雄、单卡、轮次、组合、召唤师技能、出门装、出装与加点统计均来自 [ARAMKit](https://aramkit.cn/zh-CN)。采集器按版本清单中的 `resourcePath` 读取 `zh-CN/resources/` 下的 `champions.json`、`augments.json` 和 `items.json`，并在本地生成英雄中文名称和称号的拼音首字母。召唤师技能中文名按[腾讯技能目录](https://game.gtimg.cn/images/lol/act/img/js/summonerskillList/summonerskill_list.js)整理并内置，采集时无需访问腾讯接口。[ARAMKit 使用条款](https://aramkit.cn/zh-CN/terms)
