from __future__ import annotations

from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, make_union
from sklearn.preprocessing import Normalizer


def build(n_components: int = 96, n_estimators: int = 160, seed: int = 42) -> Pipeline:
    lexical = make_union(
        TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=1, max_features=6000, sublinear_tf=True),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, max_features=8000, sublinear_tf=True),
    )
    return Pipeline([
        ("tfidf", lexical),
        ("svd", TruncatedSVD(n_components=n_components, random_state=seed)),
        ("norm", Normalizer(copy=False)),
        ("rf", RandomForestClassifier(
            n_estimators=n_estimators,
            class_weight="balanced_subsample",
            random_state=seed,
            n_jobs=1,
        )),
    ])
