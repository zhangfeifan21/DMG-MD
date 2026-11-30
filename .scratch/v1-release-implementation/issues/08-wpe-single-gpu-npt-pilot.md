# 08: GPUMD-WPE 单卡 NPT 先导

Status: completed-by-agent

Blocked by: None (can start immediately)

## 交付内容

在现有短输入上识别 WPE 宿主与实际加载的引擎。与 01 共用静态校准和留出快照的核验记录，供 12 在冻结输入上复核单卡及迁移配对。

## 验收条件

- [x] 登记实际宿主版本、可执行文件 SHA-256、集成层和发行库。L20 核验对象是宿主 `a0e55bc`、Wisevolve 1.0.0，`npt_scr` 与 `npt_ber` 来自该宿主。逐作业核对原势 SHA-256，正式输入对照 01 的冻结哈希。
  - `provenance.json` 核到了宿主 `a0e55bc`、两种控压器的宿主源码、Wisevolve 1.0.0 集成层和发行库。六个 `final-jobs/*/execution.json` 与进程映射记录共同标识实际宿主和动态库，输入哈希与 01 冻结记录一致。
- [x] 只暴露一个 GPU UUID，用遥测交叉核对该卡占用、其余卡空闲。日志中 `Potential engine: Wisevolve Potential Engine 1.0.0` 恰好一次、`number of GPUs = 1`，多卡 `Try to use` 标记零次。以错误标记或回退样例验证该作业会作废。
  - 六次作业均只暴露一个 UUID，日志各有一次 WPE 1.0.0 标记和一次单卡声明。遥测确认其余三张卡始终空闲。`negative-checks.json` 中七个错误样例均被拒绝，`invalid/ordinary-binary/` 保存误传普通 GPUMD 时的拒绝记录。
- [x] 对三材料以普通 GPUMD 为参考，在独立快照上按 ID、单位和分量核对能量、力与 virial。查清 WPE 能量与 virial 差异来源，记录适用容差，供 01 在留出帧上终验。分别运行 SCR、Berendsen 短段，核对输出、步数及盒响应。
  - 三个材料的冻结静态判定复算与原件逐字节一致。本次作业卡上重新比较逐原子势能、力和九分量 virial，全部满足原容差。六个短作业均核到两段各一步、两行 thermo、完整末帧及各向同性盒响应。见 `gpu0-static/results.json` 和 `final-jobs/`。
- [x] 交付引擎日志、设备、势、退出码和可重放的每材料清单。列出 WPE(1) 对 DMG-MD(1/2/4) 的三个配对。身份或势不符作废重跑，模型或单卡容量受限时附证据。
  - `ticket12-input.json` 记录六个退出码为 0 的单卡作业，以及 WPE 单卡对 DMG-MD 单、双、四卡的 18 个配对。`independent-recheck.log` 和 `replay.sha256` 保存独立复核和逐字节重放结果。两次空闲卡检查失败的水作业留存于 `invalid/`。

## 依据

[V1.0 验收规格，用户故事 8、9、11、19、22](../../v1-release-readiness/spec.md) · [NPT 对标矩阵与采样规程](../../../docs/status/performance/npt-benchmarks.md#performance-matrix) · [跨引擎来源、物理量与单位约定](../../../docs/standards/cross-engine-reference.md) · [决策 03 SCR 科学验收](../../v1-release-readiness/issues/03-scr-science-protocol.md#answer) · [决策 06 引擎身份与控压可比性](../../v1-release-readiness/issues/06-three-engine-provenance.md#answer)

## Comments

2026-11-30，Codex 认领，集成分支基线为 `7449054`。复核工单 01 的冻结静态证据，验证三材料在 WPE 单卡上的 SCR、Berendsen 作业及工单 12 的配对清单。

2026-11-30，维护者确认工单 08 的代码和结论。以上证据位于 L20 的 `../scratch/wpe-npt-pilot-20261130/`。完整 CTest 46/46 通过。[实测与复算](../../../docs/status/performance/wpe-npt-pilot.md)
