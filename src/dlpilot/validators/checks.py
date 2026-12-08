import re

def valid_tckn(s: str) -> bool:
    """TCKN algoritması: 11 hane, ilk hane 0 değil, 10. ve 11. hane kontrolü."""
    cleaned = re.sub(r"[\s.\-/]", "", s)
    if not re.fullmatch(r"[1-9]\d{10}", cleaned):
        return False
    d = [int(c) for c in cleaned]
    if ((sum(d[0:9:2]) * 7) - sum(d[1:8:2])) % 10 != d[9]:
        return False
    return sum(d[:10]) % 10 == d[10]

def luhn_ok(s: str) -> bool:
    digits = re.sub(r"[\s.\-]", "", s)
    if (not digits.isdigit() or not 13 <= len(digits) <= 19
            or len(set(digits)) == 1):
        return False
    total = 0
    for i, c in enumerate(reversed(digits)):
        n = int(c)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0

def valid_iban(s: str) -> bool:
    iban = re.sub(r"[\s\-]", "", s).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    num = "".join(str(int(c, 36)) for c in rearranged)
    return int(num) % 97 == 1

def valid_iban_tr(s: str) -> bool:
    iban = re.sub(r"[\s\-]", "", s).upper()
    return iban.startswith("TR") and len(iban) == 26 and valid_iban(iban)


def valid_vkn(s: str) -> bool:
    """Vergi Kimlik Numarası (10 hane) kontrol basamağı algoritması."""
    cleaned = re.sub(r"[\s.\-/]", "", s)
    if not re.fullmatch(r"\d{10}", cleaned) or len(set(cleaned)) == 1:
        return False
    digits = [int(c) for c in cleaned]
    total = 0
    for i in range(9):
        tmp = (digits[i] + 9 - i) % 10
        value = (tmp * 2 ** (9 - i)) % 9
        if tmp != 0 and value == 0:
            value = 9
        total += value
    return (10 - total % 10) % 10 == digits[9]
