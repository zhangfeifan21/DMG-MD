# V1.0 开发进度与下一批任务

状态：IN PROGRESS。性能范围更新于 2026-11-23。

V1.0 尚未发布。G-A、G-B 和局部 NPT 的 DN0–DN4 已在各自的单节点范围验收。近期要使公开碳、水、FCC 铜的 NPT 作业真正使用局部多卡，并测清 DMG-MD 的单卡表现、同卡数横向性能和自身强扩展。[当前能力](../status/current.md) · [正式版范围和发布条件](dmg-md-v1.0-development-workflow.md)

## 当前状态

| 功能 | 已有实现和证据 | 剩余工作 |
| --- | --- | --- |
| NEP 及 NVE/NVT | NEP4、NEP4-ZBL，NVE、Berendsen、NHC 和 BDP；已有局部域分解、边界交换、迁移及跨 rank restart 回归 | 统一所有生产系综的多卡入口，覆盖小盒、混合段和重启 |
| 各向同性 NPT | G-B 覆盖 216 原子碳的全量复制，DN4 覆盖 5,760 原子碳的指定局部及对照配置。当前局部 NPT 需显式启用 | 三种代表体系的 SCR 科学验证、百万原子最终候选的生产分派、三项外部对标的独占计时。既有碳 DN4 只覆盖其冻结输入 |
| 势函数 | 全系统路径通过 `FullSystemForce` 调用 NEP4、NEP4-ZBL，盒或坐标缩放后使邻居缓存失效。[C0 回归](../status/validation/baseline-results.md#l20-force-interface-20261203)。NEP、LJ 和 EAM/alloy 共享势声明和输入检查。[C1 验收](../status/validation/baseline-results.md#l20-potential-input-20261209) | C2 LJ、C3 EAM/alloy 和 C5 联合验收。LJ/EAM 首版按单卡验收 |
| 发布 | 已有原生 CMake、GPU/MPI 探针和测试输入 | 正式 CLI 和版本、许可证与第三方声明、候选包复建、性能回归和发布签署 |

## 实验室试用的开发顺序

### 1. 冻结三种公开输入，确定引擎与可比工况

工单 01 已冻结公开碳、水、FCC 铜的百万原子共同起点。三种材料均完成四引擎独立末帧静态终验与短程重放。这些快照用于百万原子运行验证与性能。工单 09 改用碳 5,760、水 7,680、铜 8,192 原子的代表盒在 L20 按方案 C 第二版判定三个均值与普通 GPUMD 的 SCR 等效性，另查密度与结构。每材料 10 个工况、24 项主比较。碳、铜已通过；水的两个平均体积区间跨界，另缺 6 个配置。水的追加登记及八卡验收待定。[三材料判定](../status/validation/npt-validation.md#scr-three-material-20261209)已完成的大体系先导按原输入、配置和时长引用。[输入与校验方法](../../tests/npt/public_inputs/README.md) · [终验记录](../status/validation/npt-validation.md#public-inputs-20261127)

普通 GPUMD 兼作数值参考和同卡数性能对手，LAMMPS 选 KOKKOS CUDA 的 MatPL NEP 路径。核对两者的同卡数配置、势及控压算法。WPE 1.0.0 已有三材料的单卡短程与静态记录，正式运行记录所用构建，并从作业日志核对实际后端。

### 2. 实现单卡或真实局部分派

工单 02 已实现通用的多卡资格拒绝。P1 使用全量复制。显式选择局部 NPT 时，合格的 P2/P4 作业进入局部域分解，局部资格不足时集体退出并给出单卡重跑命令。当前含 NPT 的作业在未设置 `DMGMD_DOMAIN_NPT` 或设为 `off` 时使用全量复制。工单 13 负责选定生产默认策略，并用普通多卡命令复验。[分派规则](../standards/architecture-decisions.md#production-domain-routing)

### 3. 回归启动、变盒和重启

工单 03 已在单节点 L20 验证两种通信后端及两种显式局部策略。双卡和四卡各通过 42 个迁移作业和 8 个启动拒绝与积分停止用例。实际跨界后，每个全局 ID 仍有唯一负责进程。候选盒失格时，thermo、轨迹、restart 均保留最后有效步。

1、2、4 卡之间六种方向的 64 个重启目标全部通过。正式发布仍须按分派规格覆盖普通多卡命令、混合段、资格等号和缺少局部实现的势。[03 验收记录](../status/validation/domain-npt-validation.md#local-box-restart-20261127)

工单 04 已用普通 GPUMD 5.9.1 完成 30 轮参考校准和单卡 100 步 smoke。工单 20 接续四卡 nightly，随后验证 L20 的 P1/P2/P4 release。[七例覆盖与复跑记录](../status/validation/baseline-results.md#l20-smoke-20261127)

### 4. 建立三项外部对标的 NPT 运行器

工单 05 已完成配对计时工具。单节点四卡独占窗口内，两个引擎完成了三个单卡碳短作业区组，原始记录复算通过。后续工单可复用区组清单、采样与预算入口。三材料正式采样仍待各自前置验收。[短作业结果](../status/performance/npt-benchmarks.md#paired-timing-smoke-20261127) · [运行与复算](../../tests/benchmark/README.md#按区组运行与复算配对作业)


优先在各材料的 NPT 工况测普通 GPUMD、LAMMPS/KOKKOS/NEP 与 DMG-MD 同卡数（1、2、4 卡）。WPE 固定一张卡，分别配对 DMG-MD 一张卡和局部多卡。登记各材料、控压器、卡数的可比状态与依据，核验后端、分派和绑定。现有三引擎 NVE 入口可提供独立的补充实验。

三种 SCR 的科学检查通过后，按三项报告完整性验收。对可比项给出绝对墙钟、单卡比、同卡数比、迁移比、自身强扩展、置信区间和 GPU·小时。预平衡单列，不预设哪种软件更快。[性能方法与可比条件](../status/performance/npt-benchmarks.md#performance-matrix)

### 5. 交给组员复现

由普通账号从干净 checkout 完成构建、自检、作业运行和结果读取。交付通过验收的版本、案例、启动命令、支持范围和已知限制。至少两台物理节点的正确性与性能另行验收。

第 1、2 项可分别准备。正式计时使用通过科学验证和分派回归的候选。铜的当前示例采用 NEP4-ZBL，C2/C3 的新势开发可独立推进。[局部 NPT 验证](../status/validation/domain-npt-validation.md)
