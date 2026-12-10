# 02: 实现单卡 EAM/alloy 势（C3）

Status: completed-by-agent

Blocked by: 01

## 目标

让用户能在单卡上使用 GPUMD 三行包装头 + setfl 势表运行纯 Cu 与 CuNi 模拟，并在势表损坏或邻居数溢出时给出明确诊断。

## 验收条件

- [x] 正确解析三行包装头、setfl 网格与元素映射；纯 Cu 与 CuNi 的密度、嵌入能、对势、插值及边界处理与锁定参考（GPUMD 5.9.1）一致。
- [x] 纯 Cu 和 CuNi 分别完成静态逐原子能量、力、virial 与短轨迹对照（覆盖元素顺序和变盒后邻居更新）。
- [x] 覆盖缺失/截断势表、非法表长、邻居恰满与邻居溢出测试：恰满结果正确，溢出时在求力前报错退出而不使用残缺邻居表。
- [x] 提供可直接运行的单卡 EAM/alloy 示例，并明确区分 Cu/CuNi 的 EAM 示例与 FCC 铜 NEP4-ZBL 性能算例。

## Comments

- 2026-12-10: 实现单卡 EAM/alloy 势（`src/gpumd_compat/eam_alloy.cuh`、`src/gpumd_compat/eam_alloy.cu`）与 setfl 完整表校验（`src/model_parser.cpp`、`tests/unit/test_potential_inputs.py`）。
- 2026-12-10: L20 上对照锁定参考 GPUMD 5.9.1 运行 `tests/classical/run_eam_alloy_validation.py` 全部通过：
  - `pure_Cu:static`: `dU=3.570e-06`, `dP=1.540e-07`, `max_dF=4.470e-07`, `max_dPE=7.153e-07`, `max_dVir=7.532e-07`；20 步 NPT 变盒 `max_dT=1.360e-06`, `max_dU=6.200e-06`, `max_dPos=1.874e-08`。
  - `CuNi_alloy:static`: `dU=6.900e-06`, `dP=6.026e-08`, `max_dF=2.384e-07`, `max_dPE=7.153e-07`, `max_dVir=4.768e-07`；20 步 NPT 变盒 `max_dT=3.200e-07`, `max_dU=9.300e-06`, `max_dPos=4.212e-09`。
  - `exact_capacity=86`: `dU=3.100e-05`；`overflow_cap=85`: 非零退出（`rc=1`），无任何 `thermo.out` 数值行输出，报明确溢出诊断。
- 2026-12-10: 新增 `examples/eam_alloy_cuni` 单卡示例并完成实测通过。
