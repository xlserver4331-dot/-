# 从可读素材到 UE4 对照场景

[技能入口](../SKILL.md) · [动作与表现](m7.md) · [构建](build.md) · [验收](qa.md)

所有内容仅供学习参考。先确认源文件允许本次使用和改编。保留一份只读输入，把新生成的资产放进单独的工作目录。没有目标工程时，先做下面的明文 PAK 练习。

## 1. 明文 PAK 的打包与解包

PAK 是 UE4 的资源容器。解包能取回存入容器的文件。Cook 阶段可能已经裁掉材质节点、编辑器曲线、蓝图或其他源数据，只有 Cooked 文件时要单独核对其可编辑性。对于需要解密的输入，请通过权利方的编辑器工程、官方开发工具或授权导出取得可用素材。运行时密钥、进程数据及本地凭据不属于工程输入。

### 从零练习

在本技能目录运行 [pak_lab.ps1](../scripts/pak_lab.ps1)。使用自建样本文本，不依赖任何商业游戏数据。

```powershell
$pak = 'C:\Program Files\Epic Games\UE_4.27\Engine\Binaries\Win64\UnrealPak.exe'
.\scripts\pak_lab.ps1 -UnrealPak $pak | Format-List
```

脚本创建临时目录，在 `files.txt` 中记录源文件和包内相对挂载位置，执行 `-Create`、`-List`、`-Test`、`-Extract`，检查文件名、文件数及 SHA-256。最后一行对象中的 `Directory` 可用于复查。用相同版本的 UnrealPak 读写，避免把版本不兼容误判为资源丢失。

### 已有自己项目的明文游戏资源包

以下命令用于已经授权且可直接读取的明文 PAK。把 `MyProject-WindowsNoEditor.pak` 换成自己的测试包。把列出的挂载点、文件类型与项目构建清单对照，确认兼容后提取到空目录。

```powershell
$inputPak = (Resolve-Path -LiteralPath '.\MyProject-WindowsNoEditor.pak').ProviderPath
$outDir = Join-Path $env:TEMP ('ue-study-' + [guid]::NewGuid().ToString('N'))
& $pak $inputPak -List
if ($LASTEXITCODE -ne 0) { throw '无法列出包内文件，请确认来源和引擎版本' }
& $pak $inputPak -Test
if ($LASTEXITCODE -ne 0) { throw '校验失败，请重新取得有效的可读输入' }
& $pak $inputPak -Extract $outDir
if ($LASTEXITCODE -ne 0) { throw '解包失败，请检查日志和输出目录' }
Get-ChildItem -LiteralPath $outDir -File -Recurse | Group-Object Extension | Select-Object Count, Name
```

有 UE4 可编辑工程时，在 Content Browser 中按部件选中资源，用 Asset Actions → Export 或 Bulk Export 导出 FBX、贴图和音频。对动画同时记录 Skeleton、Sequence Length、采样数及 Rate Scale。另存插槽、材质参数、通知和曲线表，因为通用网格交换格式通常只带部分信息。现成 GLB、PNG、WAV、可读动画轨或 JSON 可直接进入下一步。

## 2. 先建来源表，再确定目标

本例最新约定是白钻 M7、M4A4 槽位 16、一套极品满弹检视、武器独立加载。开工时记下游戏版本、工具版本、构建哈希和授权范围。文件名里的 MCX、M7、25R、1P 或 3P 都只作检索线索。用物品表、外观关联、实际网格引用和部件覆盖共同确认。

| 查什么 | 本案例核对值 | 如何交叉验证 |
| --- | --- | --- |
| 外观 | `11491` | `appearance-11491.json` 的 `SkinAppearanceId` 及部件材质覆盖 |
| 武器条目 | `10010000107` | 背包条目与机匣条目分开查 |
| 机匣 | `18010000016`，内部名含 `Rec_AR_MCX_044` | 本地化短名 M7、外观关联和装配记录相互对应 |
| 前握把 | CQR，`13140000034` | 检查握把 `HandIKPoint` 和第一、三人称握姿 |
| 瞄具 | `13210000013` → `13210000012` → `13110000102` | 逐级检查父部件插槽和 VMX 的 `Center` |
| 目标 | M4A4，`weapon_m4a1`，`weapon_m4a1_prefab` | 核对加载器槽位、物品定义、武器数据和动画图变体 |

### 现有工程的输入约定

下列名称用于辨认同结构工程。迁移到其他工程时按用途映射。`tools/` 指原制作工程里的本地工具，本技能自带的工具在 `scripts/`。仓库内可以独立运行明文包练习和 ZIP 工具。下表中的原工程输入由使用者提供。

| 相对目录或文件 | 输入和用途 |
| --- | --- |
| `Exports/Models` | GLB、贴图、UV0/UV1、蒙皮索引和权重 |
| `Exports/Animation`、`Exports/PartAnimation` | 手臂主动作与机匣、枪管、护木、弹匣的独立动作 |
| `Exports/UE4Review`、`Exports/Audio` | 手臂和握姿参考、已解码音频 |
| `BuildData/assembly.json` | 每行记录 `view, role, id, mesh, skeleton, sockets, materials`，mesh 是相对导出目录的无扩展名路径 |
| `BuildData/materials.json` | 按材质路径索引父实例、纹理、标量和向量 |
| `BuildData/part-animation-events.json`、`skin-sequencer-*.json`、`fx/` | 通知、显示曲线、发射器参数及来源 |
| `StockReference`、`StockBinary` | 同一版目标槽位的可编辑结构参考和可读编译模板 |
| `Source2`、`Compiled`、`Delivery` | 依次存放创作源、编译中间件和发布物 |

