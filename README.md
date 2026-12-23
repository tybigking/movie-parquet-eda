# MovieScope · 电影榜单可视化分析与推荐系统

基于本地 **TMDB 电影表 + 演职员表**实现的课程设计系统，覆盖数据预处理、EDA、趋势与评分对比、Top10、类型/导演/演员/年代分析、评分预测和内容推荐。

**当前状态：首版已实现并在本地运行。** 2026-12-14 完成两表清洗、离线分析、模型实验、推荐索引及六页面系统。实施安排与进度见 [PLAN.md](PLAN.md)。

2026-12-15 更新：采用简洁分析界面，保留深色导航、暖白卡片与香槟金图表；增加“加载中”旋转提示、图表按需加载和推荐卡片分批展示，优化数据缓存与电影检索。设计依据见 [视觉规范](design-system/moviescope/MASTER.md)，测量与实现见 [加载优化记录](docs/UI_PERFORMANCE.md)。

![MovieScope 电影数据概览](docs/screenshots/overview.png)

## 1. 已实现功能

| 课设要求 | 实现内容 | 页面与材料 |
| --- | --- | --- |
| 数据预处理 | 字段/主键检查、JSON 解析、一对一关联、缺失标记、日期与关系表 | 数据概览 → 数据预处理；[质量报告](reports/DATA_QUALITY.md) |
| 探索性分析 | 评分/时长分布、缺失统计、数值相关性 | 趋势与评分；[分析报告](reports/ANALYSIS.md) |
| 发行量、评分趋势与对比 | 年度收录量、按上映年评分、类型/语言均值与箱线图 | 趋势与评分 |
| 电影 Top10 | 加权评分、原始评分、正票房、热度四榜；入榜影片类型/年代及数值特征 | Top10 榜单 |
| 类型、导演、演员、年代 | 数量和评分排名、姓名搜索、人物作品表、年代×类型热力图 | 类型与人物 |
| 影响因素与评分预测 | 时间划分、均值/Ridge/随机森林/人物扩展比较、置换重要性、误差分析及输入表单 | 评分预测；[实验报告](reports/MODELING.md) |
| 系统实现与推荐 | 六页面、统一筛选、搜索详情、CSV 下载、多电影内容推荐、无偏好兜底 | 电影推荐；[系统设计](docs/SYSTEM_DESIGN.md) |

七项要求已逐一对应实际入口，见 [课设核对表](docs/REQUIREMENTS_CHECKLIST.md)。说明改为点击信息图标查看，主流程已精简。

另提供 [可离线打开的交互图表报告](reports/analysis.html)、[课设报告](docs/COURSE_REPORT.md)、[演示说明](docs/DEMO.md) 和 [测试报告](reports/TEST_REPORT.md)。

### 代码批注学习入口

Parquet 生成与探索性分析的核心脚本和模块已添加详细中文文档字符串及行内批注，说明函数作用、参数、返回值和高级语法。建议先阅读 **[代码阅读与高级语法指南](docs/CODE_GUIDE.md)**，再按指南顺序查看 `src/config.py`、`src/data.py`、`src/analysis.py` 和 `src/charts.py`。

## 2. 数据与缺失情况

| 文件 | 记录数 | 字段 | 作用 |
| --- | ---: | --- | --- |
| `tmdb_5000_movies.csv` | 4,803 | 20 个 | 电影属性、类型、评分、预算、日期等 |
| `tmdb_5000_credits.csv` | 4,803 | movie_id、title、cast、crew | 演员与导演名单 |

两表电影 ID 唯一，**4,803 / 4,803 全量匹配，片名全部一致**。导演取 `crew` 中 `job == 'Director'`，演员取 `cast`；人物聚合使用人物 ID。

- 30 部没有导演记录，43 部演员名单为空，308 部有多位导演。缺名单的电影保留，导演关系保留全部导演。
- 上映日期空白 1 条、简介空白 4 条；片长空白 2 条、为 0 的 35 条。
- 预算为 0 的 1,037 条、票房为 0 的 1,427 条，与空白分别记录。预算/片长非正值派生为未知并增加标记；票房为 0 不能直接判定商业失败。
- 默认已上映范围为 4,795 部，其中 4,733 部有有效评分；评分实验进一步要求有效日期且至少 50 票，共 **3,652 部**。

原始文件保持不变，SHA-256 与全部核查证据见 [DATA_AUDIT.md](docs/DATA_AUDIT.md)，字段与派生规则见 [数据字典](docs/DATA_DICTIONARY.md)。数据由用户提供；[Kaggle 同名数据集页面](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata) 可供来源核对，当前文件的原始发布版本、币种和单位尚未据该页面确认。

## 3. 快速运行（Windows）

本次验证环境为 **Python 3.12.10**。主要依赖和完整依赖分别固定在 `requirements.txt`、`requirements.lock.txt`。

本工作目录已生成数据与模型，直接运行：

```powershell
.\run.ps1
```

浏览器打开 **http://127.0.0.1:8501**。终端按 `Ctrl+C` 停止服务。

首次获取项目时，先创建环境并构建全部结果：

```powershell
.\setup.ps1
.\run.ps1
```

