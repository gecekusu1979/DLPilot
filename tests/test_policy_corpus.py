from dlpilot.policy.retriever import load_policy_chunks


def test_law_chunks_have_article_and_source_revision_metadata():
    chunks = load_policy_chunks()
    legal = [item for item in chunks if item.jurisdiction in {"TR", "EU"}]
    assert legal
    assert all(item.article_number for item in legal)
    assert all(item.source_url.startswith("https://") for item in legal)
    assert all(item.source_revision != "unspecified" for item in legal)
    assert all(item.metadata()["article_number"] == item.article_number for item in legal)


def test_current_transfer_articles_are_present_for_both_regimes():
    chunks = {item.chunk_id: item for item in load_policy_chunks()}
    assert chunks["KVKK-9"].article_number == "9"
    assert "kvkk.gov.tr" in chunks["KVKK-9"].source_url
    assert chunks["GDPR-46"].article_number == "46"
