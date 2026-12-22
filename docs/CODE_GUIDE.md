# 代码阅读与高级语法指南

这份指南配合源码中的中文文档字符串和行内批注使用。建议先理解数据怎样流动，再逐个查看函数；不要一开始就逐行死记所有 pandas 参数。

## 1. 推荐学习顺序

1. `scripts/prepare_data.py`：看 Parquet 构建入口怎样启动程序。
2. `src/config.py`：看路径、配置、JSON 和文件哈希等基础工具。
3. `src/data.py`：重点学习数据校验、清洗、关系拆分与 Parquet 读写。
4. `scripts/analyze.py`：看 Parquet 怎样传给分析层。
5. `src/analysis.py`：重点学习筛选、加权评分、聚合、相关性与报告导出。
6. `src/charts.py`：最后看统计结果怎样变成图形和 HTML。

在 PyCharm/VS Code 中，把鼠标放到函数名上通常就能看到文档字符串；也可以按住 Ctrl 点击函数名跳到定义。

## 2. 两条主链路

```text
Parquet 生成：
prepare_data.py
  -> prepare_data()
     -> load_config()
     -> file_hash()
     -> clean_frames()
        -> _check_ids()
        -> parse_list()
     -> to_parquet()
     -> _write_quality_report()

探索性分析：
analyze.py
  -> load_tables()
  -> export_analysis()
     -> filter_movies()
     -> score_prior()
     -> period_summary()/group_summary()/top_movies()
     -> correlation_frame()
     -> analysis_figures()
        -> 各图表函数
     -> export_html()
```

入口脚本保持很薄，真正的业务规则放在 `src` 中。这样做的好处是：测试可以直接调用函数，不必每次都启动命令行脚本。

## 3. 每个函数负责什么

### 3.1 `src/config.py`

| 函数/常量 | 作用 | 主要语法或功能 |
| --- | --- | --- |
| `ROOT` | 定位项目根目录 | `Path(__file__).resolve().parents[1]` |
| `load_config` | 读取 YAML 配置 | `with` 自动关文件、`yaml.safe_load` |
| `file_hash` | 分块计算文件 SHA-256 | `iter(lambda: ..., b"")`、二进制读取 |
| `write_json` | 写格式化 JSON | `json.dumps`、自动创建父目录 |
| `read_json` | 读 JSON 并转字典 | `Path.read_text`、`json.loads` |
| `version_id` | 生成数据版本号 | 固定键排序、字符串编码、哈希切片 |
| `processed_dir` | 返回处理后数据目录 | Path 的 `/` 路径拼接 |
| `assert_version` | 防止混用不同版本的数据 | 条件校验、主动 `raise` |

### 3.2 `src/data.py`

| 函数/类 | 作用 | 主要语法或功能 |
| --- | --- | --- |
| `DataValidationError` | 定义专门的数据错误类型 | 自定义异常、继承 `ValueError` |
| `parse_list` | 解析并验证 JSON 对象列表 | `try/except`、`raise from`、`all`、生成器 |
| `_check_ids` | 验证 ID 为正整数且唯一 | `coerce`、布尔掩码、`.loc` |
| `clean_frames` | 核心清洗并生成五张内存表 | `merge(validate=...)`、字典去重、列表推导式、向量化 |
| `prepare_data` | 构建 Parquet 和版本清单 | 字典推导式、SHA-256、`to_parquet` |
| `_write_quality_report` | 生成 Markdown 质量报告 | f-string、列表逐行拼接 |
| `load_tables` | 读取全部 Parquet | 泛型注解、字典推导式、`map(list)` |

五张表的关系：

```text
movies（一行一部电影）
  ├── movie_genres：一部电影可有多个类型
  ├── movie_countries：一部电影可有多个制片国家/地区
  ├── movie_directors：一部电影可有多个导演
  └── movie_cast：一部电影可有多个演员，一个演员也可有多部电影
```

关系表通过 `movie_id` 回连 `movies.id`。拆表的核心目的是避免把演员、类型、导演一次性交叉展开，造成电影行数成倍增加。

### 3.3 `src/analysis.py`

