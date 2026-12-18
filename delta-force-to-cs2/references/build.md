# 从装配记录到 Source 2 发布包

[制作流程](workflow.md) · [动作与表现](m7.md) · [验收](qa.md)

所有内容仅供学习参考。先选择目标版本和测试范围，准备独立的 `content/csgo_addons/<工程名>` 与 `game/csgo_addons/<工程名>`。保留原工程备份、上一个可用包、安装清单及本次更改前的用户设置。

## 1. 选择入口

| 你已有的材料 | 从何处继续 |
| --- | --- |
| 授权原始素材 | 按[素材准备](workflow.md)建立装配表、动作索引与 UE4 对照，再用目标工具导入、编译 |
| 同结构 M7 原制作工程和工具 | 按下表确认依赖与目标，先在工程副本重建受影响阶段 |
| 自建单文件 VPK | 用 Source 2 Viewer 列目录、验证并展开到新目录，按第 4 节复核 |
| 独立 ZIP 或加载器全量快照 | 用 `loose.py verify` 做文件比对。实际装载仍需核对模型、动画和事件所走的路径 |

技能的 Python 工具使用 3.11 及以上标准库。案例制作工程另用 NumPy、Pillow、Blender、UE4.27.2、CS2 Workshop Tools 的 Resource Compiler、ModelDoc、粒子编辑器，以及 Source 2 Viewer CLI 21.2。检查本地版本的 `--help`，尤其是动画模板、图节点布局和 VPK 参数。

## 2. 构建依赖和顺序

表中 `tools/` 下的名称只用来定位原制作工程里的实现。它们读取该工程的 JSON、素材、同版目标参考和部分本地安装路径。GitHub 技能直接提供的是 `scripts/` 中的三个离线工具。没有原制作工程时，按“工作与核验”列在自有项目完成对应步骤。

| 顺序 | 案例的本地入口 | 工作与核验 |
| --- | --- | --- |
| 1 | `assemble.py`、`part_rig.py` | 读取装配表及源 GLB，输出 `fp.dmx`、`world.dmx`、`magazine.dmx`、部件布局和扩展骨架。检查扳机、镜心和枪口 |
| 2 | `body_idle.py`、`modeldoc.py` | 写待机序列，建立单主体 VMDL、弹匣模型、挂点和材质引用。用 ModelDoc 切换组别核查网格 |
| 3 | `materials_bake.py`、`white_diamond.py`、`rotor_mesh.py`、`weapon_displays.py` | 烘焙分区 PBR、透明窗、发光和弹数显示，按用途输出 VMAT 和位图。校对编译后的参数和遮罩 |
| 4 | `particles.py`、`shot_audio.py` | 转换发射层并生成 `fx-converted.json`，混合开火音。单独备好检视 WAV。记录各素材的采样率及来源 |
| 5 | `ue4_scene_data.py`、`ue4_material_inputs.py` | 生成 `M7Review.glb`、`review.json`、`look.json`。部件动作与渲染层都要能追到输入 |
| 6 | `ue4_fbx.py`、`ue4_import.py`、`ue4_look.py`、`ue4_effects.py` | 通过 Blender 后台导出 FBX，UE4 编辑器导入骨架、动画、材质与通知。核对 `ue-import.json`、`ue-materials.json`、`ue-effects.json` |
| 7 | `motion.py`、`review_pose.py`、`arm_retarget.py` | 从对照场景按秒采样，重定向手臂和指骨，生成 DMX 和 `retarget.json`。保留静态轨和原动作长度 |
| 8 | `weapon_events.py` 的准备阶段 | 生成枪口、抛壳、曳光和事件索引，写入项目副本的武器数据、物品定义、音频事件库。编译前确认 M4A4 条目唯一 |
| 9 | `compile-project.ps1`、`encode_ag2.py` | 编译可创作资源，并在目标骨架上编码 NM 片段。主轨与武器次级轨都要解码回读。核对 `ag2-readback.json` |
| 10 | `patch_compiled_graphs.py`、`m7_route.py` 的武器与检视图生成逻辑、`weapon_events.py --bind` | 将事件索引中的资源引用绑定到已生成片段。确认完成事件、可打断出口、单检视选择器和实际使用的武器图 |
| 11 | `weaponmodels_pack.py`、`world_clips.py`、`world_grip.py` | 按武器变体选用完整网格，补足世界武器轨、校准双手。回读模型、动作、特效、引用和依赖后生成 VPK 和 `package.json` |
| 12 | `install_weaponmodels.py`、`launch-weaponmodels-room.ps1` | 用户要求本地测试时核对安装清单和挂载版本，在隔离无人房按[验收表](qa.md)复测 |

