# 输入与命令

从技能根目录运行。使用 Python 3.10 以上、UTF-8、有限数值、游戏单位和同一绑定姿势。将例子输出到空目录。片段生成器用独占新建，其他检查器应使用新的输出文件。所有示例为合成数据。

## 最小自检

在 PowerShell 中先运行下面的命令。辅助脚本只创建一套合成样本。

```powershell
python -B scripts/examples.py scratch
python -B scripts/skin_audit.py scratch/source.json scratch/decoded.json
python -B scripts/arm_modeldoc.py scratch/arm.json -o scratch/arm_controls.json
python -B scripts/grip_audit.py scratch/grip.json -o scratch/grip_report.json
python -B scripts/chain_modeldoc.py scratch/chain.json -o scratch/cloth_fragment.kv3
python -B scripts/phase_audit.py scratch/phase.json --min-motion 10 --max-error 1 --max-projection 0.4 --min-separation 3
python -B scripts/dynamics_audit.py example -o scratch/controls.json
python -B scripts/dynamics_audit.py fit scratch/controls.json -o scratch/initial_fit.json
```

这些命令自检数据格式。误差限与拟合频率是例值，实际项目须以对应单位、编译精度、视频尺寸、实测噪声和用户反馈确定。

## 蒙皮

`source.json` 和 `decoded.json` 都以 `vertices` 为数组。字段 `piece`、`source_id`、`position`、`weights` 分别为原部件、稳定的源顶点号、已对齐位置和骨名到权重的映射。可在源数据添加 `outline_offset`，对应回读数据必须有 `shell=true` 及同一源 ID 的实体。缝线重复项逐个检查。无匹配的源顶点会报错。按实际导出或回读精度设 `--position-tol`、`--weight-tol` 和 `--sum-tol`。当前版本预期四个最大非零影响。另对网格面、UV、法线、骨表和绑定矩阵进行完整检查。

## 第三人称手臂约束

`arm.json` 顶层为 `axis`、`bones` 和 `arms`。角色前臂与腕点的局部平移沿父骨 +Y。其他轴系先等价重定向到此约定，保留绑定逆矩阵。各项格式如下。

| 字段 | 约定 |
| --- | --- |
| `bones[骨名]` | `parent` 为父名，根填 null。`t`、`q` 为局部平移及 xyzw 单位四元数，`world` 为世界位置，`axes` 为局部到世界的正交旋转矩阵。提供全部依赖祖先。 |
| `upper, lower, wrist` | 人物上臂、前臂与腕的连续父子链。 |
| `upper_driver, lower_driver, hand_driver` | 原版三根独立驱动骨，不能反向依赖人物输出。 |
| `offset` | 目标腕相对原版手骨的局部偏移。 |
| `upper_up, lower_up` | 两根原版驱动骨各自局部的单位上向量，避免和目标方向共线。 |
| `hand_axes` | 由原版手腕到角色手腕的局部校正旋转，矩阵按行存储，轴在列中。 |
| `iterations` | 正反投影次数。逐步增加并比较完整动作中的峰值，骨预算与性能要一起记录。 |
| `seed_axes` 或 `pole` | 两种起始肘引导二选一。前者是旋转矩阵，后者是独立的加权参考点。 |
| `inputs` | 可选的加权腕部目标。各项和 `pole` 一样，都有 `driver`、局部三维偏移 `t`、正数 `weight`，同组权重和为 1。 |
| `upper_twist_deg, lower_twist_deg` | 可选的局部 +Y 轴扭转角，单位为度。 |
| `prefix` 或 `names` | 自定义唯一前缀，也可用 `goal, pole, upper, back` 指定辅助点名与编号前缀。 |

输出 `helpers` 为新增的无蒙皮骨。按 `arms[上臂名].helper_order` 在对应上臂前加入 DMX，保留局部绑定和父子顺序。按 `replace` 的键逐一替换 ModelDoc 的上臂、前臂和手掌约束。每个旧目标只应命中一次。保持独立指骨和扭转控制。检查编译器是否裁掉依赖。生成器不修改源 DMX 或 VMDL。

## 三维接触流

`grip.json` 的 `units` 描述实际单位。`limits` 至少提供无量纲的 `length_ratio`、以当前单位计的 `contact` 和 `slip`。设 `angle_deg` 时须给每个握持样本的 `wrist_axes` 和 `goal_axes`。每条 `streams` 元素都需要唯一 `id`、静止骨长 `lengths` 和按时间严格递增的 `frames`。

