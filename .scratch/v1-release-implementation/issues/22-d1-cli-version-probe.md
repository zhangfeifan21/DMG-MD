# 22: D1 交付 CLI、版本和环境探针

Status: completed-by-agent

Blocked by: None (can start immediately)

## 交付内容

组员在登录节点就能核对二进制和启动方式，在计算节点通过正常 MPI 入口核对设备与通信环境，并用退出码定位失败。

## 验收条件

- [x] 在空作业目录并屏蔽 CUDA 设备，分别调用 `--help` 与 `--version`，均正常退出。帮助给出实际支持的启动方式，版本能追溯到源码提交或候选包身份。无需创建科学输入或输出。
  - 屏蔽 CUDA、禁用可用 PML，帮助及版本均返回 0，空目录无新增文件；版本与构建身份逐字节相同。
- [x] 使用普通单 rank 和 MPI 启动入口从有效输入完成短作业。运行 GPU/MPI 自检并记录进程数、设备映射与所选通信后端。已有的无参数模拟启动方式可继续使用。
  - 单卡 HostStaged 与双卡 CudaAware 两种探针均通过，两个普通入口各完成 5,760 原子碳的 8 步 NVE。核对 GPU UUID、8 行 thermo 和末态。
- [x] 覆盖未知选项、模拟缺输入、GPU/绑定或后端预检失败。帮助、成功自检和失败状态各有稳定的退出码及明确诊断，MPI 失败时全体结束。
  - 直接及 MPI 未知选项返回 2。MPI 缺少 run.in、后端无效、两 rank 同卡均返回 1 并退出，诊断分别指出原因。
- [x] 交付可复核的命令、环境条件、标准输出/错误与退出码，并核对构建版本与候选元数据一致。
  - 11 个场景的命令、环境、输出及状态在服务器证据目录的 cases.json 和 logs/，完整 CTest 48/48 通过。

## 依据

[V1.0 验收规格，用户故事 4、17、18、19](../../v1-release-readiness/spec.md) · [原生部署与环境自检](../../../docs/operations/deployment.md) · [正式发布验收](../../../docs/plans/dmg-md-v1.0-development-workflow.md#发布验收)

## Comments

2026-12-02，Codex 认领。基于集成分支 `ac6c916`，在独立工作树实测空目录无 GPU 的帮助与版本、普通模拟入口、MPI 探针和失败时的退出码。

2026-12-03，维护者批准提交。验证基线为 `ac6c916`，实测候选的运行时源码摘要为 `57a0b48358ca5447caaeb0655c5c26741ce7ac9120ef6c43580665010db76c43`。原始记录在 `~/DMG-MD-Project/scratch/ticket22-cli-20261202/`。[登录节点与计算节点用法](../../../docs/operations/deployment.md#cli-identity)
