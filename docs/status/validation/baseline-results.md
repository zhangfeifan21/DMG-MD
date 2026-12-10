# GPUMD 短程数值基线

<a id="baseline-20260909"></a>
## 单卡回归范围

回归覆盖小盒静态求值、大盒短 NVE、含 ZBL 的边界，以及多段 NVT 和重启。两侧使用相同输入核对输出结构和物理量。[字段与容差](../../../tests/baseline/manifest.json)

<a id="l20-baseline-20261120"></a>
## 2026-11-20 GPUMD 5.9.1 与候选工作树

当日在 NVIDIA L20 上，用 Release/sm_89、CUDA 12.9.86 和普通 GPUMD 5.9.1（`11ba6fb`）重新生成短程 golden。三个 restart 改用 17 位有效数字，续跑段的 thermo 和轨迹随输入精度改变。其余 15 个科学输出逐字节一致；将旧 restart 输入新参考时，续跑输出仍与旧 golden 一致。

`0e8360f` 加工作树修改的候选和新版普通 GPUMD，各通过 4/4 项。manifest 记录实际参考二进制身份。下列命令中的 `GOLDEN_GPUMD` 指向该次数值基线布局中的参考程序。[短程自检的路径要求](../../../tests/baseline/README.md)

```bash
source ../env/md-mpi.sh
python3 tests/baseline/run_baselines.py --reference "$GOLDEN_GPUMD" --device 0
python3 tests/baseline/run_baselines.py --candidate ./build/dmg-md --device 0
```

输入、参考身份和容差见[基线配置](../../../tests/baseline/manifest.json)。

<a id="l20-long-nve-reference-gate-20261120"></a>
<a id="l20-smoke-20261127"></a>
## 2026-11-27 长短程参考统一与单卡 smoke

长、短程清单共用普通 GPUMD 5.9.1 提交 `11ba6fbdb4d71b2cdb351b39972fa057521585b3`，可执行文件 SHA-256 为 `6ab97ed2de95591fd8d2f6e7c86568bc658d8c97b038aa67e0fa2a8e79b9510b`。候选为源码基线 `baa23b3` 加工单 04 的实现，Release/sm_89 二进制 SHA-256 为 `ae6b39de19f9b44b86dbe0fd7f77b59481f6a06348f6f950de1f3b8097c7ade1`。运行器核验全部 90 个模型哈希。分别代入错误的提交和二进制哈希，两项均在轨迹启动前被拒绝。

| L20 检查 | 结果 |
| --- | --- |
| 参考重复性 | 30 轮、每轮 4 个用例和 5 个阶段。13 类物理量共 105,705 次比较，最大绝对差及有定义的最大相对差均为 0。600 份科学输出逐字节匹配 golden。校准原件 SHA-256 为 `5b75a8766ce97ed3d502441cba1e5843af20a81da6f7ae01624a5b58217a40f2` |
| 短程 golden | 参考自检 4/4，候选按冻结容差通过 4/4 |
| 单卡 HostStaged、种子 0 | 碳、水、BaTiO₃-ZBL 各运行 NVE 100 步、Berendsen NVT 平衡 20 步后采样 100 步。三套 50 + 50 步重启和每个方向各两帧的构型回放通过。四个短例各完成静态和 10 步轨迹 |
| 独立重放 | 两个空目录各运行七例，均退出 0。每次 70 个阶段首次通过，两次的 158 份科学输出逐字节一致 |
| 势兼容 | 两侧直接读取同一冻结 NEP4 碳势。碳短例的 8 份输出与碳主例对应输出逐字节相同。NEP5 和 NEP5-ZBL 在 P1/HostStaged、P4/HostStaged、P4/CudaAware 共 6 次均在输入阶段退出，科学输出数为 0 |

216 原子 NEP4 碳的 19 次 NPT 执行包含一次单卡 Berendsen 与 GPUMD 对照，以及 6 对固定种子的 SCR 重复运行。局部 NPT 的 Berendsen 和 SCR 势变体各通过 60 个组合。恒温器专项通过 30 个配置，MPI 域分解通过 64 个组合。