用 [audit_m7.py](../scripts/audit_m7.py) 的基础模式读取装配表和 GLB 的 JSON 块。它检查外观、机匣、材质引用及主要挂点，要求同结构工程。它不会启动游戏或运行工程里的 Python。

```powershell
$project = (Resolve-Path -LiteralPath 'D:\Study\M7').ProviderPath
python .\scripts\audit_m7.py $project
```

## 3. 统一单位、轴向和父子关系

1. 用源模型的扳机、枪口末端、前握把、镜心做四个标定点。先看它们在源静置姿势的相对方向和距离，再写转换矩阵。本例 UE 局部点以厘米计，GLB 以米计，目标模板以英寸计。
2. 此批导出采用列向量。UE 点 `(x,y,z)` 转成 GLB 点 `(x,z,y) × 0.01`。GLB 点 `(a,b,c)` 按 `(c,a,b) / 0.0254 + offset` 转入目标。`offset` 等于目标扳机位置减去换算后的源扳机位置。已在 GLB 空间的网格直接执行第二次换基。
3. 插槽局部变换含旋转和平移，也可能有缩放。先用父骨全局变换乘局部插槽变换，再乘父部件的装配矩阵。优先使用网格覆盖的同名插槽，确实缺少槽时才使用同名骨。查不到两者时记录缺失点。
4. 旋转使用 `B R B⁻¹` 换基，法线使用逆转置并归一化。遇到镜像先检查三角形绕序与切线手性。用对称性较弱的侧屏和抛壳口核对左右。将顶点与骨骼应用到同一个参考姿势验证。
5. 将一个已知长度往返变换。若得到 100 倍、2.54 倍或 39.37 倍的差异，优先检查单位。若镜心正确而开火偏后，检查事件使用的实际挂点。

### 装配树

```text
receiver
├─ Bar_point → barrel → Muzzle_point → muzzle → MuzzleFlashSocket01
├─ Han_point → handguard → For_point → CQR → HandIKPoint
├─ Mag_point → magazine → MagBass_point → magpull
├─ Mou_point → 多用途战术增高架 → Sco_point → 微型瞄具增高架 → Riser_point → VMX → Center
├─ PisG_point → 后握把
├─ Sto_point → 枪托
└─ ShellDropSocket → 抛壳
```

护木的左右导轨分别接灯与激光，三片盖板使用各自的插槽。显示面跟随机匣、护木、弹匣或灯具的 `UI_point`。对照每个部件所属的父骨、透镜状态和材质槽。VMX 可互斥的镜片层只选当前状态。多级增高架若重复乘机匣变换，会产生悬空或双重偏移。

### 输出网格和骨架

- 机匣、枪管、护木、弹匣的同名骨加部件前缀。保留各自绑定姿态、UV 和原顶点权重。合并后检查权重有限、每顶点总和约为 1，以及附加权重组是否含非零值。
- 以枪管和护木各自的 `Bone002` 权重划分转子。当前样例是刚性分区。发现介于 0.001 与 0.999 的混合权重或跨转子与外壳的三角形时，先对照源网格。只分配对应面和材质，防止多份转子叠加。
- 本例把各部件运动合成到 `weapon_offset` 局部空间，因此模型与动画次级骨架都使用同一扁平父层级。若沿用原树状层级，则保留父相对变换，避免重复乘父矩阵。
- 保存 `assembled-fp.json`、`assembled-world.json`、`part-rig.json`，输出 DMX 网格、独立弹匣和挂点。装配阶段有两种精度，最终武器入口采用完整网格，见[发布选择](build.md)。

## 4. 在 UE4 建立可回读的对照场景

本例使用 Blender 作为 GLB 到 FBX 的桥梁，UE4.27.2 作为动画和材质预览环境。手臂、武器和配件在一条层级里烘焙，保持动作时长。可编辑的原项目齐全时优先在该项目中核对原效果。

1. 按手臂 `b_IK_Gun` 挂机匣，将 `CQR_HandIK`、`MuzzleFlash`、`EmptyCase` 和 `SightCenter` 建成可测的标记。按名称保存姿势、单发、连发、末弹、换弹、检视。准备一个近握和一个远握对照。
2. 从 Blender 导出静态参考骨架及蒙皮，再对每个动作单独烘焙 FBX。此例公制比例 0.01，前向 −Z、上向 Y，关闭新增末端骨、NLA 混入和曲线简化。导出前后核对时间，保留最后一个采样点。子弹显隐使用阶跃。
3. UE4 先导入 Skeletal Mesh，再为各动画指定同一 Skeleton，启用场景单位转换。比较每条序列的实际长度和记录值。将 `View`、`Fade` 写入持枪和检视的浮点曲线，再读回键的时间和值。
4. 按每个材质槽的父链和覆盖重建对照材质。颜色走 sRGB，法线、遮罩和 MRA 按线性数据。记录原材质节点可读范围，标出重建部分。粒子通知区分一次性和持续性，重跑时只替换本次生成的条目。
5. 对照同一时间和近似视角，固定曝光、光源方向和色调映射。分开看静态网格、手指接触、转子的局部运动、屏幕发光、玻璃后方细节。对照场景与 CS2 的镜头 FOV、环境反射和曝光差异需单独记录。

工程中 `BuildData/ue4-source/review.json` 记录装配、骨骼和动作，`ue-import.json` 记录实际导入时长和曲线，`ue-materials.json` 与 `ue-effects.json` 记录材质、特效和挂点。运行 `python .\scripts\audit_m7.py $project --review` 复核导入记录与可读源的对应关系。之后按[动作与表现](m7.md)继续。
