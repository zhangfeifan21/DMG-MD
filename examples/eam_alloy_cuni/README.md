# 单卡 EAM/alloy 示例（CuNi 合金）

本示例演示使用 GPUMD 三行包装头 + setfl 势文件（`CuNi.eam.alloy`）在单卡上运行 256 原子 FCC CuNi 合金的 100 步 NVE 模拟。

> 说明：本示例为经典单卡 EAM/alloy（Cu/CuNi）功能示例，区别于百万原子 FCC 铜的 NEP4-ZBL 性能评测算例（`tests/npt/public_inputs/`）。

## 运行命令

```bash
source ~/DMG-MD-Project/env/md-mpi.sh
CUDA_VISIBLE_DEVICES=0 ../../build/dmg-md
```

## 数值复查命令

```bash
python3 ../../tests/classical/run_eam_alloy_validation.py --candidate ../../build/dmg-md --device 0
```