### 两处容易遗漏的前置条件

- **初次生成动作索引**。本工程 `ue4_scene_data.py` 先读 `retarget.json` 的 `source` 和 `target`，`motion.py` 又从 `M7Review.glb` 取姿势。已有工程保留匹配的索引。新建工程先按动作映射生成来源与目标对照，再建预览场景，最后写含时长和采样数的完整索引。不要在清空构建资料后直接运行最后一步。
- **资源 ID 和编译先后**。本工程生成图和事件时依赖 `maps/m7_skeleton_dependencies.vrman_c` 和 `maps/m7_event_dependencies.vpcf_c`，需要在测试 addon 的编译输出中取到它们。它们是构建时索引。`compile-project.ps1` 最终复制时会跳过 `maps` 和 `animation`，动作编码与事件绑定应核对各自真正的输出位置。重新编码会覆盖旧片段，之后重做事件绑定。

可在项目副本中把 `M7_REVIEW_ROOT` 指到该副本。Blender 脚本使用独立后台进程，UE4 Python 脚本在启用 Python Editor Script Plugin 和 Editor Scripting Utilities 的对照工程运行。`ue4_review_scene.py` 结束时保存对照关卡并退出编辑器，使用单独的编辑器实例。取样点包括 0 和 0.37 秒持枪、9.6 和 14.4 秒检视、1.3 秒换弹，使用亮暗两组光源。

## 3. Source 2 的资源、模型和动画入口

在 Workshop Tools 中创建专用 addon，在 Asset Browser 中编译贴图、材质、声音、粒子和模型。将 DMX 或 FBX 作为源网格，检查 ModelDoc 的参考姿势、渲染网格、材质槽、动画和挂点。Resource Compiler 的单目标示例使用 PowerShell 7，路径替换为自己的安装与工程名。

```powershell
$cs2 = 'D:\SteamLibrary\steamapps\common\Counter-Strike Global Offensive'
$addon = 'study_weapon'
$rc = Join-Path $cs2 'game\bin\win64\resourcecompiler.exe'
$content = Join-Path $cs2 "content\csgo_addons\$addon"
$game = Join-Path $cs2 'game\csgo'
$model = Join-Path $content 'weapons\models\study\body.vmdl'
& $rc -game $game -addon $addon -nop4 -i $model
if ($LASTEXITCODE -ne 0) { throw '检查编译错误与引用路径' }
Get-Item -LiteralPath (Join-Path $cs2 "game\csgo_addons\$addon\weapons\models\study\body.vmdl_c")
```

源 VMDL、VMAT、VTEX、VPCF、VSNDEvts 分别核对其 `_c` 资源，音频 WAV 核对对应 `.vsnd_c`。明确区分编译器生成的内容和动画工具单独生成的 `.vnmskel_c`、`.vnmclip_c`、`.vnmgraph_c`。读取编译日志后，重新打开目标文件检查实际字节与引用。

### M4A4 的三条模型路径

| 作用 | 本例逻辑资源名 | 入口 |
| --- | --- | --- |
| 加载器主体和 AG2 覆盖 | `weapons/models/m7white/m7_white_body.vmdl` | WeaponModels 的 `weapons["16"]` 及 `m_szWorldModelAg2Override` |
| 玩家模型 | `weapons/models/m4a4/weapon_rif_m4a4.vmdl` | `model_player` |
| 世界模型 | `weapons/models/m4a4/m7_white_world.vmdl` | `model_world` 与 `m_szWorldModel` |
| 独立弹匣 | `weapons/models/m4a4/weapon_rif_m4a4_mag.vmdl` | 弹匣子资源 |

中间低精度世界网格只有 37,056 个三角形。此版本交付时三条主体路径共享完整网格，每条一个内嵌 `MDAT`，79,145 个三角形和 20 个挂点。比对 `MDAT/MVTX/MIDX/ANIM/RERL`，允许资源自身名称不同。HD、Legacy 和第三个选择位在这份模板里都可能被选中，因此完整网格的组掩码为 `[7]`，默认组掩码为 1。逐位验证恰好选到一个主体。其他模型按其组定义计算。