```json
{
  "units": "Source",
  "limits": {"length_ratio": 0.0001, "contact": 0.03, "slip": 0.03},
  "streams": [{
    "id": "world/rifle/run/R",
    "lengths": [1, 1],
    "frames": [{
      "t": 0, "holding": true,
      "shoulder": [0,0,0], "elbow": [1,0,0], "wrist": [1,1,0],
      "goal": [1,1,0],
      "weapon": {"origin": [0,0,0], "basis": [[1,0,0],[0,1,0],[0,0,1]]}
    }]
  }]
}
```

示例的一帧只演示字段。实际运动至少要有连续握持段。肩、肘、腕、独立握点、武器原点都用同帧世界坐标。旋转是局部到世界的三行矩阵。`holding=false` 会清除握持基线，骨长仍检查。整段空手且无握持的流显式标为 `free_only=true`。至少一条流须有握持。不要把同一时刻的两只手拼成一个时间序列。

## 动态链和碰撞

`chain.json` 以 `reference_hz`、`chains` 和可选的 `guards` 组成。各链有独立 `root` 以及顺序排列的 `links`。每项从当前关节延伸到 `child`。先在 DMX 建立骨尖、绑定长度和非移动根。`length` 用于计算包络和验证实际杆长，几何长度仍由 DMX 决定。

- `length, radius` 采用游戏单位。`mass` 为正显式质量。`frequency_hz, zeta` 表示目标回正频率和阻尼比。`gravity_z` 取 −1 到 1。`drag, local_force` 取 0 到 1。
- `mask` 为四位整数掩码。最低位表示第零层，0 表示该段无碰撞层。`angle_degrees` 为正圆锥限制，不限角时省略或填 null。零角刚性部分应移出模拟链。
- `guards` 每项有唯一 `name`、刚性父骨 `parent`、非零 `mask`、`kind` 及 `points`。球用 `sphere` 和一个局部 [x,y,z,r]，胶囊用 `capsule` 和两个不同的球心及对应半径。
- 输出片段放入 ModelDoc 根节点的 `children`。已有相同类型列表时合并，清理重复控制目标。当前独立链实现只支持固定长度，不涵盖网格布、混合的 JiggleBone 与 ClothChain、完整偏轴约束或可拉伸长度。

用本机 Resource Compiler 编译后，核对输出时间及哈希。在 PowerShell 中令 `$vrf` 为本机支持这些选项的 Source 2 Viewer CLI，`$compiled` 为实际编译的模型。先确认本机帮助中的参数。

```powershell
& $vrf -i $compiled -b PHYS | Set-Content -Encoding utf8 ./phys.txt
if ($LASTEXITCODE -ne 0) { throw 'PHYS extraction failed' }
python -B scripts/cloth_read.py ./phys.txt --require-return
python -B scripts/chain_modeldoc.py ./chain_input.json --phys ./phys.txt
```

`cloth_read.py` 面向单个标量链系统的文本导出，混合布局和缺字段须单独分析。`chain_modeldoc.py --phys` 比较骨名、父链、质量、长度、回正、重力、半径、碰撞层、限制与碰撞体。它不证明动态接触无穿插。

`dynamics_audit.py` 是独立的定长弹簧参考。先运行 `example` 阅读结构。每段用米和原服务定义的控制量，必要时提供 `t` 与非加权三次 Hermite 乘数曲线。对加权切线在源工具中先采样。`fit` 只是初始估计。审计时把独立导出放入第二个参数，运行 `python -B scripts/dynamics_audit.py audit samples.json export.json --phys jiggle_phys.txt`。不对当前工具未实现的限制类型作无声降级。

## 屏幕同步

`phase.json` 包含 `series` 数组。每组记录同一镜头、武器和连续双手握持的 `frames`。第一张 `stage` 填 `rest`，随后按采集先后排序，至少四张。每张提供全局唯一 `frame`、`expected`、`measured` 和非负 `reprojection`。两种腕点均为 [[右腕 x, 右腕 y],[左腕 x, 左腕 y]]，单位像素。`reprojection` 是独立武器标记的最大重投影误差。

`phase_audit.py` 对比全部样本最大距离，并以相同的中间帧比较同期、前一个和后一个采样点的均方根误差。`--min-motion` 限制预测腕点最小运动范围，`--max-error` 为两腕允许峰值，`--max-projection` 控制投影质量，`--min-separation` 是错位误差相对同期误差的最小倍数。该程序读取预先测量的点，不能从截图自动辨认手腕。采样方法见[实机记录](verification.md)。
