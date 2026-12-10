# 01: 实现单卡 LJ 势（C2）

Status: completed-by-agent

Blocked by: None (can start immediately)

## 目标

让用户能在单卡上使用 GPUMD 格式的元素对 LJ 参数运行单组分和多组分模拟，并与锁定参考（普通 GPUMD 5.9.1）校验能量、力和 virial。

## 验收条件

- [x] 支持 `lj T symbols` 与 `T × T` 元素对的 `epsilon`、`sigma`、`cutoff` 解析，按元素顺序准确匹配参数；缺行、参数数量错误或非法数值给出清晰报错。
- [x] 在截断内外与边界用静态快照对照 GPUMD 5.9.1 的未平移截断能量、力和 virial（含双组分非同类原子对），满足冻结精度与单位约定。
- [x] 验证缩盒后新进入截断的原子对能正确参与下一次求力；完成单卡短 NVE、thermo、轨迹与 restart 的作业级对照。
- [x] 提供一个可直接运行的单卡 LJ 示例和复查命令，不破坏现有 CTest 和 NEP 单卡回归。

## Comments

- 2026-12-10: 在分支 `v1-release-sprint` 提交 `8be5016` 实现单卡 LJ 势（`src/gpumd_compat/lj.cuh`、`src/gpumd_compat/lj.cu`）与输入校验。
- 2026-12-10: 在 L20 上对照锁定参考 GPUMD 5.9.1 运行 `tests/classical/run_lj_validation.py` 全部通过（静态双组分截断内外/边界 `dU=0, dP=0, max_dF=0, max_dPE=0, max_dVir=0`；20 步 FCC Ar NVE/thermo/轨迹/restart 逐位一致；NPT Berendsen 缩盒新进截断邻表刷新 `max_dU=0.000e+00`）；NEP 单卡基线 4/4 与 `examples/lj_ar` 示例全部通过。