从仓库根目录复跑 smoke 时，将 `CANDIDATE` 和 `GOLDEN_GPUMD` 指向上列二进制，将 `RESULT_ROOT` 指向新建的空目录。升级参考的顺序见[长程操作说明](../../../tests/long_nve/README.md#升级数值参考)。

```bash
source ../env/md-mpi.sh
TMPDIR="$RESULT_ROOT" python3 tests/long_nve/run_long_nve.py \
  --candidate "$CANDIDATE" --reference "$GOLDEN_GPUMD" --profile smoke \
  --devices 0 --keep-work --ui plain --report "$RESULT_ROOT/smoke.json"
```

工单 20 接收校准原件、两次 smoke 的原始检查点与逐文件哈希，负责四卡 nightly 及其通过后的归档。L20 的 P1/P2/P4 release 和工单 21 的完整八卡 release 分别验收。[工单 04 的证据位置](../../../.scratch/v1-release-implementation/issues/04-long-reference-smoke.md#验收结果)

<a id="l20-force-interface-20261203"></a>

## 2026-12-03 全系统求力接口回归

候选基于 `979ca1c61522` 和工单 15 的四文件补丁，在单节点 L20 以 Release、sm_89 构建。候选二进制 SHA-256 为 `5e9cafceae145894f2f86717e088bd768c311f0585bef1a44e630c4bcac924a2`。短程和长程参考均为普通 GPUMD 5.9.1 的 `11ba6fbdb4d71b2cdb351b39972fa057521585b3`，二进制 SHA-256 为 `6ab97ed2de95591fd8d2f6e7c86568bc658d8c97b038aa67e0fa2a8e79b9510b`。[工单验收与原始证据](../../../.scratch/v1-release-implementation/issues/15-c0-nep-force-interface.md)

单卡短程 golden 通过 4/4，100 步 smoke 通过 7/7 个配置。表内给出各运行器按原清单逐字段比较得到的最大绝对差。NHC、BDP 以及局部域分解、变盒和跨卡重启分别按原合同验证。

| 物理量 | 短程 golden | 100 步 smoke |
| --- | ---: | ---: |
| 能量、力、晶格、温度、热力学应力 | 0 | 0 |
| 逐原子 virial | 1.776e-15 | 0 |
| 位置 | 0 | 7.105e-15 |
| 速度 | 1.735e-18 | 2.776e-17 |
| restart 位置 | 0 | 0 |
| restart 速度 | 8.674e-19 | 6.939e-18 |

在已加载 MPI/CUDA 环境的仓库根目录，令 `candidate` 和 `reference` 指向上述二进制，`report` 指向本次 smoke 的输出 JSON。两条单卡命令如下。

```bash
python3 tests/baseline/run_baselines.py --candidate "$candidate" --device 0 --keep-work
python3 tests/long_nve/run_long_nve.py --candidate "$candidate" --reference "$reference" --profile smoke --devices 0 --keep-work --ui plain --report "$report"
```

<a id="l20-potential-input-20261209"></a>
## 2026-12-09 势输入诊断与单卡 NEP 短程回归

工单 16 候选基于 `047e409`，可执行文件 SHA-256 为 `21db6e72f7334966492c01e658b8f62aa81561b1fd63ce41bd4b2892e22a284f`。L20 上的 45 项 CPU 测试和 3 项设备 CTest 全部通过，跳过 0 项。实测普通 GPUMD `11ba6fb` 的 `potentials/lj/Ar_10A.txt` 和 `potentials/eam/CuNi.eam.alloy`，两者均能识别，程序在积分前报告相应求力实现待交付。23 个命令行用例逐项检查了输入、退出码、诊断和作业目录。

4 个单卡短程 NEP 作业全部通过冻结的 GPUMD golden。能量、力、温度、晶格、位置和重启位置的最大绝对差均为 0。速度为 1.735e-18 Å/fs，重启速度为 8.674e-19 Å/fs，逐原子 virial 为 1.776e-15 eV。[基准输入与比较方法](../../../tests/baseline/README.md)

在已加载 MPI/CUDA 环境的源码根目录执行下列命令，`build` 指向候选构建目录。可用单卡编号按站点选择。

```bash
ctest --test-dir "$build" --output-on-failure
python3 tests/baseline/run_baselines.py --candidate "$build/dmg-md" --device 0 --keep-work
```

<a id="l20-restart-velocity-20261210"></a>
## 2026-12-10 碳体系单卡写出与四卡续算

L20 上的 24,576 原子碳体系使用种子 0。DMG-MD 以 HostStaged 单卡运行 5,000 步，写出自己的重启文件，再以四卡读回并续算 5,000 步。普通 GPUMD 5.9.1（`11ba6fb`）读回自己写出的文件。按冻结清单比较续算边界及其后 50 个能量采样点。两次 DMG-MD 运行使用相同的初态、势、参考和漂移上限。[重启速度换算](../../standards/compatibility-matrix.md#63-restartxyz)

| 对照量 | 修复前 | 修复后 |
| --- | ---: | ---: |
| 单卡重启文件与 GPUMD 逐字节相同 | 否 | 是 |
| 每原子总能量与 GPUMD 不同的采样点 | 20/51 | 0/51 |
| 能量漂移绝对斜率，eV/(原子·fs) | 2.393804 × 10⁻¹¹ | 1.187754 × 10⁻¹¹ |

GPUMD 的斜率为 1.187754 × 10⁻¹¹，原验收上限为 1.484693 × 10⁻¹¹ eV/(原子·fs)。修复后的候选通过本例、4/4 个单卡短程 golden、7/7 个 smoke 配置及当前构建注册的 33/33 项 CTest，跳过 0 项。短程 golden 中重启速度的最大绝对差为 0。

受验代码基于 `2ba4820`，候选程序 SHA-256 为 `1167b976d68c2c7771f6fb26583463d8c8bf7bea20f24a30ddb7cb52495d11de`。原始结果保存在 L20 的 `~/DMG-MD-Project/scratch/ticket20-restart-20261210/`。其中 `red.json` 和 `green.json` 记录两次定向复验，`logs/preflight.json` 记录参考和模型身份，`smoke/report.json` 和 `logs/ctest.log` 记录其余已通过的回归。完整四卡矩阵由[工单 20](../../../.scratch/v1-release-implementation/issues/20-long-nightly-four-gpu.md)单独登记。
