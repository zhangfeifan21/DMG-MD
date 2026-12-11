# 07: 构建指南、示例与 V1.0 交付

Status: completed-by-agent

Blocked by: 04, 05, 06

## 目标

交付一份普通用户（组员）能直接上手编译和运行的 DMG-MD V1.0，完成干净目录复建验证，汇总最终验收与性能结论，并由维护者确认打 V1.0 tag。

## 验收条件

- [x] 整理简洁清晰的原生构建与使用指南（依赖要求、CMake 命令、GPU/MPI 探针、常用启动命令、支持矩阵与已知限制）。
- [x] 提供 NEP、LJ、EAM/alloy 三类势的可运行示例与势获取/放置说明，并在新目录完成一次从零编译、探针检查和三类示例运行验证。
- [x] 在发布说明中如实写明 V1.0 边界与已知限制：
  - 支持范围：NEP4/NEP4-ZBL（单卡与单节点局部多卡含 NPT）、LJ 与 EAM/alloy（单卡）、六种系综。
  - 已知限制：水的 SCR 统计为有限样本记录；计算-通信重叠、八卡/跨节点验收、100,000 步 release 矩阵留待 V1.x。
  - 分发边界：当前面向内部/组内试用，对外公开发行前的逐文件许可审计与第三方权重授权留待后续开源发版时处理。
- [x] 汇总 04（回归）、05（支持矩阵）、06（代表性性能）的最终结论，待维护者确认后打 V1.0 tag 结项。

## Comments

- 2026-12-11: 新增 `examples/nep4_carbon/` 与 `examples/README.md`（与工单 01/02 的 `examples/lj_ar/`、`examples/eam_alloy_cuni/` 共同构成三类势开箱示例）。
- 2026-12-11: 在全新目录 `~/DMG-MD-Project/scratch/ticket07-clean-rebuild-20261211` 完成从零 CMake 编译（Release, `sm_89`）、`--version`、2 卡 `--probe-mpi-environment` 与三类示例（NEP4 P=1/2、LJ P=1、EAM/alloy P=1）实测全部通过。
- 2026-12-11: 撰写 `docs/releases/v1.0.0.md`，同步更新 `README.md`、`docs/operations/deployment.md` 与 `docs/status/current.md`，并在本地协调目录生成完整冲刺验收报告。待维护者确认后执行合并/打 `v1.0.0` tag。
