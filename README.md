# DMG-MD

DMG-MD 是面向 NVIDIA GPU 的经典分子动力学软件。它直接读取 GPUMD 格式的 `run.in`、`model.xyz` 和势文件，使用 MPI 将同一体系的计算分给多张 GPU（每个 MPI 进程控制一张 GPU）。

## V1.0 支持范围

- **势函数**：
  - `nep4`、`nep4_zbl`（NEP4-ZBL）：支持单卡与单节点多卡局部域分解（含默认 `affine` 局部 NPT）。
  - `lj`（元素对未平移截断）、`eam/alloy`（GPUMD 三行包装头 + setfl）：支持单卡（发起多卡请求时在首步前集体拒绝并提示单卡重跑）。
- **系综**：NVE、`nvt_ber`、`nvt_nhc`、`nvt_bdp`、`npt_ber`、`npt_scr`（全部 NPT 与多卡作业要求正交全周期盒）。
- 完整支持矩阵、验收证据与已知限制见 [V1.0.0 发布说明](docs/releases/v1.0.0.md)、[兼容矩阵](docs/standards/compatibility-matrix.md) 与 [当前状态](docs/status/current.md)。

## 快速上手

1. 按 [原生构建与运行指南](docs/operations/deployment.md) 准备 CUDA / Open MPI / UCX 环境、编译并用 `--version`、`--probe-mpi-environment` 自检。
2. 从 [`examples/`](examples/README.md) 直接运行三类开箱示例：
   - `examples/nep4_carbon/`（单卡或 2 卡局部 NPT）
   - `examples/lj_ar/`（单卡 LJ）
   - `examples/eam_alloy_cuni/`（单卡 EAM/alloy）
3. 三材料百万原子代表性 NPT 性能对比见 [V1.0 代表性 NPT 性能报告](docs/status/performance/v1.0-representative-npt-report.md)。

## 接手开发

[文档索引](docs/README.md) 按运行、实现、验证和计划提供入口。先读 [术语表](GLOSSARY.md) 和 [架构决策](docs/standards/architecture-decisions.md)，再沿 [MPI 运行时](docs/standards/mpi-runtime.md) 与 [数据布局](docs/standards/data-layout.md) 追踪代码。测试入口见 [测试目录总览](tests/README.md)，进度与 V1.x 边界见 [V1.0 开发进度](docs/plans/dmg-md-v1.0-progress.md)。
