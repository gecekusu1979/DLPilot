"""Baseline 2: TF-IDF (kelime + karakter n-gram) + LinearSVC."""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import make_pipeline, make_union
from sklearn.svm import LinearSVC

def build():
    feats = make_union(
        TfidfVectorizer(analyzer="word", ngram_range=(1, 2), min_df=2),
        TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2),
    )
    return make_pipeline(feats, LinearSVC(C=1.0, random_state=42))
