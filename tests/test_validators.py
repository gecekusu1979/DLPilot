import random
from dlpilot.validators import valid_tckn, luhn_ok, valid_iban_tr
from dlpilot.data.generator import make_tckn, make_luhn_card, make_iban_tr

def test_generated_pass_validators():
    rng = random.Random(1)
    for _ in range(200):
        assert valid_tckn(make_tckn(rng))
        assert luhn_ok(make_luhn_card(rng))
        assert valid_iban_tr(make_iban_tr(rng))

def test_invalid_rejected():
    assert not valid_tckn("12345678901")
    assert not luhn_ok("1234 5678 9012 3456")
    assert not luhn_ok("0000 0000 0000 0000")
    assert not valid_iban_tr("TR00 0000 0000 0000 0000 0000 00")