| 函数 | 作用 | 主要语法或功能 |
| --- | --- | --- |
| `filter_movies` | 多条件组合筛选 | `&`、`|`、`map(lambda ...)`、参数解包 |
| `scored` | 筛选有效评分电影 | 布尔 Series、`.loc` |
| `score_prior` | 计算全局评分均值 C | 条件索引、空值检查 |
| `add_weighted_score` | 计算贝叶斯加权评分 | `clip`、`fillna`、`where` |
| `top_movies` | 生成四类 Top k 榜单 | None 默认配置、多列排序 |
| `period_summary` | 年度/年代统计 | `groupby`、命名聚合、`attrs` |
| `group_summary` | 类型/人物通用聚合 | 多对一关联、`nunique`、索引连接 |
| `language_summary` | 复用通用聚合统计语言 | DataFrame 重命名和结构适配 |
| `decade_genres` | 年代×类型矩阵 | `pivot_table`、按轴对齐除法 |
| `correlation_frame` | 构造相关性分析数据 | `log1p`、正值筛选 |
| `export_analysis` | 编排并导出全部分析 | 局部导入、批量 CSV、Markdown/JSON/HTML |

### 3.4 `src/charts.py`

| 函数 | 作用 | 主要语法或功能 |
| --- | --- | --- |
| `style` | 统一图表样式 | 嵌套字典、条件表达式 |
| `bar_figure` | 通用横向条形图 | 稳定排序、反向切片、字典推导式 |
| `yearly_figure` | 年度/年代数量和评分图 | `attrs`、`customdata`、悬浮模板 |
| `histogram` | 评分/片长直方图 | NumPy 分箱、数组切片、预聚合 |
| `heatmap_figure` | 热力图 | `px.imshow`、颜色和数值范围配置 |
| `group_boxplot` | 类型/语言评分箱线图 | 四分位数、IQR、Tukey 边界 |
| `analysis_figures` | 组合16张图 | 三元组列表、嵌套泛型注解 |
| `export_html` | 导出单文件离线网页 | `enumerate`、元组解包、HTML 转义 |

## 4. 重点高级语法拆解

### 4.1 类型注解和 `from __future__ import annotations`

例如：

```python
def score_prior(all_movies: pd.DataFrame) -> float:
```

含义是“参数预期为 DataFrame，返回浮点数”。它是给读者和 IDE 看的，不会在运行时自动把别的对象转成 DataFrame。

```python
years: tuple[int, int] | None = None
```

表示年份范围可以是 `(1990, 2000)`，也可以是 `None`。`|` 在类型注解中表示“或”，不是这里的按位或运算。

### 4.2 列表推导式、字典推导式和生成器

```python
paths = {key: ROOT / config["data"][key] for key in ["movies", "credits"]}
```

等价于循环构建字典：分别以 movies、credits 为键，以对应路径为值。

```python
names = [str(item["name"]) for item in items]
```

遍历 JSON 对象列表，逐个取出 name 并转成字符串。

```python
all(isinstance(item, dict) for item in result)
```

这里没有中括号，因此是生成器表达式。它逐项提供给 `all`，发现第一个非字典时即可停止，不必先创建完整布尔列表。

### 4.3 元组解包和 `*`

```python
tables, quality = clean_frames(...)
```

函数返回二元组，左侧两个变量分别接住两张返回值。

```python
export_analysis(*load_tables())
```

`load_tables()` 返回 `(tables, manifest)`，星号把它拆成两个位置参数。

```python
movies.release_year.between(*years)
```

若 `years=(1990, 2000)`，等价于 `between(1990, 2000)`。星号在不同语境下都表示解包，不是乘法。

### 4.4 `lambda` 匿名函数

```python
sorted(cast, key=lambda p: p["order"])
```

`lambda p: p["order"]` 等价于：

```python
def get_order(p):
    return p["order"]
```

它告诉 sorted：不要直接比较演员字典，而是取每个字典的 order 作为排序依据。这里使用 lambda 是因为函数很短且只使用一次。

### 4.5 pandas 布尔掩码为什么用 `&`

```python
mask = movies.is_released & movies.has_score
```

两边都是逐行布尔 Series，`&` 对每一行执行“并且”。最终得到同样长度的 Series，再交给 `.loc` 选行。

不能写 `movies.is_released and movies.has_score`，因为 Python 的 `and` 要求整个对象直接判断为 True/False，而 Series 包含很多行，没有唯一的整体真值。多个条件还要分别加括号，因为 `&` 的优先级高于比较运算符。

### 4.6 `.loc`、`copy` 和 `where`

```python
result = movies.loc[mask].copy()
```

`.loc[mask]` 选中掩码为 True 的行；`copy()` 创建独立副本，避免后续新增列或修改值时影响原表。

