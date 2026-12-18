# 学习性三角洲转模CS2

**所有内容仅供学习参考。** 以白钻 M7 适配 CS2 的 M4A4 槽位为例，从已获授权的模型、动画、贴图、音频或明文素材包开始，讲解如何让枪械动作和特效跟随武器，在本地离线场景验证第一、第三人称表现。

这个分支提供一份可安装的 Codex 技能、制作手册和三个离线工具。制作时自备可使用的素材和工具链。示例数字均对应 M7 工程的特定构建。仓库仅收录技术说明和辅助代码。

## 按任务阅读

| 想完成的工作 | 入口 | 做完能得到什么 |
| --- | --- | --- |
| 交给 Codex 执行或排查 | [技能入口](delta-force-to-cs2/SKILL.md) | 按当前工程状态选择操作与验收步骤 |
| 从明文素材包开始 | [素材准备、装配与 UE4 校对](delta-force-to-cs2/references/workflow.md) | 可追溯的装配表、统一坐标、挂点和动作对照场景 |
| 处理握持、旋转、钻石、侧屏、命中和声音 | [M7 动作与表现](delta-force-to-cs2/references/m7.md) | 动作映射表、事件时间轴、材质和音频检查项 |
| 调整 Source 2 工程并生成发布包 | [编译、打包和离线部署](delta-force-to-cs2/references/build.md) | 编译顺序、入口与依赖、VPK、松散 ZIP 和回滚方法 |
| 查找异常或复核交付 | [验收与案例记录](delta-force-to-cs2/references/qa.md) | 故障排查表、实测矩阵和已验证的参考数据 |

## 先做一个练习

在仓库根目录打开 PowerShell 7，按本机 UE4 安装位置设置工具路径。练习会在新的临时目录写一个文本文件，创建明文 PAK，列出内容、测试完整性、解包并比较 SHA-256。看到 `PASS` 后可打开输出目录检查两份文本。

```powershell
$pak = 'C:\Program Files\Epic Games\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe'
.\delta-force-to-cs2\scripts\pak_lab.ps1 -UnrealPak $pak
```

已有独立的 Source 2 暂存目录时，可用 Python 3.11 及以上版本打包并逐个比较文件。示例中的 `stage` 直接包含 `materials`、`weapons` 等子目录。工具会自动添加一层 `csgo/`。选择只含预期交付资源的目录。

```powershell
python .\delta-force-to-cs2\scripts\loose.py pack .\stage .\study.zip
python .\delta-force-to-cs2\scripts\loose.py verify .\study.zip --folder .\stage
```

[PAK 练习脚本](delta-force-to-cs2/scripts/pak_lab.ps1) · [松散文件工具](delta-force-to-cs2/scripts/loose.py) · [M7 工程核验脚本](delta-force-to-cs2/scripts/audit_m7.py)

## 安装技能

把整个 `delta-force-to-cs2` 目录复制到 Codex 技能目录。以下命令使用 Windows 默认位置，已有同名安装时会停止。打开新会话后即可调用。

```powershell
$skills = Join-Path $env:USERPROFILE '.codex\skills'
$dest = Join-Path $skills 'delta-force-to-cs2'
if (Test-Path -LiteralPath $dest) { throw '已存在同名技能，请先比较版本' }
New-Item -ItemType Directory -Force -Path $skills | Out-Null
Copy-Item -LiteralPath '.\delta-force-to-cs2' -Destination $dest -Recurse
```

> 用 $delta-force-to-cs2 核对我提供的 M7 工程。目标是 M4A4，只用极品满弹检视。先查第三人称切枪和换弹后的回握，再检查枪口、白钻和侧屏，给出文件证据及待实测项。

## 如何理解案例结果

当前案例的 340 项武器资源和 504 项加载器快照用途不同。前者便于隔离复测，后者含角色和额外版本。文件比对已经确认 340 项逐一相同。侧屏的部分显隐时刻来自参考录像，玻璃透光使用 Source 2 的实现。角色手指接触和实机亮度需要在相同构建下观察。详见[证据与局限](delta-force-to-cs2/references/qa.md)。

游戏进程中的密钥属于运行时机密。本流程只处理可直接读取的授权素材。项目如需受保护的资源，请由权利方通过编辑器、开发工具或授权导出渠道提供可读版本。
