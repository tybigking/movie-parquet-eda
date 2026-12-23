"""Sparse multi-field content retrieval with explicit fallback and honest explanations."""
from __future__ import annotations

from collections import Counter

import joblib
import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from src.analysis import filter_movies, score_prior, top_movies
from src.config import ROOT, file_hash, load_config, write_json
from src.data import GENRE_LABELS


def _tag_block(values: pd.Series, prefix: str):
    records = [{f"{prefix}:{value}": 1.0 for value in row} for row in values]
    if not any(records):
        return sparse.csr_matrix((len(records), 0)), None
    vectorizer = DictVectorizer(sparse=True)
    return normalize(vectorizer.fit_transform(records)).tocsr(), vectorizer


def build_index(movies: pd.DataFrame, data_version: str, config: dict | None = None) -> dict:
    if movies.empty or movies.id.duplicated().any():
        raise ValueError("推荐索引要求非空且电影 ID 唯一。")
    config = config or load_config()["recommendation"]
    blocks, vectorizers = {}, {}
    for name, column in [("genres", "genre_ids"), ("keywords", "keyword_ids"),
                         ("directors", "director_ids"), ("cast", "top_cast_ids")]:
        blocks[name], vectorizers[name] = _tag_block(movies[column], name)
    overview = movies.overview.fillna("").astype(str)
    vectorizer = TfidfVectorizer(stop_words="english", max_features=config["text_features"],
                                min_df=2, sublinear_tf=True, ngram_range=(1, 2))
    try:
        blocks["overview"] = normalize(vectorizer.fit_transform(overview)).tocsr()
        vectorizers["overview"] = vectorizer
    except ValueError as error:
        if not any(message in str(error).lower() for message in ["empty vocabulary", "no terms remain", "max_df corresponds"]):
            raise
        blocks["overview"] = sparse.csr_matrix((len(movies), 0))
        vectorizers["overview"] = None
    matrices = {}
    for mode, fields in [("基础内容", ["genres", "keywords", "overview"]),
                         ("加入人物", ["genres", "keywords", "overview", "directors", "cast"])]:
        weighted = [blocks[field] * np.sqrt(config["weights"][field]) for field in fields]
        combined = sparse.hstack(weighted, format="csr")
        # One zero column preserves the valid empty-content case without inventing similarity.
        matrices[mode] = normalize(combined).tocsr() if combined.shape[1] else sparse.csr_matrix((len(movies), 1))
    ids = movies.id.to_numpy(dtype=np.int64)
    return {"matrices": matrices, "blocks": blocks, "vectorizers": vectorizers, "movie_ids": ids,
            "id_to_row": {int(mid): index for index, mid in enumerate(ids)},
            "metadata": {"data_version": data_version, "weights": config["weights"],
                         "rows": len(movies), "text_features": config["text_features"], "top_cast_count": 3}}


def _profile(matrix, indices: list[int]):
    return normalize(sparse.csr_matrix(matrix[indices].mean(axis=0)))


def recommend(index: dict, all_movies: pd.DataFrame, candidates: pd.DataFrame,
              seed_ids: list[int] | None = None, k: int = 10, mode: str = "加入人物") -> pd.DataFrame:
    if not isinstance(k, int) or k < 1:
        raise ValueError("推荐数量必须为正整数。")
    if mode not in index["matrices"]:
        raise ValueError("未知推荐模式。")
    seed_ids = list(dict.fromkeys(int(mid) for mid in (seed_ids or [])))
    if any(mid not in index["id_to_row"] for mid in seed_ids):
        raise ValueError("所选电影不在当前推荐索引中，请刷新数据。")
    candidates = candidates.loc[~candidates.id.isin(seed_ids)].drop_duplicates("id").copy()
    if candidates.empty:
        return candidates.assign(similarity=pd.Series(dtype=float), reason=pd.Series(dtype=str), fallback=pd.Series(dtype=bool))
    prior = score_prior(all_movies)
    seed_indices = [index["id_to_row"][mid] for mid in seed_ids]
    candidate_indices = [index["id_to_row"][int(mid)] for mid in candidates.id]
    matrix = index["matrices"][mode]
    if seed_indices:
        query = _profile(matrix, seed_indices)
        candidates["similarity"] = (matrix[candidate_indices] @ query.T).toarray().ravel()
    else:
        candidates["similarity"] = 0.0
    positive = candidates.loc[candidates.similarity.gt(1e-12)]
    if positive.empty:
        result = top_movies(candidates, prior, k=k)
        result["similarity"] = np.nan
        result["reason"] = f"暂无内容偏好或有效相似候选，按加权评分榜推荐（至少 {load_config()['analysis']['minimum_votes']} 票）"
        result["fallback"] = True
        return result
    # Stable secondary order is independent of the current candidate filter.
    from src.analysis import add_weighted_score
    positive = add_weighted_score(positive, prior, load_config()["analysis"]["smoothing"])
    result = positive.sort_values(["similarity", "weighted_score", "vote_count", "id"],
                                  ascending=[False, False, False, True], na_position="last").head(k).copy()
    seeds = all_movies.loc[all_movies.id.isin(seed_ids)]
    preferences = {key: {value for values in seeds[key] for value in values}
                   for key in ["genre_ids", "keyword_ids", "director_ids", "top_cast_ids"]}
    overview_block = index["blocks"]["overview"]
    text_similarities = np.zeros(len(result))
    if overview_block.shape[1]:
        text_query = _profile(overview_block, seed_indices)
        text_similarities = (overview_block[[index["id_to_row"][int(mid)] for mid in result.id]] @ text_query.T).toarray().ravel()
    reasons = []
    for position, row in enumerate(result.itertuples(index=False)):
        parts = []
        for ids_field, names_field, label in [("genre_ids", "genre_names", "共同类型"),
                                               ("keyword_ids", "keyword_names", "共同关键词"),
                                               ("director_ids", "director_names", "同导演"),
                                               ("top_cast_ids", "top_cast_names", "共同主要演员")]:
            if mode == "基础内容" and ids_field in {"director_ids", "top_cast_ids"}:
                continue
            shared = [name for pid, name in zip(getattr(row, ids_field), getattr(row, names_field)) if pid in preferences[ids_field]]
            if shared:
                if ids_field == "genre_ids":
                    shared = [GENRE_LABELS.get(name, name) for name in shared]
                parts.append(label + "：" + "、".join(shared[:3]))
        if text_similarities[position] > 1e-12:
            parts.append("简介内容有重合")
        reasons.append("；".join(parts) or "结构化内容相似")
    result["reason"] = reasons
    result["fallback"] = False
    return result


