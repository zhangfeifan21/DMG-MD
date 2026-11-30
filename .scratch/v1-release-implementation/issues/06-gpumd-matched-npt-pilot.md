# 06: 普通 GPUMD 同卡数 NPT 先导

Status: completed-by-agent

Blocked by: None (can start immediately)

## 交付内容

从现有公开短输入开始，验证普通 GPUMD 在 P=1、2、4 实际使用的设备、NEP 和控压算法。向 01 提供可复用的静态核验记录，向 10 提供逐材料、逐卡数的 NPT 作业证据。

## 验收条件

- [x] 记录实际版本、二进制 SHA-256、构建信息和 GPU 型号。逐作业核对原势 SHA-256，正式输入以 01 的冻结哈希为准。普通 GPUMD 的性能记录使用当次构建，短程数值 golden 另按参考清单锁定身份。
  - 普通 GPUMD 5.9.1（`11ba6fb`，Release，sm_89）运行于 NVIDIA L20。安装程序和构建产物的 SHA-256 同为 `6ab97ed2de95591fd8d2f6e7c86568bc658d8c97b038aa67e0fa2a8e79b9510b`。见 `engine-build.log`、`input-check.log` 及逐作业的 `result.json`。

- [x] 日志须有 `number of GPUs = P`，P>1 时 `Try to use P GPUs for the NEP part.` 恰好一次，P=1 时零次。核对 NEP4 元素数、铜的 ZBL 标记，以及两个运行段各自的 `Time used for this run`。以 `CUDA_VISIBLE_DEVICES` 的 UUID 和显存遥测交叉确认选中卡有占用、其余卡空闲。
  - 独立重读 `matrix-final/` 的 18 份标准输出、遥测和输入，GPU 数、逐段计时、NEP 路径、铜 ZBL 和逐设备显存检查均通过。缺失或重复多卡标记的反例见 `negative-checks.json`。

- [x] 在碳、水、铜分别检查同快照能量、力、virial，复核 `npt_scr`、`npt_ber` 的温压、阻尼、步数和输出。普通 GPUMD 多卡 NEP 按当前盒检查网格，最长方向每卡至少 10 格，各周期方向至少 3 格。记录运行中盒收缩导致的退出。
  - 三份单卡留出帧的能量、力、virial 复算与冻结文件一致。18 个作业均完成两步，核到两行 thermo 和一帧 restart。四卡沿 y 每卡的最少格数依次为碳 25、水 38、铜 39，多卡运行期间均满足周期网格约束。见 `static-{carbon,water,copper}.json`、`matrix-final/*/result.json`。

- [x] 按材料、控压器和 P 交付实际分派、退出码、输出及可比性。身份、势或设备不符的作业作废并修正重跑。网格或容量等结构限制附日志列不适用，可比而未跑的格保留待测。
  - 重新按 `recheck.py` 的逐格核对逻辑复算，18 项记录与 `ticket10-input.json` 逐项相同，退出码均为 0。正式配对计时标记为待测。调试阶段的无效尝试单独保留于 `carbon-scr-p1/` 和 `matrix/carbon-scr-p1/`，最终矩阵使用 `matrix-final/`。

## 依据

[V1.0 验收规格，用户故事 8、19、21、22](../../v1-release-readiness/spec.md) · [决策 06 同卡数引擎来源与 NPT 可比性](../../v1-release-readiness/issues/06-three-engine-provenance.md#answer) · [NPT 对标矩阵与采样规程](../../../docs/status/performance/npt-benchmarks.md#performance-matrix) · [跨引擎来源、物理量与单位约定](../../../docs/standards/cross-engine-reference.md)

## Comments

2026-11-30，Codex 认领，基线为 `f4cfb30`，集成分支为 `integration/v1-release-implementation`。使用工单 01 的三套冻结快照核验普通 GPUMD 的 SCR 与 Berendsen，覆盖单卡、双卡、四卡。

2026-11-30，维护者确认代码审阅并授权提交。18/18 格短作业通过，三材料留出帧静态判定复算一致，专项测试 22/22，完整 CTest 45/45。[验证记录](../../../docs/status/performance/npt-benchmarks.md#gpumd-pilot-20261130)。L20 原始证据在 `../scratch/gpumd-npt-pilot-20261130/`，交接清单为 `ticket10-input.json`。
