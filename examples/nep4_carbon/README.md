# NEP4 碳示例（支持单卡与 2 卡局部域分解 NPT）

本示例提供 4,608 原子金刚石碳（6×16×6 晶胞，长轴 `Ly = 57.12 Å`）及公开 NEP4 碳势文件（`nep_C.txt`），默认运行 50 步 300 K / 0 GPa 的 SCR NPT 模拟。

## 单卡运行

```bash
source ~/DMG-MD-Project/env/md-mpi.sh
CUDA_VISIBLE_DEVICES=0 ../../build/dmg-md
```

## 2 卡局部域分解运行（自动启用 `affine` 局部 NPT）

```bash
source ~/DMG-MD-Project/env/md-mpi.sh
CUDA_VISIBLE_DEVICES=0,1 mpirun --bind-to none -np 2 ../../build/dmg-md
```

在日志中可见 `DMGMD_DOMAIN mode=local-domain` 与 `DMGMD_DOMAIN_NPT mode=affine`。
