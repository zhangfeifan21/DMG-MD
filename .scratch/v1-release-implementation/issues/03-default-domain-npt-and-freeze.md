# 03: 敲定多卡 NPT 默认策略并封板 V1.0 候选

Status: ready-for-agent

Blocked by: 02

## 目标

为生产多卡 NPT 选定默认局部缓存策略（`affine` 或 `rebuild`）并合入代码，完成 V1.0 功能封板（Feature Freeze），产生供阶段二统一验证与测性能的唯一候选二进制。

## 验收条件

- [ ] 在 L20 上对公开碳、水、FCC 铜（百万原子冻结输入）跑一次轻量短测（如 2,000–3,000 步、P=2/4，总耗时 < 2 GPU·小时），直接对比 `affine` 与 `rebuild` 的稳态步时和稳定性。
- [ ] 根据短测结果敲定默认策略并合入源码：未设置 `DMGMD_DOMAIN_NPT` 的普通 P=2/4 NPT 作业，对合格输入自动进入局部域分解（日志记录 `mode=local-domain` 及所选策略）；对失格输入在首步和科学输出前集体非零退出并给出单卡重跑提示。
- [ ] 保留显式 `off` / `DMGMD_FORCE_REPLICATED_FULL` 作为内部对照开关。
- [ ] 完成编译与快速 CTest 自检，记录封板提交哈希与二进制 SHA-256，冻结 V1.0 候选源码（之后除修复阶段二发现的明确 bug 外不再改动核心代码）。

## 封板后/后续架构清理（待默认策略敲定后执行）

- [ ] 裁剪 `src/gpumd_compat/nep.cu` 与 `domain_partition.hpp` 中未采纳的实验调度分支（如 `producer` / `producer-compact` / `producer-geometry` / `overlap` 淘汰路径），缩窄 `DomainForceContext` interface，为多势（LJ / EAM/alloy）统一求力铺路。
