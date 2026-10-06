from dlpilot.data.generator import generate


def test_synthetic_gold_offsets_point_inside_message_without_storing_values():
    events = generate(n=100, seed=7)
    annotated = [event for event in events if event.pii_spans]
    assert annotated
    for event in annotated:
        for span in event.pii_spans:
            value = event.content[span["start"]:span["end"]]
            assert value
            assert span["start"] >= 0
            assert span["end"] <= len(event.content)
            assert span["entity_type"] in {"TCKN", "TR_IBAN", "CREDIT_CARD", "SECRET"}


def test_generated_counterfactual_iban_examples_share_value_and_keep_gold_spans():
    events = generate(n=100, seed=11)
    pairs = {}
    for event in events:
        if event.pair_id:
            pairs.setdefault(event.pair_id, []).append(event)
    first_pair = next(iter(pairs.values()))
    assert len(first_pair) == 2
    values = [event.content[event.pii_spans[0]["start"]:event.pii_spans[0]["end"]]
              for event in first_pair]
    assert values[0] == values[1]
