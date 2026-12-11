# 06: 三材料代表性 NPT 性能评估

Status: completed-by-agent

Blocked by: 03

## 目标

在封板后的 V1.0 候选二进制上，以可控的机时（总计 10–20 GPU·小时，1–2 天内完成）产出清晰、可复现的公开碳、水、FCC 铜百万原子 NPT 代表性性能对比与自身强扩展报告。

## 验收条件

- [x] 控制总机时在 10–20 GPU·小时内；每组测试固定 GPU/NUMA 绑定，核对各引擎实际二进制版本、后端标记与所用卡数。
- [x] 对所有可比格给出实测墙钟、稳态步时、加速比/对比倍率与离散度；不可比或显存受限格如实注明原因。
- [x] 生成一份人类易读的汇总报告（含核心汇总表、关键观察与原始日志索引），不设人为最低倍率门槛，如实呈现现状。

## Comments

- 2026-12-10 ~ 2026-12-11: 在 `szlab-l20-2`（独占 4 × L20）完成三材料（碳 101.6 万 / 水 122.2 万 / FCC 铜 120.7 万原子）× 四引擎 × P=1/2/4 × SCR/Berendsen 共 51 格 × 3 次重复（153 个作业，200 步预热 + 1,000 步稳态计时），总机时约 8–10 GPU·h，全部 `rc=0`。
- 汇总报告已写入 `docs/status/performance/v1.0-representative-npt-report.md`，原始结果归档于 `szlab-l20-2:~/DMG-MD-Project/scratch/ticket06-bench-20261210/benchmark-results.json`。
  - Carbon SCR (ms/step): DMG-MD P=1/2/4 = 259.89 / 97.84 / 53.53 (S=4.86x)，4 卡比 GPUMD 5.9.1 (66.89) 快 1.25x，比 WPE 单卡 (65.45) 快 1.22x；Ber P=4 (53.59) 与 LAMMPS P=4 (52.25) 持平。
  - Water SCR (ms/step): DMG-MD P=1/2/4 = 98.73 / 89.11 / 64.18 (S=1.54x)，慢于 GPUMD 5.9.1 P=4 (26.78) 与 LAMMPS Ber P=4 (20.50)。
  - Copper SCR (ms/step): DMG-MD P=1/2/4 = 89.10 / 52.84 / 34.98 (S=2.55x)，达 GPUMD 5.9.1 P=4 (29.43) 的 84%。
