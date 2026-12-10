# 三材料 SCR 独立先导

[工单 09](../../.scratch/v1-release-implementation/issues/09-three-material-scr-validation.md) 按 L20-C-v2 为碳、水和铜各生成 10 个工况、24 项同种子同步长的均温、均压、平均体积比较。运行 `python3 tests/npt/three_material_scr_design.py --material water` 查看水的配置和容差。加 `--protocol L20-C` 可重放旧版 32 项方案，`--legacy-pilot` 单独重放历史 103 项先导。批准采信的均值分项保留旧区间；新一批水采样须另行登记和授权。[三材料判定](../../docs/status/validation/npt-validation.md#scr-three-material-20261209)

以下命令复现旧先导。作业需要空闲的 GPU，每条链使用新目录。先导原始证据与正式采样分开保存。

```bash
source ../env/md-mpi.sh
inputs="$PWD/../scratch/public-inputs-20261125/water-continuation-20261127/accepted-inputs"
work="$PWD/../scratch/three-material-scr-example"
gpu=$(nvidia-smi --query-gpu=uuid --format=csv,noheader | head -1)
gpumd=/opt/envdeploy/apps/gpumd/5.9.1/bin/gpumd
pilot=tests/npt/three_material_scr_pilot.py
python3 tests/npt/three_material_scr_design.py --legacy-pilot
```

历史先导设计列出每材料的 17 个工况、103 项比较及各自参考。以下三条命令以碳为例。第一条运行普通 GPUMD 单卡 SCR 先导。第二条从这条先导的体积估计值出发，在 99% 定容盒中以 BDP 测压。第三条在两张卡上运行 DMG-MD 的半步长 SCR 先导。独立链应各用不同种子。

```bash
python3 "$pilot" --material carbon --group base-gpumd --inputs "$inputs" \
  --binary "$gpumd" --devices "$gpu" --base-steps 512 --base-stride 4 \
  --output "$work/carbon/base-gpumd"

python3 "$pilot" --material carbon --group nvt-0.99 --inputs "$inputs" \
  --binary "$gpumd" --devices "$gpu" --base-steps 256 --base-stride 4 \
  --center-pilot "$work/carbon/base-gpumd" --output "$work/carbon/nvt-0.99"

pair=$(nvidia-smi --query-gpu=uuid --format=csv,noheader | head -2 | paste -sd,)
python3 "$pilot" --material carbon --group half-p2-HostStaged-affine --inputs "$inputs" \
  --binary "$PWD/build/dmg-md" --devices "$pair" --base-steps 16 --base-stride 1 \
  --seed 210001 --output "$work/carbon/half-p2-HostStaged-affine"
```

`--base-steps` 和 `--base-stride` 以材料基准步长计数。半步长作业自动加倍步数、输出步距和阻尼步数。程序复核冻结输入，检查输出行数、各 rank 的 GPU、通信后端和局部求力分派。普通 GPUMD 使用已锁定的 L20 5.9.1 二进制，CUDA-GDB 在 SCR 或 BDP 随机数初始化时读取时钟返回值的低 32 位。实际种子、退出码和耗时保存到每个作业的 `pilot.json`。

定容先导用普通 GPUMD 单卡 SCR 轨迹选初始中心体积。分别对温度、压力、体积和体积平方偏差寻找保留段 ESS 最大的起点，从四者最晚者起取平均体积。固定盒保留长宽比，按体积比的立方根同步缩放盒与坐标，继承冻结快照中的速度。每份 thermo 均核对固定体积。历史定容结果用于模型与状态诊断。方案 C 正式比较采用固定的逐材料压力差界限。

完整短测批次按 `survey/<材料>/<SCR 工况>` 和 `reference-pilots/<材料>/<工况>` 保存。后者含一条独立的 `base-gpumd` 和三个 NVT 盒。复算命令检查各链身份、实际种子唯一性、原始序列以及中心记录，给出每条链增加 1 ps 时的机时估算。定容后半段压力、三种斜率和压力容差均为先导观测。原设计的 103 项功效估算按历史版本复算；方案 C 的正式采样设计另行确认。

```bash
evidence="$PWD/../scratch/three-material-scr-20261130"
python3 tests/npt/summarize_three_material_scr_pilot.py \
  --survey "$evidence/survey" --reference "$evidence/reference-pilots" \
  --output "$evidence/recomputed-pilot-summary.json"
```