模型引用、武器数据和片段次级骨架统一为 `animation/skeletons/weapons/m4a4.vnmskel`。只替换该槽位的 `viewmodel_gun` 和 `viewmodel_inspects` 变体。原工程有早期角色驱动和地图驱动的实验入口，最终发布使用武器变体。将新增资源的逻辑路径、外部引用表和依赖清单同时核对，以最终暂存目录为准。

## 4. 打包、展开与逐文件核验

将自建资源的实际依赖复制到一个全新的 `stage` 目录。它的顶层是 `animation/`、`materials/` 等。检查运行时加载的文件、由字符串引用的音频和配置，自建的外部引用要能找到对应编译文件。独立武器包排除角色、地图、旧发光副本和无关工具。加载器快照单独建目录。

以下命令在技能目录执行。将 `$vrf` 指向自己安装的 CLI。输出目录采用本次专用路径，便于重复测试。

```powershell
$vrf = 'D:\Tools\Source2Viewer-CLI.exe'
$stage = (Resolve-Path -LiteralPath '.\stage').ProviderPath
$run = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ('s2-study-' + [guid]::NewGuid().ToString('N')))
$vpk = Join-Path $run.FullName 'study.vpk'
$readback = Join-Path $run.FullName 'readback'
$zip = Join-Path $run.FullName 'study.zip'
& $vrf -i $stage --vpk_create $vpk --quiet
if ($LASTEXITCODE -ne 0) { throw 'VPK 打包失败' }
& $vrf -i $vpk --vpk_verify
if ($LASTEXITCODE -ne 0) { throw 'VPK 校验失败' }
& $vrf -i $vpk --vpk_list
& $vrf -i $vpk -o $readback --quiet
if ($LASTEXITCODE -ne 0) { throw 'VPK 展开失败' }
python .\scripts\loose.py pack $stage $zip
if ($LASTEXITCODE -ne 0) { throw 'ZIP 创建失败' }
python .\scripts\loose.py verify $zip --folder $readback
if ($LASTEXITCODE -ne 0) { throw '核对路径大小写、文件数与内容差异' }
Get-FileHash -LiteralPath $vpk,$zip -Algorithm SHA256
```

- VPK 内相对路径从资源目录开始，CLI 打包会转为小写。事先统一大小写并检查重名。ZIP 始终只保留一层 `csgo/`。
- 分卷时另用 `--vpk_create` 指向新目录的 `pak01_dir.vpk` 并附加 `--vpk_create_chunk_size 256`。对索引执行 `--vpk_verify`，保留所有数据卷。单包与分卷按解出的相对路径和内容比对。
- `loose.py` 会打包选定目录的所有文件。使用确认过的暂存目录，输出放到目录外。目标已存在时换新文件名。验证时按相对路径和 SHA-256 比对，压缩级别和时间戳会影响整个 ZIP 的摘要。
- 比较独立包与快照使用 `python .\scripts\loose.py verify .\weapon.zip --superset .\snapshot.zip`。同名但内容改变也会报错。

## 5. 本地安装、回退和复测

1. 只在用户指定的本地测试环境部署。记录原槽位、加载器目录、挂载顺序、旧包与受管文件摘要。备份即将更新的文件。将角色包与武器包分开登记。
2. 确认 `weapons.json` 里的 16 号位确为 M4A4，配置值使用逻辑 `.vmdl` 路径。仅加载一个模型时，动画图、事件库和武器数据是否生效还取决于该加载方式实际挂载的依赖。用日志或运行时标记确认路径。
3. 将候选文件写到同目录暂存名，校验后再替换。目标文件已被他人修改、路径被重定向或档案被占用时，保留冲突现场，改用新版本路径或等用户结束该次测试。成功后把本次写入的路径和摘要记入安装清单。
4. 本例用本机 Dust2、单人、无机器人、离线测试指令环境。先检查出生点与明暗区域，验证当前构建。测试同一把武器在两位以上角色和另一张本地地图上的表现。实际操作见[验收表](qa.md)。
5. 发生故障时停止该测试会话，按清单逆序恢复本次修改，先比较当前文件与本次写入摘要。保留用户后续修改。恢复槽位、旧挂载及备份，再核对旧构建可用性。故障记录应能追溯到具体包、步骤与现象。
