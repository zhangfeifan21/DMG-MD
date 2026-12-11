# DMG-MD V1.0 示例集

本目录包含三类势的开箱即用示例，势文件均已随示例附带（无需额外下载即可在单节点 L20 复现）：

| 目录 | 势类型 | 体系 | 支持卡数 | 备注 |
| --- | --- | --- | --- | --- |
| `nep4_carbon/` | `nep4` | 4,608 原子金刚石碳 | 单卡 / 2 卡局部 NPT | 默认启用 `affine` 局部 NPT；势文件来自 GPUMD 公开碳势 |
| `lj_ar/` | `lj` | 256 原子 FCC Ar | 仅单卡 | GPUMD 元素对未平移截断 LJ |
| `eam_alloy_cuni/` | `eam/alloy` | 256 原子 FCC CuNi | 仅单卡 | GPUMD 三行包装头 + setfl 势表（区别于百万原子 FCC Cu 的 NEP4-ZBL 性能算例） |
