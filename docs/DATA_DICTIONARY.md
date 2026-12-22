# 数据字典

## 1. 原始电影表

文件：`tmdb_5000_movies.csv`，4,803 行、20 列。原始文件保持不变。清洗后的 `movies.parquet` 保留这些字段，转换日期和数值类型，并增加下述派生字段。

| 字段 | 含义 | 处理与使用 |
| --- | --- | --- |
| `id` | 电影 ID | 正整数、唯一，所有关联与检索主键 |
| `title` | 展示片名 | 允许重名，不用于去重或评分预测 |
| `original_title` | 原始片名 | 展示信息 |
| `budget` | 预算原始数值 | 原值保留；非正值派生为未知预算 |
| `revenue` | 票房原始数值 | 零值单独标记；票房榜只用正值 |
| `runtime` | 片长，分钟 | 空值或非正值派生为未知片长 |
| `release_date` | 上映日期 | 转日期；缺失值不补造 |
| `vote_average` | 快照平均评分 | 回归目标；有效范围为大于 0 且不超过 10 |
| `vote_count` | 快照投票数 | 资格筛选和榜单权重，不作为主预测输入 |
| `popularity` | 快照热度 | 热度榜与描述性分析，不作为主预测输入 |
| `genres` | 类型 JSON | 对象键为 id、name |
| `keywords` | 关键词 JSON | 对象键为 id、name |
| `production_companies` | 制作公司 JSON | 对象键为 id、name；不代表导演 |
| `production_countries` | 制片国家/地区 JSON | 对象键为 iso_3166_1、name |
| `spoken_languages` | 片中语言 JSON | 对象键为 iso_639_1、name |
| `original_language` | 原始语言代码 | 语言比较与分类特征 |
| `overview` | 简介 | 推荐文本；空白时用结构信息兜底 |
| `tagline` | 宣传语 | 可选展示信息 |
| `homepage` | 官网地址 | 可选信息，不作为核心分析或预测特征 |
| `status` | 影片状态 | 默认分析仅使用 Released |

预算、票房的币种与计量单位尚未从原始发布说明核实，图表统一标注“原始数值”，不进行跨年代购买力比较。

## 2. 原始演职员表

文件：`tmdb_5000_credits.csv`，4,803 行、4 列。

| 字段 | 含义 | 约束 |
| --- | --- | --- |
| `movie_id` | 电影 ID | 唯一，与 movies.id 一对一全量匹配 |
| `title` | 片名 | 与主表片名核对，不用作连接键 |
| `cast` | 演员 JSON 列表 | 人物标识用 id，姓名用 name，角色用 character，出演顺序用 order |
| `crew` | 工作人员 JSON 列表 | 人物标识用 id；只取 job 为 Director 的记录作为导演 |

`cast_id` 是出演记录相关标识，不能代替跨电影的人物 ID。空 JSON 列表 `[]` 与空白字符串分别核查。

## 3. 清洗主表的派生字段

| 字段 | 类型/含义 | 用途 |
| --- | --- | --- |
| `release_year`、`release_month`、`release_quarter` | 从有效日期派生，缺日期时缺失 | 时间聚合与特征 |
| `decade` | 年份向下取整到十位 | 年代分析 |
| `month_sin`、`month_cos` | 月份的周期编码 | 评分模型 |
| `budget_clean`、`runtime_clean` | 原值为正时保留，否则为空 | 正值分析与训练折内填补 |
| `budget_missing`、`runtime_missing` | 0/1 缺失标记 | 评分模型 |
| `budget_log` | log1p(budget_clean)，保留缺失 | 减少预算偏态 |
| `revenue_unknown` | 票房非正或缺失时为真 | 质量标记，不认定商业失败 |
| `genre_ids`、`genre_names` | 类型 ID/名称列表 | 分组与内容特征 |
| `keyword_ids`、`keyword_names` | 关键词 ID/名称列表 | 内容特征与推荐理由 |
| `country_codes`、`country_names` | 国家代码/名称列表 | 分组与模型特征 |
| `director_ids`、`director_names` | 全部导演列表 | 人物统计、推荐增强和模型扩展 |
| `cast_ids`、`cast_names` | 按最小出演顺序排列的去重演员列表 | 全部出演统计 |
| `top_cast_ids`、`top_cast_names` | 前三位去重演员 | 人物推荐增强与评分扩展 |
| `director_missing`、`cast_missing` | 是否没有对应人物名单 | 覆盖率展示 |
| `has_score` | vote_count>0 且 0<vote_average<=10 | 有效评分分析资格 |
| `is_released` | status == Released | 默认分析资格 |
| `model_eligible` | 已上映、有效日期、有有效评分且至少 50 票 | 评分实验样本资格 |

`weighted_score` 由榜单服务按固定全量先验 C 和配置 m 计算，不写入预测输入。`similarity`、`reason`、`fallback` 由推荐检索实时生成。

## 4. 关系表与文件

| 文件 | 字段 | 唯一约束 |
| --- | --- | --- |
| `movie_genres.parquet` | movie_id、genre_id、name、label | movie_id + genre_id |
| `movie_countries.parquet` | movie_id、code、name | movie_id + code |
| `movie_directors.parquet` | movie_id、person_id、name | movie_id + person_id |
| `movie_cast.parquet` | movie_id、person_id、name、order、characters | movie_id + person_id |

类型 `label` 使用固定中文映射。演员同人多角色合并到 `characters` 列表，`order` 取最小值。主表一行一部电影，人物姓名只展示，人物聚合使用 ID。

## 5. 报告字段

- 分组 `count` 是唯一电影数；`score_count` 是有有效评分的作品数；`mean_score`、`median_score` 只使用有效评分。
- 年度 `small_sample` 表示有效评分作品未达到门槛；`trend_score` 对这些组留空。
- 模型 `predicted` 为原始输出，`display_prediction` 为 0—10 显示值；`residual = predicted - vote_average`。
- 置换 `mae_increase` 为打乱某组信息后的 MAE 增量，`std` 为重复置换波动，不是预测置信区间。
- 推荐 `similarity` 为内容余弦相似度；榜单兜底时该值为空，不能解释为喜欢概率。