也可逐步执行，不需要激活虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock.txt
.\.venv\Scripts\python.exe scripts/build_all.py
.\.venv\Scripts\python.exe -m streamlit run app.py
```

已有环境下可以单独重建：

```powershell
.\.venv\Scripts\python.exe scripts/prepare_data.py
.\.venv\Scripts\python.exe scripts/analyze.py
.\.venv\Scripts\python.exe scripts/train.py
.\.venv\Scripts\python.exe scripts/build_recommender.py
.\.venv\Scripts\python.exe -m pytest
```

数据、配置改变后应按顺序重建；页面会验证原始文件、处理数据、模型与推荐索引的版本。页面浏览和筛选不会触发重新训练。若 8501 端口被占用，可在启动命令后添加 `--server.port 8502`。

## 4. 统计与榜单规则

- 默认只统计已上映电影；“发行量”表示该数据集收录量，不代表全球发行总量。
- 评分均值使用有投票且 `0 < vote_average <= 10` 的电影。评分为 0 不直接解释为真实低评分。
- 年度/年代评分线要求每组至少 10 部有效评分作品；类型/语言评分比较至少 20 部；人物评分排名默认至少 3 部，可在页面调整。
- 同片可属于多个类型或人物作品组，组数量之和可以超过电影总量；主表电影数始终按 ID 去重。
- 评分是单一历史快照，按上映年份的评分趋势不表示同片评分随时间变化。

默认评分榜至少 50 票，采用：

```text
WR = v / (v + m) × R + m / (v + m) × C
R = 原始评分；v = 投票数；m = 50
C = 全量已上映、有投票且正评分电影的均值，约 6.173
```

筛选改变候选电影，C 和 m 保持固定；并列按票数降序、电影 ID 升序排序。默认加权榜首为 **The Shawshank Redemption**，WR 约 **8.486**。

## 5. 评分预测的真实结果

按上映日期划分：开发集 **2,921 部**（1916-09-04—2011-12-22），测试集 **731 部**（2011-12-24—2016-09-16）。同日电影不跨分区。开发集内进行三组扩展时间验证，每折重新拟合预处理。

| 模型 | 验证 MAE | 测试 MAE | 测试 RMSE | 测试 R² |
| --- | ---: | ---: | ---: | ---: |
| 均值基准 | 0.6871 | 0.6787 | 0.8455 | -0.0183 |
| Ridge | 0.5387 | 0.5867 | 0.7313 | 0.2383 |
| 随机森林 | 0.5390 | 0.5630 | 0.7089 | 0.2842 |
| **Ridge + 人物** | **0.5331** | **0.5770** | **0.7195** | **0.2626** |

当前使用 **Ridge + 人物**，依据是开发集验证 MAE。测试集不参与选择。主要特征包括预算、片长、上映时间、语言、类型、国家，扩展加入导演和前三位演员；排除票房、热度、票数、ID、片名及任何评分派生值。

MAE 是平均绝对误差，不是单片置信区间。静态快照无法还原元数据在历史时点的可用版本，结果属于**历史样本评分估计实验**，不宣称已验证真实新片上映前预测能力。相关性和置换重要性不证明因果。

## 6. 内容推荐

基础版使用类型、关键词和简介 TF-IDF，人物版增加导演及前三位演员。各字段先归一化，再按 `config.yaml` 的权重组合，以余弦相似度检索；多电影偏好等权组合。

结果遵守年份、类型、语言及票数过滤，排除全部输入影片并按 ID 去重；展示真实共享类型、关键词、导演或演员。没有有效内容偏好或正相似候选时，返回满足门槛的加权评分榜。

当前数据没有用户 ID、逐条用户评分或行为日志，首版未实施协同过滤。固定 11 部种子的两版诊断及推荐明细见 [RECOMMENDATION.md](reports/RECOMMENDATION.md)。**相似度不是喜欢概率，固定样例覆盖率也不是用户级推荐准确率。**

## 7. 项目结构

```text
项目根目录/
├── app.py                         # Streamlit 入口
├── config.yaml                    # 路径、门槛、搜索参数、种子及推荐权重
├── requirements.txt               # 经验证的主要依赖
├── requirements.lock.txt          # 完整依赖锁定
├── setup.ps1 / run.ps1             # 环境构建与启动
├── tmdb_5000_movies.csv
├── tmdb_5000_credits.csv
├── src/                           # 清洗、分析、图表、模型、推荐、服务、页面
├── scripts/                       # 分步构建、完整构建、交付打包
├── tests/                         # 数据、模型、推荐与页面流程验证
├── data/processed/                # 已生成主表、四类关系表及 manifest
├── artifacts/                     # 已生成评分流水线和推荐索引
├── reports/                       # 真实分析、模型指标、聚合 CSV、离线 HTML
└── docs/                          # 核查、字典、设计、课设报告、演示及截图
```

原始 CSV、源码、文档、报告、处理数据和模型资产均纳入 Git，克隆后可直接运行；`.venv`、缓存和 `dist/` 不纳入 Git，可通过构建脚本复现。交付压缩包也可通过打包脚本生成，方便本地演示。

## 8. 验证与交付

验证覆盖原始文件不变、关联不扩增、空/非法 JSON、同人多角色、同名人物、榜单票数边界与并列、时间隔离、训练内拟合、未知类别、模型重载、推荐过滤/排除/冷启动，以及六页面操作流程。具体结果见 [TEST_REPORT.md](reports/TEST_REPORT.md)。

打包当前项目（含本地清洗数据和模型）：

```powershell
.\.venv\Scripts\python.exe scripts/package_project.py
```

输出 `dist/MovieScope-course-project.zip`，排除 Git 元数据、虚拟环境、缓存和本机凭据。

项目仓库：[GitHub / movie-parquet-eda](https://github.com/tybigking/movie-parquet-eda)，使用 `main` 分支。
