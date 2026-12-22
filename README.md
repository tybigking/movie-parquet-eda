# Movie Parquet EDA

从 `data-mining-technology` 中独立提取的电影数据清洗、Parquet 生成与探索性分析项目。只保留这两条链路，不包含评分预测、推荐系统或 Streamlit 页面。

## 功能

- 校验并关联 4,803 部电影及演职员数据，解析 JSON、清洗数值与日期、保留缺失标记。
- 生成 1 张电影主表和 4 张关系表，全部为 Parquet 格式，并记录源文件与输出文件哈希。
- 输出数据质量报告、16 份聚合 CSV、分析摘要和可离线打开的交互式 HTML 报告。
- 覆盖分布、相关性、年度与年代趋势、类型/语言/导演/演员统计及四类 Top10 榜单。

## 代码批注学习入口

核心脚本和 `src` 模块已添加中文文档字符串及行内批注，说明每个函数的作用、参数、返回值和关键语法。建议先阅读 **[代码阅读与高级语法指南](docs/CODE_GUIDE.md)**，再按指南顺序查看源码。

## 快速运行

建议使用 Python 3.12。在 Windows PowerShell 中进入项目目录：

```powershell
.\setup.ps1
.\run.ps1
```

`setup.ps1` 创建 `.venv` 并安装依赖；`run.ps1` 依次重建 Parquet、重建分析报告并运行测试。完成后直接用浏览器打开 `reports/analysis.html`。

也可以分步执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\prepare_data.py
.\.venv\Scripts\python.exe scripts\analyze.py
.\.venv\Scripts\python.exe -m pytest
```

仓库已经包含原始 CSV、Parquet 和分析结果。只想查看已有结果时，不需要重新构建。

## 全部文件及作用

### 入口与配置

| 文件 | 作用 |
| --- | --- |
| `scripts/prepare_data.py` | Parquet 生成入口，调用 `src.data.prepare_data` |
| `scripts/analyze.py` | 探索性分析入口，读取 Parquet 并调用 `export_analysis` |
| `src/config.py` | 项目路径、YAML 配置、JSON 读写、SHA-256 与数据版本 |
| `src/data.py` | 原始数据校验、清洗、一对一关联、主表/关系表及 Parquet 读写 |
| `src/analysis.py` | 筛选、加权评分、分组聚合、相关性、Top10 与报告导出 |
| `src/charts.py` | Plotly 图表和离线 `analysis.html` 生成 |
| `src/__init__.py` | Python 包声明 |
| `config.yaml` | 数据路径、4,803 行基线及分析门槛 |
| `requirements.txt` | 精简后的运行与测试依赖 |
| `pyproject.toml` | pytest 配置 |
| `setup.ps1`、`run.ps1` | Windows 环境安装和一键重建入口 |
| `.gitignore`、`.gitattributes` | Git 忽略和文本换行配置 |

### 原始数据

| 文件 | 作用 |
| --- | --- |
| `tmdb_5000_movies.csv` | 4,803 行、20 列电影属性原始表 |
| `tmdb_5000_credits.csv` | 4,803 行、4 列演员与工作人员原始表 |

### Parquet 输出

| 文件 | 内容 |
| --- | --- |
| `data/processed/movies.parquet` | 一行一部电影，含清洗字段和派生字段 |
| `data/processed/movie_genres.parquet` | 电影—类型关系 |
| `data/processed/movie_countries.parquet` | 电影—制片国家/地区关系 |
| `data/processed/movie_directors.parquet` | 电影—导演关系 |
| `data/processed/movie_cast.parquet` | 电影—演员关系，含顺序和角色列表 |
| `data/processed/manifest.json` | 数据版本、源文件哈希、5 个 Parquet 文件哈希及配置快照 |

### 数据质量与分析报告

| 文件 | 内容 |
| --- | --- |
| `reports/data_quality.json` | 完整机器可读数据质量结果 |
| `reports/DATA_QUALITY.md` | 缺失、零值、人员覆盖及样本筛选报告 |
| `reports/analysis_summary.json` | 已上映数、有效评分数、最多年份和加权榜首等摘要 |
| `reports/ANALYSIS.md` | 探索性分析结论和统计口径 |
| `reports/analysis.html` | 含 16 个交互图表的独立离线报告 |

`reports/tables/` 下共 16 份聚合表：

- `yearly.csv`、`decades.csv`：年度和年代统计。
- `genres.csv`、`languages.csv`、`directors.csv`、`actors.csv`：类型、语言、导演和演员统计。
- `top10_weighted_score.csv`、`top10_vote_average.csv`、`top10_revenue.csv`、`top10_popularity.csv`：四类 Top10 榜单。
- `top10_genres.csv`、`top10_decades.csv`、`top10_characteristics.csv`：加权 Top10 的类型、年代与数值特征。
- `numeric_summary.csv`：数值字段描述统计。
- `decade_genres.csv`：年代 × 类型矩阵。
- `correlation.csv`：Spearman 相关系数矩阵。

### 测试与数据文档

| 文件 | 作用 |
| --- | --- |
| `tests/conftest.py` | 只加载 Parquet 的测试夹具 |
| `tests/test_data_and_analysis.py` | 数据完整性、JSON 异常、关联、筛选、分组和榜单测试 |
| `tests/test_chart_payload.py` | 直方图边界与箱线图统计载荷测试 |
| `docs/DATA_AUDIT.md` | 原始 CSV、JSON 结构和关联核查 |
| `docs/DATA_DICTIONARY.md` | 原始字段、派生字段和关系表字典 |

## 核心运行链路

```text
两份原始 CSV
    ↓ scripts/prepare_data.py
src/data.py + src/config.py + config.yaml
    ↓
5 张 Parquet 表 + manifest.json + 数据质量报告
    ↓ scripts/analyze.py
src/analysis.py + src/charts.py
    ↓
16 份聚合 CSV + analysis_summary.json + ANALYSIS.md + analysis.html
```

数据说明和来源核查见 `docs/DATA_AUDIT.md`。本项目为本地历史数据快照的描述性分析，相关性不代表因果关系。
