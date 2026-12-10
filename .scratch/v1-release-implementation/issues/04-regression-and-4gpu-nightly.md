# 04: 基础与 4 卡长程回归

Status: ready-for-agent

Blocked by: 03

## 目标

在封板后的 V1.0 候选二进制上跑通全部基础回归和 3 材料 10,000 步 4 卡 nightly，确认新增 LJ/EAM 与默认多卡 NPT 策略未对核心求解、重启和长程稳定性引入回归。

## 验收条件

- [ ] 在 L20 上以封板候选通过完整 CTest 和单卡短程 golden（4/4）。
- [ ] 使用锁定参考 GPUMD 5.9.1（`11ba6fb`），独占 4 × L20 跑通 `tests/long_nve` 的 `nightly` profile（碳、水、BaTiO₃-ZBL 三体系 + 4 个派生短例，10,000 步，种子 0，P=1/2/4，HostStaged 与 CudaAware，含跨 rank 重启）。
- [ ] 核对所有用例退出码、实际分派模式与覆盖表；nightly 通过后顺手清理或归档旧 `9d23496e` 参考残留。
- [ ] 说明：100,000 步 L20 release 与八卡 release 矩阵已移出 V1.0 范围，本单不执行。