```python
values.where(condition, np.nan)
```

条件为 True 的位置保留原值，False 的位置换成 NaN。它常用于“只保留正预算”“小样本趋势置空”等场景。

### 4.7 `merge(validate=...)` 为什么重要

```python
relation.merge(
    movies,
    left_on="movie_id",
    right_on="id",
    validate="many_to_one"
)
```

`many_to_one` 表示关系表可以有多行对应主表一部电影，但主表一侧不能出现重复 ID。若实际数据违反这个约定，pandas 会立即报错。

这比关联完成后才发现“4,803 部电影怎么变成几万行”更安全。`one_to_one` 则要求两边键都唯一。

### 4.8 `groupby`、命名聚合和 `pivot_table`

```python
grouped.vote_average.agg(
    score_count="size",
    mean_score="mean",
    median_score="median"
)
```

对每组评分同时计算样本数、均值和中位数，并直接指定输出列名。

`nunique()` 是“去重后计数”。人物作品数必须按电影 ID 去重，否则同一演员在同片的多角色记录可能被重复计算。

`pivot_table` 把长表变宽表：每个类型占一行、每个年代占一列，交叉单元格保存去重电影数，正好用于热力图。

### 4.9 自定义异常和异常链

```python
raise DataValidationError("JSON 无法解析") from error
```

第一层提示告诉使用者“哪部电影、哪个字段出了什么业务问题”；`from error` 又保留底层 JSON 异常，方便开发者定位根因。主动校验并尽早报错，比带着坏数据继续计算更安全。

### 4.10 `iter(lambda: ..., 结束标记)`

```python
for chunk in iter(lambda: handle.read(1024 * 1024), b""):
    digest.update(chunk)
```

这是较少见的双参数 `iter`。它反复调用读取函数，每次最多读 1 MiB；读到 `b""` 表示文件结束。这样即使文件很大，也不需要一次把整个文件载入内存。

### 4.11 `if __name__ == "__main__"`

直接执行脚本时，`__name__` 等于 `"__main__"`，代码块会运行；其他模块 import 这个文件时则不会自动运行。这是 Python 命令行入口的常见保护写法。

### 4.12 f-string 和格式化

```python
f"平均评分为 {prior:.3f}，电影数为 {len(movies):,}"
```

- `:.3f`：保留三位小数。
- `:,`：整数添加千位分隔符。
- 花括号中可以直接写变量、字典索引或表达式。

### 4.13 `DataFrame.attrs`

`attrs` 是 DataFrame 的附加元数据区域。本项目把“小样本门槛”存在这里，图表函数可以读取它，但门槛不会混进统计数据的普通列。

## 5. 三个最重要的业务概念

### 5.1 加权评分

```text
WR = (v * R + m * C) / (v + m)
```

- `R`：电影原始评分。
- `v`：电影票数。
- `C`：全部已上映且有效评分电影的均值。
- `m`：平滑参数，默认 50。

它解决“只有一票且评分10分，是否应排在几万票的高分电影之前”的问题。票数越少，结果越向总体均值收缩。

### 5.2 Parquet 与 CSV 的区别

CSV 主要保存文本，日期、布尔值、列表等读取时往往要重新推断；Parquet 是列式二进制格式，可以保留更明确的数据类型，分析读取通常更快。本项目用 Parquet 保存处理后数据，用 CSV 保存方便 Excel 查看的聚合结果。

### 5.3 描述统计与因果的区别

Spearman 相关性、分组平均分和箱线图都在描述这份历史样本。它们可以提示变量之间的关联或分布差异，但不能单独证明“预算提高导致评分提高”。样本量门槛用于减少小样本偶然性，也不能把观察性分析自动变成因果分析。

## 6. 建议动手练习

1. 在 `score_prior` 处打断点，观察输入 4,803 行电影如何筛出有效评分记录。
2. 修改 `add_weighted_score` 的 smoothing，比较同一部电影的 WR 怎样变化，然后恢复原值。
3. 在 `filter_movies` 中分别传入 `years=(1990, 2000)` 和 `genres=["Animation"]`，观察掩码长度及 True 的数量。
4. 给 `merge` 临时传入重复电影 ID，观察 `validate="one_to_one"` 如何阻止错误关联。
5. 单独调用 `histogram` 和 `group_boxplot`，查看 Figure 中保存的是聚合统计量还是全部原始记录。
