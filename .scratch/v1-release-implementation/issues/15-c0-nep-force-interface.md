# 15: C0 统一求力接口并保持 NEP 兼容

Status: completed-by-agent

Blocked by: None (can start immediately)

结单所需的长程回归依赖 [04 统一长短程参考并恢复 100 步 smoke](04-long-reference-smoke.md) 的已验收参考。

## 交付内容

用户沿原有入口运行 NEP 作业时，全系统求力通过统一接口，短程结果、局部布局、变盒与重启行为保持已验收的行为。

## 验收条件

- [x] 让已支持的 NEP 变体沿原有输入经过统一全系统求力接口，保留周期折回、清零、求力次序及工作区所有权。局部数据布局和变盒后的缓存失效可用新旧盒的物理输出核对。
  - 源码沿原入口先折回坐标、清零，再通过 `Potential::compute` 求力。NEP 工作区在分派后分配一次。P2 和 P4 的局部矩阵各通过 32 个案例与后端组合，仿射缓存矩阵各通过 18 条记录。
- [x] 运行单卡冻结 golden、关键 NHC/BDP 作业和 P=2、4 的 NEP 局部回归。核对静态与短程能量、力、virial、thermo、逐原子输出顺序及 restart，按既有容差归档结果。
  - 改前、改后各通过单卡 golden 4/4。NHC、BDP 的 P1/P2 与 P1/P4 矩阵各通过 92 条记录，覆盖物理量、逐原子输出及重启。两组均含 P1。用于测试全量复制的小盒在多 rank 下显式选择该路径。
- [x] 用变盒和段切换案例验证失效后的下一次求力、跨区迁移和工作区生命周期。既有 CTest、标量及 MPI 回归的结果可追到本候选。
  - Berendsen 和 SCR 分别执行 NPT → NVE → NPT 三段，每段 4 步。改前、改后的 thermo、轨迹和 restart 均逐字节一致。P2、P4 迁移矩阵各通过 42 条记录，跨 rank 重启通过 24 个源作业和 64 个目标作业。候选的 47 项 CTest 和 P1/P2/P4 标量回归均通过。
- [x] 结单前，在本工单候选上复跑工单 04 解锁的 100 步长程 smoke。附候选、短程/长程参考身份、命令和差异表。
  - 普通 GPUMD 5.9.1 冻结参考下，候选的 100 步 smoke 通过 7/7 个配置，共 70 个阶段。能量、力和 virial 的最大绝对差均为 0。[候选与参考身份、复跑命令及差异表](../../../docs/status/validation/baseline-results.md#l20-force-interface-20261203)

## 依据

[V1.0 验收规格，用户故事 1、6、7、13、19](../../v1-release-readiness/spec.md) · [C0–C5 力场验收](../../../docs/plans/dmg-md-v1.0-development-workflow.md#力场开发卡) · [短程 golden 与参考身份](../../../tests/baseline/README.md) · [恒温器与重启回归](../../../tests/thermostats/README.md) · [长程 profile 与矩阵](../../../tests/long_nve/README.md)

## Comments

2026-12-03，Codex 认领。全系统求力接口及冻结 NEP 回归。水占用 GPU 2、3 期间先运行单、双卡，四卡回归另排。

2026-12-03，维护者确认工单 15 的代码变更与结论，四项验收完成。实测基线为 `979ca1c61522`，四文件代码与测试补丁 SHA-256 为 `b8a19120b2cece411108512fe0dba0c0a3c801626c2864bfecc4109f080fee9c`。原始命令、逐作业记录和复核结果在 `~/DMG-MD-Project/scratch/ticket15-force-20261203/`，汇总文件为 `verification.json`。
