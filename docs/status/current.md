# DMG-MD 当前状态

更新日期：2026-12-11 · V1.0 冲刺工单 01–07 已全部实施并验证完成，已合并 `main` 并标记 `v0.0.1` tag。[v0.0.1 发布说明](../releases/v0.0.1.md) · [工单索引](../../.scratch/v1-release-implementation/spec.md)

## 当前能力与边界

- **已交付的 V1.0 能力**（封板基线 `83a97fe`，分支 `v1-release-sprint`）：
  - NEP4、NEP4-ZBL 的单卡与单节点多卡局部域分解（NVE、NVT Berendsen/NHC/BDP、NPT Berendsen/SCR）；多卡 NPT 默认启用 `affine` 局部策略，失格输入在首步前集体非零退出。
  - 单卡 LJ 势（`lj`，支持多元素对与缩盒邻表更新）与单卡 EAM/alloy 势（`eam/alloy`，支持纯 Cu / CuNi 与邻居溢出前报错退出）；多卡请求传统势在首步前集体拒绝。
  - 正式 CLI（`--help`、`--version`、`--probe-mpi-environment`）、原生构建指南与三类势开箱示例（`examples/`）。
- **已知限制与 V1.x 范围**：
  - 公开水 SCR 统计按有限样本记录；单卡 NEP 内核升级、计算-通信重叠、八卡/跨节点验收、100,000 步 release 矩阵及公开发行许可审计留待 V1.x。

## 已确认的 V1.0 最终验证基线

| 项目 | 结论 | 证据位置 |
| --- | --- | --- |
| 基础与 4 卡长程回归（工单 04） | CTest 34/34、单卡 golden 4/4、4 卡 `long_nve` `nightly` 42/42 配置全部通过（参考 GPUMD 5.9.1 `11ba6fb`） | `.scratch/v1-release-implementation/issues/04-regression-and-4gpu-nightly.md` |
| 单卡 LJ / EAM/alloy 数值验收（工单 01/02） | 对照 GPUMD 5.9.1：LJ 静态/NVE/缩盒 `0.000e+00` 一致；EAM/alloy 纯 Cu/CuNi 及邻居恰满/溢出全部通过 | `tests/classical/run_lj_validation.py` · `tests/classical/run_eam_alloy_validation.py` |
| 力场与系综支持矩阵（工单 05） | LJ/EAM × 6 系综 + restart（12/12）、传统势多卡拒绝（2/2）、NEP4/ZBL 抽检（8/8）共 22/22 通过 | `.scratch/v1-release-implementation/issues/05-force-ensemble-matrix.md` |
| 三材料代表性 NPT 性能（工单 06） | 碳/水/铜 × 四引擎 × P=1/2/4 共 51 格 × 3 次重复全部通过（~8–10 GPU·h） | [V1.0 性能报告](performance/v1.0-representative-npt-report.md) |
| 干净目录复建与三势示例（工单 07） | 新目录从零编译、`--version`、`--probe-mpi-environment` 与 NEP4/LJ/EAM 三示例全部通过 | [v0.0.1 发布说明](../releases/v0.0.1.md) |
