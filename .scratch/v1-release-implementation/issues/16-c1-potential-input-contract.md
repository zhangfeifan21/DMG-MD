# 16: C1 统一势输入与诊断

Status: completed-by-agent

Blocked by: 15

直接前置工单为[15 C0 统一求力接口并保持 NEP 兼容](15-c0-nep-force-interface.md)。

## 交付内容

用户用同一条 potential 声明载入支持的势，程序按势头和元素顺序分派，对格式错误或尚无实现的势给出可操作的启动诊断。

## 验收条件

- [x] 从实际输入核对 NEP、LJ 和 EAM/alloy 势头识别、元素数和顺序。已实现的 NEP 正常运行。已识别但尚无求力实现的类型获得明确诊断，后续 C2、C3 可复用同一输入格式。
  - 实测普通 GPUMD 的 Ar LJ、CuNi EAM/alloy 文件。元素编号遵循势头顺序，EAM/alloy 的 setfl 第 4 行须与首行一致。两类势均在首步前报告求力尚未实现。NEP 正例见第 4 项。
- [x] 只有 EAM/alloy 接受可选最大邻居数。无参数取 400，接受 1 和 1024 两个边界。0、1025、非整数、额外参数以及给其他势指定该参数的作业均报告具体错误。
  - 命令行用例核对了默认值 400、边界值 1 和 1024，并检查了越界、非整数、多余参数及其他势指定最大邻居数时的诊断。
- [x] 用缺项、重复元素或字段、多余或未知 token、结构元素无法映射和未知势头覆盖负例。记录用户输入、错误位置或条件、退出码及首步前的行为。
  - 23 个命令行用例逐例核对输入、错误位置或条件、退出码 1 及首步前的输出。原始记录为 `logs/input-contract.log`。
- [x] 在已实现势上复跑正例，保留原有元素顺序、输出精度和 NEP 短程兼容性，交付正反例清单与可复现命令。
  - 候选通过 45 项 CPU 和 3 项设备 CTest，零跳过。单卡 NEP 短程 golden 通过 4/4。能量、力及重启位置最大绝对差为 0。[复跑命令与差异](../../../docs/status/validation/baseline-results.md#l20-potential-input-20261209)

## 依据

[V1.0 验收规格，用户故事 13、14、15、16](../../v1-release-readiness/spec.md) · [C0–C5 力场验收](../../../docs/plans/dmg-md-v1.0-development-workflow.md#力场开发卡) · [短程 golden 与参考身份](../../../tests/baseline/README.md)

## Comments

2026-12-08，Codex 认领。前置工单 15 已完成。独立源码工作树为 `~/DMG-MD-Project/scratch/ticket16-c1-20261208/src`，分支为 `work/ticket16-c1`，集成仓库为 `~/DMG-MD-Project/DMG-MD`。构建、输入和运行证据保存在外层同名目录。

2026-12-09，维护者确认提交。代码基点为 `047e409`，受验候选程序 SHA-256 为 `21db6e72f7334966492c01e658b8f62aa81561b1fd63ce41bd4b2892e22a284f`。原始日志在 L20 的 `~/DMG-MD-Project/scratch/ticket16-c1-20261208/logs/`。后续工单 17、18 沿用此输入和元素映射。
