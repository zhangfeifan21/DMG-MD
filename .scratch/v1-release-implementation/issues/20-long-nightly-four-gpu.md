# 20: 恢复四卡 10,000 步 nightly

Status: ready-for-agent

Blocked by: 04

工单 04 已完成。校准原件、参考与候选的 SHA-256、两次单卡 smoke 和空目录重放入口见[04 验收结果](04-long-reference-smoke.md#验收结果)。

## 交付内容

交付 L20 四卡长程 nightly 的完整覆盖表。用 04 已校准且通过 smoke 的同锁参考运行，在 nightly 通过后归档旧结果，并另交 L20 截至 P4 的 release 覆盖表。

## 验收条件

- [ ] 使用 04 的普通 GPUMD 5.9.1 `11ba6fb` 和对应二进制 SHA-256。独占 4 × L20，核对候选、模型哈希和通信探针。按 nightly 几何及种子 0 运行碳、水、BaTiO₃-ZBL，NVE 与 `nvt_ber` 各 10,000 步。
- [ ] 覆盖 P=1、2、4 和 HostStaged、CudaAware，核对清单所要求的单卡全体系、各多卡局部分派与每个原子唯一归属。记录每项的完成步数、输出和退出码。
- [ ] 按既有清单审核能量漂移、热力学/结构统计、双向同构型回放及相应跨 rank restart，并执行清单中的短程兼容派生例。保留原始检查点和汇总，失败项能按同一冻结输入独立复跑。
- [ ] 交付完整 nightly 的覆盖表、实际版本、阈值和判定。校准、smoke、nightly 均通过后，将旧 `9d23496e` 校准与产物移入服务器的 `archive/gpumd-9d23496e/`，忽略归档目录并停止跟踪旧产物。当前基线文档登记新参考，兼容源码出处、势来源和独立冻结测试按原身份追溯。
- [ ] nightly 通过后按 release 清单在 L20 单独跑 P=1/2/4、种子 0 至 4 和双后端，记录实际步数、输出和任何缺项。将 nightly 与截至 P4 的 release 两份记录交给 21。完整八卡 release 在同一台八卡机重新覆盖 P=1/2/4/8。

## 依据

[V1.0 验收规格，用户故事 2、6、7、13、19、20](../../v1-release-readiness/spec.md) · [长程 profile 与矩阵](../../../tests/long_nve/README.md) · [冻结 golden 与误差约定](../../../docs/standards/golden-test-standard.md) · [决策 02 长短程参考迁移](../../v1-release-readiness/issues/02-long-regression-reference.md#answer) · [决策 05 八卡发布站点](../../v1-release-readiness/issues/05-eight-gpu-release-site.md#answer)

## Comments

2026-12-03，Codex 认领。核对 04 交接身份与 nightly 清单，四卡独占后运行。

2026-12-03，已核验 04 交接的 13 份文件及三个 profile 的 90 项模型哈希。确认新旧 golden 各 20 个文件的注册身份，15 个逐字节相同。旧校准和 golden 保留原位。11:26 左右，独占四张 L20 启动 10,000 步 nightly，种子 0，P1/P2/P4、双后端。实测候选 SHA-256 为 `5e9cafceae145894f2f86717e088bd768c311f0585bef1a44e630c4bcac924a2`。独立日志、检查点和归档清单在 `~/DMG-MD-Project/scratch/ticket20-nightly-20261203/`。

2026-12-03，nightly 在碳体系 HostStaged 单卡到四卡重启的能量漂移斜率绝对值处退出，候选 2.393804 × 10⁻¹¹、GPUMD 非劣上限 1.484693 × 10⁻¹¹ eV/(原子·fs)。该直接比较按冻结清单保留失败判定。工单 09 的 L20 方案 C 仅修订三材料 SCR 验收。日志与检查点留在本单证据目录。

2026-12-10，维护者确认重启速度写出修复。L20 重现了上条记录的碳体系失败。换算顺序与冻结参考对齐后，单卡重启文件与 GPUMD 字节一致，四卡续算的 51 个能量点全部一致，漂移通过原上限。单卡 golden 4/4、smoke 7/7、CTest 33/33 通过。四卡 10,000 步 nightly 于北京时间 10:54 启动，待矩阵完整结果后逐项验收。源码工作树为 `~/DMG-MD-Project/scratch/ticket20-restart-20261210/src`，分支为 `work/ticket20-restart`。该作业仍从这棵树读取脚本，作业结束并确认续跑需求后清理。原始结果在同级 `nightly/`。[重启修复验证记录](../../../docs/status/validation/baseline-results.md#l20-restart-velocity-20261210)
