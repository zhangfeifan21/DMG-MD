# V1.0 开发与发布验收

状态：IN PROGRESS。发布范围核对日期为 2026-11-20，性能目标于 2026-11-23 修订。

V1.0 面向读取 GPUMD 输入的普通经典 MD 作业。首批组内用户运行 NEP，正式版还需完成单卡 LJ、EAM/alloy 和发布流程。近期任务及依赖只在[开发进度](dmg-md-v1.0-progress.md)维护；本文定义正式版范围和各阶段的通过条件。

## 已确定的产品边界

V1.0 的系综范围包括 NVE、Berendsen/NHC/BDP NVT，以及各向同性正交全周期盒的 Berendsen/SCR NPT。首版以公开碳、水、FCC 铜的 NPT 为先。SCR 验收生产科学结果，Berendsen 单列预平衡。性能要求三项外部对标全部报告，按逐材料、逐控压器的等价条件比较。[对标矩阵](../status/performance/npt-benchmarks.md#performance-matrix)

已确定的生产规则要求，单卡可使用全系统实现，多卡必须真正分区。缺少局部实现的势或系综组合先开放单卡。启动资格不符时，在积分前集体退出；运行中变盒失格时，在提交新盒前一致终止。全量复制保留为显式内部数值对照。显式局部 NPT 已通过启动拒绝和候选盒失格的验收，普通多卡 NPT 的默认策略由工单 13 选定并复验。[单节点验证](../status/validation/domain-npt-validation.md#local-box-restart-20261127)

2026-10-30 的 G0-D2 曾用全量复制验收 B 阶段。2026-11-20 的生产分派决策不改变原 G-B 的实验方法和统计范围。[架构决策](../standards/architecture-decisions.md#production-domain-routing) · [控压器验收](../status/validation/npt-validation.md)

每个作业段重新创建控制器。GPUMD 格式的 restart 保存坐标、盒、质量和速度等物理字段；NHC/BDP/SCR 的隐藏状态及跨段轨迹连续性按[系综标准](../standards/ensembles.md)处理。新增数据路径须保留稳定全局 ID、唯一所有权、输出列和单位。

Langevin/BAOAB 和 Tersoff 1989 是后续候选。各向异性或三斜 NPT、三维分解及非 NEP 的局部多卡另行开发。跨节点正确性、重启和性能须在两台物理节点实测。

<a id="41-依赖图"></a>
## 实施顺序

| 阶段 | 状态与交付 |
| --- | --- |
| A0–A6、G-A；B0–B4、G-B | 恒温、控压及科学验收已在限定范围完成。初次 18 次 SCR 分析总体仍为 INCONCLUSIVE；另起的 160 条独立完整链通过 |
| DN0–DN4 → DN5 与生产分派 | `rebuild/affine` 已在指定碳体系验收。后续技术问题见[局部 NPT 计划](multi-gpu-barostat.md)，实施顺序见[开发进度](dmg-md-v1.0-progress.md) |
| C0 → C1 → C2 → C3 → C5，G-C | 完成力场接口、单卡 LJ/EAM 参考对照、势与系综联合矩阵和示例 |
| D1–D5，G-D | 完成 CLI、版本、第三方与许可、用户指南、性能回归、交付件和发布签署 |

<a id="力场开发卡"></a>
## 力场开发与验收

### C0：求力接口

`src/runtime.cu` 的 `FullSystemForce` 持有 `Potential`。全系统求力先折回周期坐标、清空逐原子输出，再调用势的 `compute`。选定全系统路径后，NEP 一次分配工作区并设置中心范围。变盒缩放结束后，运行时通过 `notify_box_changed()` 使缓存失效。

2026-12-03，工单 15 在同一候选上通过 NEP 单卡 golden、P2/P4 局部回归、100 步 smoke 和关键 NHC/BDP 作业。长短程清单沿用工单 04 锁定的普通 GPUMD 5.9.1。[C0 回归记录](../status/validation/baseline-results.md#l20-force-interface-20261203)

### C1：势格式

`model_parser.cpp` 读取元素和势头，`run_parser.cpp` 解析 `potential <file> [max_neighbor]`。只有 EAM/alloy 接受可选邻居上限，默认 400，合法范围为 1～1024。

测试元素次序、重复或缺失 token、未知 token 和缺少实现的格式。多卡缺少局部能力时，按生产启动错误规则处理。

### C2：LJ

实现 GPUMD 的 `lj T symbols` 格式和 T×T 的 epsilon、sigma、cutoff，保留不加能量平移的行为。检查截断边界，以及盒收缩后出现的新邻居。

单卡的静态能量、力、virial、短 NVE、系综矩阵和非法输入均与锁定上游对照。

### C3：EAM/alloy

实现 GPUMD 的三行包装头和 setfl 正文，涵盖元素映射、密度、嵌入能、对势及 Hermite 插值。沿用上游精度、表边界和累加顺序。

用纯铜和 CuNi 验证单卡静态量、短轨迹、盒收缩、邻居恰满或溢出、截断表及非法表，同时检查最大邻居数和分配大小。

### C5：联合验收

逐势列出已测系综、单卡或局部模式、盒约束、错误行为和 restart。LJ/EAM 通过单卡六系综矩阵，NEP 通过已声明的单卡及局部矩阵。缺少局部实现的势收到多卡请求时，须在积分前报错。每个支持势都提供可运行示例。

## 发布验收

| 步骤 | 完成条件 |
| --- | --- |
| D1：CLI 与版本 | 无输入、无 GPU 时可执行 `--help` 和 `--version`；正常 MPI 入口、自检、版本来源及失败退出码可核对 |
| D2：第三方与许可 | 核对复用的 GPUMD 内核、势和其他第三方来源，完成 LICENSE、NOTICE 及分发范围检查 |
| D3：用户部署 | 普通账号在已有依赖的节点，从全新 checkout 完成原生 CMake 构建、探针和示例，记录实际输入的迁移与限制 |
| D4：回归与交付件 | 冻结正确性与计时方案。逐材料报告同卡数普通 GPUMD、同卡数 LAMMPS/KOKKOS/NEP、固定单卡 GPUMD-WPE 的单卡与迁移对照，以及 DMG-MD 自身强扩展、配对区间与 GPU·小时。可比项实测，不可比项说明原因，验收不设胜负门槛。对候选源码包独立复建 |
| D5：发布签署 | 核对 G-A/G-B/G-C/G-D、版本、已知限制、许可证和交付件，由维护者签署。ISSUE、PR、tag 和正式发布按维护者授权执行 |
