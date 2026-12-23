# MovieScope 系统设计与实现

## 1. 系统目标与实现范围

系统将本地电影与演职员数据转换为可复核的统计分析、交互图表、电影榜单、内容推荐和评分估计。采用 Python 单体应用，离线准备数据与模型，Streamlit 页面读取结果。默认只监听本机 `127.0.0.1:8501`。

六个页面已经实现：数据概览、趋势与评分、Top10 榜单、类型与人物、电影推荐、评分预测。首版不依赖数据库、在线爬虫或外部电影 API。

## 2. 系统分层

```mermaid
flowchart TD
    A[电影 CSV] --> C[src/data.py 校验与清洗]
    B[演职员 CSV] --> C
    C --> D[电影主表 / 类型 / 国家 / 导演 / 演员关系表]
    D --> E[src/analysis.py 过滤与聚合]
    D --> F[src/modeling.py 时间验证与训练]
    D --> G[src/recommendation.py 稀疏内容索引]
    E --> H[reports 表格与离线 HTML]
    E --> I[src/services.py 数据与版本校验]
    F --> J[评分流水线与评估材料]
    G --> K[基础版与人物版推荐索引]
    J --> I
    K --> I
    I --> L[src/ui.py Streamlit 六页面]
    M[src/charts.py Plotly 图表] --> H
    M --> L
```

| 模块 | 主要职责 | 关键约束 |
| --- | --- | --- |
| `src/config.py` | 配置、项目路径、哈希与版本 | 路径相对项目根目录，避免依赖终端当前目录 |
| `src/data.py` | 字段/ID 校验、JSON 解析、派生字段、关系表、质量报告 | 非法 JSON 定位电影与字段；重复或不匹配主键阻止错误关联 |
| `src/analysis.py` | 筛选、分组统计、评分先验、榜单 | 页面与离线报告复用相同函数 |
| `src/charts.py` | Plotly 图表和可离线打开的 HTML | 标注坐标、样本门槛，支持悬浮与导出 |
| `src/modeling.py` | 特征转换、时间划分、模型比较、误差与解释 | 预处理只在训练部分拟合，测试集不参与选择 |
| `src/recommendation.py` | 内容向量、偏好组合、检索、理由与诊断 | 排除输入电影，保持 ID 与矩阵行映射一致 |
| `src/services.py` | 加载数据/模型、验证版本、构造预测表单输入 | 原始数据、处理文件或模型变化时明确提示重建 |
| `src/ui.py` | 页面、筛选、详情、下载和表单 | 页面操作不触发重新训练 |

## 3. 数据模型

```mermaid
erDiagram
    MOVIES ||--o{ MOVIE_GENRES : has
    MOVIES ||--o{ MOVIE_COUNTRIES : has
    MOVIES ||--o{ MOVIE_DIRECTORS : directed_by
    MOVIES ||--o{ MOVIE_CAST : features
    MOVIES {
        int id PK
        string title
        date release_date
        float vote_average
        float vote_count
        boolean model_eligible
    }
    MOVIE_GENRES {
        int movie_id FK
        int genre_id
        string name
        string label
    }
    MOVIE_DIRECTORS {
        int movie_id FK
        int person_id
        string name
    }
    MOVIE_CAST {
        int movie_id FK
        int person_id
        string name
        int order
        list characters
    }
    MOVIE_COUNTRIES {
        int movie_id FK
        string code
        string name
    }
```

主表一行一部电影；关系表按电影与类型、国家或人物组合去重。演员同人多角色合并，角色保留列表，`order` 取最小值。导演保留全部 `job == 'Director'` 记录。人物同名时仍按不同 ID 分开。

统计时分别关联某一关系表，禁止将类型×国家×演员交叉连接后计算电影数量。名单缺失不删除电影主表记录。

## 4. 评分预测流程

1. 选择已上映、有效日期、正评分且至少 50 票的电影，共 3,652 部。
2. 按上映日期保留较早的 2,921 部作为开发集、较晚的 731 部作为最终测试集，同一上映日期不跨分区。
3. 在开发集内生成三组扩展时间验证窗口，每折独立拟合中位数、标准化、语言编码及标签词表。
4. 比较均值基准、Ridge、随机森林和 Ridge 人物扩展，超参数候选统一在 `config.yaml` 中配置。
5. 按验证平均 MAE 选择方案；每个模型家族的最佳方案在相同最终测试集评价一次。
6. 保存开发集训练的最终流水线，页面与报告使用同一模型；正式指标使用未裁剪输出。

主特征为预算、片长、上映时间、语言、类型和国家；人物扩展增加导演、前三位演员 ID。只保留训练折内达到最低作品数的人物，不使用人物平均评分。

## 5. 推荐流程

类型、关键词和简介分别构造稀疏特征；人物增强版另加入导演及前三位演员。各字段归一化后乘权重平方根，再拼接归一化。多种子电影以等权归一化平均向量表示。

检索只生成长度为候选电影数的相似度向量，不预先保存完整 N×N 相似度矩阵。排序先按余弦相似度，再按固定先验 WR、票数、ID；无内容偏好或正相似候选时按评分榜兜底。

推荐理由使用真实共享类型、关键词及人物 ID，只有简介向量确有重合才显示简介理由。固定样例诊断用于检查内容一致性、覆盖与多样性，不冒充用户偏好准确率。

## 6. 缓存、版本与错误处理

数据版本由两份原始文件 SHA-256、配置和模式版本共同生成。清洗主表与关系表另记录输出哈希；评分模型、推荐索引分别记录文件哈希及对应数据版本。

页面缓存键包含源文件、配置、处理表、模型与报告的文件大小及修改时间；缓存未命中时重新校验源文件和处理文件哈希。模型与索引加载时再核对版本及哈希。更换数据或配置后必须重建，页面不会把旧模型悄悄套到新数据上。

原始文件缺失、JSON 非法、重复 ID、关联冲突、模型缺失或版本不符均提供明确错误。空筛选、搜索无结果、榜单不足十部及空推荐候选有对应空状态。

## 7. 运行与验证

`scripts/build_all.py` 按顺序生成清洗数据、分析报告、评分模型和推荐索引。`app.py` 只启动界面。运行步骤见 [README](../README.md)，自动化结果见 [测试报告](../reports/TEST_REPORT.md)，数据字典见 [DATA_DICTIONARY.md](DATA_DICTIONARY.md)。

技术依据：[Streamlit](https://docs.streamlit.io/)、[Plotly](https://plotly.com/python/)、[scikit-learn 流水线](https://scikit-learn.org/stable/modules/compose.html)。具体依赖版本已锁定在 `requirements.lock.txt`。

## 8. 前端设计与加载策略

系统保留影院配色，深色导航及紧凑页标题配合暖白分析卡片。说明统一点击信息图标查看。样式独立保存在 `src/assets/style.css`，设计决策保存在 `design-system/moviescope/MASTER.md`，不依赖外部字体或电影海报服务。

入口在导入较重模块之前显示“加载中”旋转提示。数据及检索目录按文件指纹缓存，筛选和统计使用副本；推荐结果按候选 ID 与查询参数缓存。电影选择框复用预先构建的标签，避免逐条索引整个电影表。

预处理、年代、榜单画像和模型解释均有直接入口，图表在选中时计算。推荐固定人物版、最多 10 部，卡片先展示 4 张，每次追加 4 张，详情通过弹窗查看。直方图及箱线图在服务端计算统计量后发送，降低浏览器渲染与传输开销。测量与统计口径见 [加载优化记录](UI_PERFORMANCE.md)，完整功能见 [课设核对表](REQUIREMENTS_CHECKLIST.md)。
