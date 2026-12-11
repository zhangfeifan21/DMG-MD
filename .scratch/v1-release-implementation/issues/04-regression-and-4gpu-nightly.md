# 04: 基础与 4 卡长程回归

Status: completed-by-agent

Blocked by: 03

## 目标

在封板后的 V1.0 候选二进制上跑通全部基础回归和 3 材料 10,000 步 4 卡 nightly，确认新增 LJ/EAM 与默认多卡 NPT 策略未对核心求解、重启和长程稳定性引入回归。

## 验收条件

- [x] 在 L20 上以封板候选通过完整 CTest 和单卡短程 golden（4/4）。
- [x] 使用锁定参考 GPUMD 5.9.1（`11ba6fb`），独占 4 × L20 跑通 `tests/long_nve` 的 `nightly` profile（碳、水、BaTiO₃-ZBL 三体系 + 4 个派生短例，10,000 步，种子 0，P=1/2/4，HostStaged 与 CudaAware，含跨 rank 重启）。
- [x] 核对所有用例退出码、实际分派模式与覆盖表；nightly 通过后顺手清理或归档旧 `9d23496e` 参考残留。
- [x] 说明：100,000 步 L20 release 与八卡 release 矩阵已移出 V1.0 范围，本单不执行。

## Comments

- 2026-12-10 ~ 2026-12-11: 在 `szlab-l20`（4 × NVIDIA L20）使用封板提交 `83a97fe` 候选二进制（SHA-256: `559bbabb2e79b4dd555ef0b2d1e2b9d81c41543795a2c060314f39ff39c0621d`）完成全量基础与 4 卡长程回归：
  - 完整 CTest：34/34 全部通过（0 失败，0 跳过）。
  - 单卡短程 golden（`tests/baseline/run_baselines.py`）：4/4 通过（能量/力/晶格/位置/温度/重启位置与速度 `max_abs=0.000e+00`）。
  - 4 卡 `tests/long_nve` `nightly`（参考 GPUMD 5.9.1 `11ba6fbdb4d71b2cdb351b39972fa057521585b3`）：42/42 配置 + 12/12 跨 rank 重启全部通过（`EXIT_CODE=0`），P=1 均为 `replicated-full-fallback`，P=2/4 均为 `local-domain`。报告归档于 `~/DMG-MD-Project/scratch/ticket04-nightly-20261210/nightly-report.json`。
  - 旧 `9d23496e` 校准文件已归档至服务器 `~/DMG-MD-Project/archive/gpumd-9d23496e/calibration-9d23496e.json`，并清理临时 `/tmp/dmgmd-long-nve-nightly-r5ve97za`。
