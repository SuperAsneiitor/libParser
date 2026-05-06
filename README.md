# libParser

用于解析 Liberty (`.lib`) 文件中的时序弧（timing arc），并根据输入的 `transition` 与 `fanout_load` 对 `cell_rise` / `cell_fall` 二维表进行双线性插值计算。

## 功能说明

- 顺序解析 `.lib` 中的 `cell -> pin -> timing` 结构
- 提取每条 timing arc 的：
  - `cell`
  - `related_pin`（输入 pin）
  - `to_pin`（输出 pin）
  - `sdf_cond`（若存在）
  - `cell_rise`
  - `cell_fall`
- 按公式计算指定点插值（文档要求）：

```text
x01=(x0-x1)/(x2-x1)
x20=(x2-x0)/(x2-x1)
y01=(y0-y1)/(y2-y1)
y20=(y2-y0)/(y2-y1)
T00=x20*y20*t11+x20*y01*t12+x01*y20*t21+x01*y01*t22
```

- 支持输出全量结果或按条件过滤结果

## 环境要求

- Python 3.8+
- 无第三方依赖（仅标准库）

## 使用方法

脚本文件：

- `lib_timing_parser.py`

### 1) 交互输入模式

不传 `--transition` 与 `--fanout-load` 时，程序会提示输入：

```bash
python lib_timing_parser.py --lib .\input\asap7sc7p5t_AO_LVT_SS_nldm_211120.lib
```

### 2) 命令行参数模式

```bash
python lib_timing_parser.py ^
  --lib .\input\asap7sc7p5t_AO_LVT_SS_nldm_211120.lib ^
  --transition 10 ^
  --fanout-load 1.0 ^
  --output .\timing_results.csv
```

## 可选过滤参数

- `--filter-cell`：仅保留指定 cell
- `--filter-from-pin`：仅保留指定 related pin
- `--filter-to-pin`：仅保留指定输出 pin

示例（精确到一条 arc）：

```bash
python lib_timing_parser.py ^
  --lib .\input\asap7sc7p5t_AO_LVT_SS_nldm_211120.lib ^
  --transition 10 ^
  --fanout-load 1.0 ^
  --filter-cell A2O1A1Ixp33_ASAP7_75t_L ^
  --filter-from-pin A1 ^
  --filter-to-pin Y ^
  --output .\timing_results_exact_arc.csv
```

## 输出 CSV 字段

- `cell`
- `related_pin`
- `to_pin`
- `sdf_cond`（不存在时为空）
- `cell_rise`
- `cell_fall`

## 说明

- 当输入 `transition` / `fanout_load` 超出索引范围时，当前实现按边界区间处理（夹到两端区间进行计算）。
- 示例 cell/arc 可通过以下参数设置：
  - `--example-cell`
  - `--example-from-pin`
  - `--example-to-pin`
