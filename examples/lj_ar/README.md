# 单卡 LJ 示例（FCC 氩）

本示例演示使用 GPUMD 元素对格式 LJ 势文件（`lj.txt`）在单卡上运行 256 原子 FCC Ar 的 100 步 NVE 模拟。

## 运行命令

```bash
source ~/DMG-MD-Project/env/md-mpi.sh
CUDA_VISIBLE_DEVICES=0 ../../build/dmg-md
```

## 数值复查命令

```bash
python3 ../../tests/classical/run_lj_validation.py --candidate ../../build/dmg-md --device 0
```
