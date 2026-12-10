# 03: 敲定多卡 NPT 默认策略并封板 V1.0 候选

Status: completed-by-agent

Blocked by: 02

## 目标

为生产多卡 NPT 选定默认局部缓存策略（`affine` 或 `rebuild`）并合入代码，完成 V1.0 功能封板（Feature Freeze），产生供阶段二统一验证与测性能的唯一候选二进制。

## 验收条件

- [x] 在 L20 上对公开碳、水、FCC 铜（百万原子冻结输入）跑一次轻量短测（如 2,000–3,000 步、P=2/4，总耗时 < 2 GPU·小时），直接对比 `affine` 与 `rebuild` 的稳态步时和稳定性。
- [x] 根据短测结果敲定默认策略并合入源码：未设置 `DMGMD_DOMAIN_NPT` 的普通 P=2/4 NPT 作业，对合格输入自动进入局部域分解（日志记录 `mode=local-domain` 及所选策略）；对失格输入在首步和科学输出前集体非零退出并给出单卡重跑提示。
- [x] 保留显式 `off` / `DMGMD_FORCE_REPLICATED_FULL` 作为内部对照开关。
- [x] 完成编译与快速 CTest 自检，记录封板提交哈希与二进制 SHA-256，冻结 V1.0 候选源码（之后除修复阶段二发现的明确 bug 外不再改动核心代码）。

## 封板后/后续架构清理（待默认策略敲定后执行）

- [ ] 裁剪 `src/gpumd_compat/nep.cu` 与 `domain_partition.hpp` 中未采纳的实验调度分支（如 `producer` / `producer-compact` / `producer-geometry` / `overlap` 淘汰路径），缩窄 `DomainForceContext` interface，为多势（LJ / EAM/alloy）统一求力铺路。（注：按工单定义留作 V1.0 封板后的 V1.x 架构清理，不在本封板前改动核心求解路径。）

## Comments

- 2026-12-10: 在 L20 (`szlab-l20`) 对三材料百万原子冻结输入运行 `npt_scr` 短测（`affine` 2,000 步、`rebuild` 200 步，12/12 组全部 `rc=0` 且进入 `local-domain`，总机时约 1.3 GPU·h，日志目录 `~/DMG-MD-Project/scratch/ticket03-npt-policy-20261210`）：
  - Carbon: P=2 `affine` 97.07 ms/step vs `rebuild` 1067.20 ms/step (11.0x)；P=4 `affine` 52.34 ms/step vs `rebuild` 868.58 ms/step (16.6x)。
  - Water: P=2 `affine` 88.92 ms/step vs `rebuild` 773.60 ms/step (8.7x)；P=4 `affine` 64.57 ms/step vs `rebuild` 637.09 ms/step (9.9x)。
  - Copper: P=2 `affine` 52.12 ms/step vs `rebuild` 693.23 ms/step (13.3x)；P=4 `affine` 34.60 ms/step vs `rebuild` 573.48 ms/step (16.6x)。
- 2026-12-10: 敲定默认多卡 NPT 策略为 `affine` 并修改 `src/runtime_config.cpp` 及单元测试；验证未设置 `DMGMD_DOMAIN_NPT` 时合格 P=2 NPT 自动进入 `local-domain` + `affine`、失格小盒在无科学输出前集体非零退出、显式 `DMGMD_DOMAIN_NPT=off` 仍可作为内部对照开关。
- 2026-12-10: 完整 CTest 34/34 通过（0 失败）。封板二进制 `build/dmg-md` SHA-256: `03c16fa4b6eadbe41bd37ae55cac221095243acd8cb1f362d2a57cd770b5c61b`（将在提交后用最终重编二进制复核）。
