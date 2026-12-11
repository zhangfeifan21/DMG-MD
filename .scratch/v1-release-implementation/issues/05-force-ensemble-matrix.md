# 05: 力场与系综支持矩阵（C5）

Status: completed-by-agent

Blocked by: 03

## 目标

在封板后的 V1.0 候选二进制上验证全部声明支持的势与系综组合，并产出简洁清晰的支持矩阵供文档直接引用。

## 验收条件

- [x] 单卡 LJ、EAM/alloy 分别跑通 6 种系综（NVE、NVT Berendsen/NHC/BDP、NPT Berendsen/SCR），共 12 个组合，逐项检查退出码、输出列及从 restart 作为新作业续跑。
- [x] 对 NEP4 与 NEP4-ZBL 做单卡与多卡局部域分解抽检（确认封板后无回归）。
- [x] 验证给 LJ / EAM/alloy 等无局部多卡实现的势发起多卡请求时，程序在首步和科学输出前集体报错退出，并给出单卡重跑指引。
- [x] 产出一张清晰的支持矩阵（按势 × 系综 × 单/多卡 × 盒型），标注已知限制。

## V1.0 支持矩阵

| 势 | NVE / NVT（Berendsen, NHC, BDP） | NPT（Berendsen, SCR） | 单卡 (P=1) | 单节点多卡 (P>1) | 盒型要求 | 已知限制 |
| --- | --- | --- | --- | --- | --- | --- |
| `nep4` | 支持 | 支持 | 全量复制 | 局部域分解（NPT 默认 `affine`） | P>1 与全部 NPT 须正交全周期 | 跨节点/八卡、计算-通信重叠留待 V1.x |
| `nep4_zbl` (NEP4-ZBL) | 支持 | 支持 | 全量复制 | 局部域分解（NPT 默认 `affine`） | P>1 与全部 NPT 须正交全周期 | 同上 |
| `lj` | 支持 | 支持 | 全量复制 | **拒绝**（首步前报错并提示单卡重跑） | NPT 须正交全周期 | 仅单卡；最多 10 元素；未平移截断 |
| `eam/alloy` | 支持 | 支持 | 全量复制 | **拒绝**（首步前报错并提示单卡重跑） | NPT 须正交全周期 | 仅单卡；`max_neighbor` 默认 400（范围 1–1024），溢出前报错退出 |

## Comments

- 2026-12-10: 在 `szlab-l20-2`（与 `szlab-l20` 同构 4×L20）上使用封板提交 `83a97fe` 编译的 V1.0 候选二进制运行 `~/DMG-MD-Project/scratch/ticket05-matrix-20261210/run_matrix.py`，22/22 项全部通过（结果见 `matrix-results.json`）：
  - 单卡 LJ × 6 系综 + 6 次 restart 新作业续跑：6/6 通过（18 列 `thermo.out` 均为有限值）。
  - 单卡 EAM/alloy × 6 系综 + 6 次 restart 新作业续跑：6/6 通过（18 列 `thermo.out` 均为有限值）。
  - LJ、EAM/alloy 发起 P=2 多卡请求：2/2 在首步和科学输出前集体非零退出（`rc=1`、`single-gpu-only-potential`、`Multi-GPU Production Run Rejected`，无 `thermo.out` 生成）。
  - NEP4 与 NEP4-ZBL 的 P=1 全量复制与 P=2 局部域分解（NVE 与默认 `affine` NPT SCR）：8/8 通过。
