# DMG-MD 当前状态

更新日期：2026-12-10 · V1.0 尚未发布，当前处于功能封板前的最后冲刺阶段。[V1.0 冲刺路线](../plans/dmg-md-v1.0-progress.md) · [工单索引](../../.scratch/v1-release-implementation/spec.md)

## 当前能力与边界

- **已具备能力**：
  - NEP4、NEP4-ZBL 的单卡与单节点多卡局部域分解（NVE、NVT Berendsen/NHC/BDP、显式局部 NPT Berendsen/SCR）。
  - 生产多卡资格检查、显式局部变盒与跨 1/2/4 卡重启（重启速度换算已于 `52c56e4` 对齐 GPUMD 5.9.1）。
  - 统一势输入/诊断框架（C0/C1）与正式 CLI、版本及 GPU/MPI 探针（D1）。
- **待合入的 V1.0 功能**：
  - 单卡 LJ（工单 01）、单卡 EAM/alloy（工单 02）。
  - 多卡 NPT 默认局部策略合入（工单 03；当前未设置 `DMGMD_DOMAIN_NPT` 时默认仍为全量复制）。

## 已确认的验证基线

| 项目 | 当前结论 | 证据位置 |
| --- | --- | --- |
| 数值参考 | 长短程统一锁定普通 GPUMD 5.9.1（`11ba6fb`），单卡 100 步 smoke 7/7 通过 | [基线记录](validation/baseline-results.md#l20-smoke-20261127) |
| 重启速度修复 | 单卡重启文件与 GPUMD 字节一致，单卡到四卡续算通过漂移上限；CTest、golden 通过 | [重启验证](validation/baseline-results.md#l20-restart-velocity-20261210) |
| 三材料冻结输入 | 公开碳、水、FCC 铜百万原子起点完成四引擎静态终验与短程重放 | [输入说明](../../tests/npt/public_inputs/README.md) · [终验](validation/npt-validation.md#public-inputs-20261127) |
| 显式局部 NPT 回归 | 双卡、四卡变盒、失格退出与 1/2/4 卡六方向重启 64/64 通过 | [局部 NPT 回归](validation/domain-npt-validation.md#local-box-restart-20261127) |
| 三材料 SCR 科学验收（已收口） | 碳、铜代表盒 24/24 项均值等效全部通过；水已测均温/均压通过、平均体积偏差小但有限样本下置信区间未收紧，记为已知限制不再追加长链 | [三材料判定](validation/npt-validation.md#scr-three-material-20261209) |
| 外部引擎先导 | 普通 GPUMD、LAMMPS/KOKKOS/NEP、GPUMD-WPE 的 NPT 先导与 32 步 NVE 一致性核验完成 | [NPT 对标](performance/npt-benchmarks.md) |

## 下一步

先按工单 01 → 02 → 03 完成功能开发与代码封板，随后在唯一封板二进制上一次性执行工单 04（CTest/golden/4 卡 nightly）、05（C5 力场系综矩阵）、06（10–20 GPU·h 代表性 NPT 性能评估）与 07（构建指南、示例与 V1.0 交付）。