def diagnose(index: dict, all_movies: pd.DataFrame) -> dict:
    candidates = filter_movies(all_movies)
    # Fixed, public seed IDs span genres and decades. No preference labels are fabricated.
    seed_ids = [19995, 278, 13, 603, 862, 122, 674, 497, 10764, 550, 12, 19404]
    seed_ids = [mid for mid in seed_ids if mid in index["id_to_row"]]
    diagnostics, samples = [], []
    for mode in index["matrices"]:
        lists, frequencies, diversity = [], Counter(), []
        for mid in seed_ids:
            result = recommend(index, all_movies, candidates, [mid], mode=mode)
            assert mid not in set(result.id) and not result.id.duplicated().any()
            assert set(result.id).issubset(set(candidates.id))
            ids = result.id.astype(int).tolist()
            lists.append(ids)
            frequencies.update(ids)
            rows = [index["id_to_row"][pid] for pid in ids]
            if len(rows) > 1:
                similarities = (index["matrices"][mode][rows] @ index["matrices"][mode][rows].T).toarray()
                diversity.append(float(1 - similarities[np.triu_indices(len(rows), k=1)].mean()))
            seed_title = str(all_movies.loc[all_movies.id.eq(mid), "title"].iloc[0])
            for rank, row in enumerate(result.itertuples(index=False), 1):
                samples.append({"mode": mode, "seed_id": mid, "seed_title": seed_title, "rank": rank,
                                "movie_id": int(row.id), "title": row.title,
                                "similarity": None if pd.isna(row.similarity) else float(row.similarity), "reason": row.reason})
        total = sum(frequencies.values())
        diagnostics.append({"mode": mode, "seeds": len(seed_ids), "candidate_movies": len(candidates),
                            "unique_recommended": len(frequencies), "catalog_coverage": len(frequencies) / len(candidates),
                            "most_common_movie_count": max(frequencies.values(), default=0),
                            "top_10_result_share": sum(count for _, count in frequencies.most_common(10)) / total if total else 0,
                            "mean_list_diversity": float(np.mean(diversity)) if diversity else None})
    pd.DataFrame(samples).to_csv(ROOT / "reports" / "recommendation_examples.csv", index=False, encoding="utf-8-sig")
    return {"data_version": index["metadata"]["data_version"], "seed_ids": seed_ids,
            "modes": diagnostics, "interpretation": "固定种子集合的内容检索诊断，不是用户级准确率或喜爱概率"}


def build_recommender(tables: dict, manifest: dict) -> dict:
    index = build_index(tables["movies"], manifest["data_version"])
    destination = ROOT / "artifacts" / "recommender.joblib"
    destination.parent.mkdir(exist_ok=True)
    joblib.dump(index, destination, compress=3)
    report = diagnose(index, tables["movies"])
    report["index_sha256"] = file_hash(destination)
    write_json(ROOT / "reports" / "recommendation_summary.json", report)
    lines = ["# 内容推荐与诊断报告", "", f"数据版本：`{manifest['data_version']}`。", "",
             "基础版本使用类型、关键词和简介 TF-IDF，人物版本增加全部导演及出演顺序前三位演员。各字段先归一化，再乘权重平方根后拼接并归一化；权重见 config.yaml。多电影输入使用等权归一化偏好向量。", "",
             "候选先应用筛选，再排除全部种子电影；按余弦相似度、固定先验加权评分、票数、电影 ID 排序。无偏好或没有正相似候选时，以至少 50 票的加权榜单兜底。", "",
             "| 版本 | 固定种子数 | 不同推荐电影数 | 候选库覆盖率 | 列表内多样性 |", "| --- | ---: | ---: | ---: | ---: |"]
    for row in report["modes"]:
        lines.append(f"| {row['mode']} | {row['seeds']} | {row['unique_recommended']} | {row['catalog_coverage']:.2%} | {row['mean_list_diversity']:.3f} |")
    lines += ["", "种子 ID：" + "、".join(str(mid) for mid in report["seed_ids"]) + "。逐项结果及推荐理由见 recommendation_examples.csv。", "",
              "覆盖率只针对这些固定种子，不代表全库检索覆盖；多样性定义为 1 减去列表电影间平均内容相似度，不直接等同于推荐质量。", "",
              "当前数据没有用户交互和真实偏好标签，因此不报告用户级 Precision/Recall，也不将相似度解释为用户喜欢的概率。尚未进行人工偏好标注。", ""]
    (ROOT / "reports" / "RECOMMENDATION.md").write_text("\n".join(lines), encoding="utf-8")
    return report
