# 04: 统一长短程参考并恢复 100 步 smoke

Status: completed-by-agent

Blocked by: None (can start immediately)

## 交付内容

长短程数值参考采用普通 GPUMD 5.9.1 的同一提交和二进制身份。维护者可从原始校准、重启边界和首份 smoke 结果复核这次迁移。

## 验收条件

- [x] 记录旧锁 `9d23496e`、目标 `11ba6fb` 和两者登记的二进制 SHA-256。引用 2026-11-20 的短程逐字节对照，审阅改读 17 位有效数字 `restart.xyz` 的边界差异。90 个确定性模型沿用现有哈希，旧二进制的历史输出可追溯。
- [x] 在迁移候选清单中使长短程同时指向 `11ba6fb` 及短程清单的完整二进制哈希。以提交或哈希不符的负例验证身份拒绝。保留原有数值容差、重启边界比较方式和旧锁、旧产物的可追溯记录。
- [x] 在 L20 用 `11ba6fb` 重跑 30 次短程校准并交付新的 `calibration.json`。记录参考重复误差，若未远小于冻结容差，停止并报告原因。核对新参考及候选的短程 golden 后才进入 smoke。
- [x] 按清单跑碳、水、BaTiO₃-ZBL 的 NVE 和 NVT Berendsen，各 100 步，种子 0、P=1、HostStaged。核对 smoke 的派生短例、输出和退出码。在干净作业目录可按记录的命令、候选与参考哈希重放。
- [x] 将校准和 smoke 证据交给 20。旧参考归档安排在新版校准、smoke、nightly 均通过之后。将今后升级的短程逐字节比较、长短清单同次更新和逐级复验步骤写入长程说明。

## 验收结果

2026-11-27 在 L20 完成验证，2026-11-30 维护者确认代码并批准提交。源码基线 `baa23b3`，送审补丁 SHA-256 为 `dfa3d8d356b5b9684d51c3a06162433d63c6d670982b90697df928f633498080`。以下路径均相对于 L20 的 `../scratch/long-reference-smoke-20261127/`。

1. 旧普通 GPUMD 提交 `9d23496e41319b9e2af5221a7df6285387401d1e`，二进制 SHA-256 为 `3ab365cc8fccdb979697d5a9b28ff9fe1cb14c89d1e08d2063ac1e5b7786e414`。新提交 `11ba6fbdb4d71b2cdb351b39972fa057521585b3`，二进制 SHA-256 为 `6ab97ed2de95591fd8d2f6e7c86568bc658d8c97b038aa67e0fa2a8e79b9510b`。20 个 golden 中有 15 个逐字节一致，3 个 restart 改为 17 位精度，2 个水体系续跑输出随输入变化。新参考读旧 restart 时，三份续跑输出均与旧结果逐字节一致。[11 月 20 日对照](../../../docs/status/validation/baseline-results.md#l20-baseline-20261120)及 `checks/restart-history.json`。
2. 长短清单同锁，错提交和错哈希各自触发拒绝，90 个基础模型哈希、容差及重启边界比较方式沿用原值。见 `checks/locks-and-models.log` 和[身份回归测试](../../../tests/long_nve/test_long_nve.py)。
3. 新校准原件在 `calibration/tests/baseline/calibration.json`，逐项复核在 `checks/calibration-audit.json`。30 轮共比较 105,705 个数值，重复误差为 0。参考和最终候选的短程 golden 各通过 4/4。见 `nep4-only/goldens/`。
4. 7/7 个用例、70 个阶段两次均首次通过，退出码均为 0，两次的 158 份科学输出逐字节一致。两份审计在 `nep4-only/smoke/audit.json` 和 `nep4-only/smoke-replay-NvFLECZJ/audit.json`。用 `nep4-only/replay-smoke.sh` 可核对二进制并从空目录复跑。见[各体系的步数和重启范围](../../../docs/status/validation/baseline-results.md#l20-smoke-20261127)。
5. 工单 20 的 `nep4-only/handoff-20.json` 记录两侧身份、清单、校准、两次 smoke 和输出哈希。旧校准和 golden 保留至四卡 nightly 通过。[今后升级参考的步骤](../../../tests/long_nve/README.md#升级数值参考)。

## 依据

[V1.0 验收规格，用户故事 13、19、20](../../v1-release-readiness/spec.md) · [决策 02 长短程 GPUMD 参考迁移](../../v1-release-readiness/issues/02-long-regression-reference.md#answer) · [长程 profile 与矩阵](../../../tests/long_nve/README.md) · [短程 golden 与参考身份](../../../tests/baseline/README.md)

## Comments

2026-11-27，Codex 认领本工单。实施基线为 `baa23b3`，从新旧参考身份、30 轮校准和短程 golden 开始验证。

2026-11-27，30 轮校准的 105,705 个数值比较最大绝对差为 0，GPUMD 和 DMG-MD 两侧短程 golden 各通过 4/4。首次完整 smoke 退出码为 1。GPUMD 5.9.1 在 `carbon_nep5` 的参考静态阶段两次拒绝冻结的 NEP5 势。其余六例从空目录一起复跑通过，150 份科学输出与先前作业逐字节相同。冻结 NEP5 候选与 NEP4 母势参考的独立诊断通过原静态和 10 步门槛，此项对照方式待维护者确认。工单 20 的 nightly 仍以完整 smoke 通过为前置条件。

L20 证据根为 `../scratch/long-reference-smoke-20261127/`。新校准在 `calibration/tests/baseline/calibration.json`，首次完整 smoke 在 `smoke/run-nNGUftGy/`，六例重放在 `diagnostics/six-cases/`，NEP5 诊断在 `diagnostics/carbon-nep5-equivalence/`。证据根的 `replay-smoke.sh` 核对二进制身份后从空目录重放完整清单。

2026-11-27，维护者决定移除 DMG-MD 对 NEP5 和 NEP5-ZBL 的支持，并把碳短例改回冻结的 NEP4 碳势。双方直接读取同一份势文件。新候选通过全部 7 个 smoke 用例，70 个阶段均首次成功。复核 158 份科学输出，其中其余六例的 150 份与改动前逐字节一致。两种完整的旧势在新候选单卡及四卡上共 6 次被拒绝，均未产生科学输出。

工单 20 的交接清单在 `../scratch/long-reference-smoke-20261127/nep4-only/handoff-20.json`，记录本次候选、普通 GPUMD、校准、smoke 和重放入口。待维护者审阅代码后更新正式文档及工单状态。

2026-11-30，维护者确认代码并授权提交。重建候选与送审二进制逐字节一致，完整 CTest 再次通过 45/45，跳过 0 项。日志在 `nep4-only/checks/ctest-closeout-20261130.log`。正式兼容范围、回归操作和验收记录已更新，工单 20 可按交接清单安排四卡 nightly。
