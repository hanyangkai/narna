"""The text inside a VietQR code (EMVCo, NAPAS 24/7 transfer to an account). Made here, so no account number leaves NARNA."""

from __future__ import annotations

import re

from .text_fold import fold

# Bank codes that NAPAS gives to banks taking VietQR transfers.
BANKS: dict[str, str] = {
    "970436": "Vietcombank", "970415": "VietinBank", "970418": "BIDV", "970405": "Agribank", "970407": "Techcombank",
    "970422": "MB Bank", "970416": "ACB", "970432": "VPBank", "970423": "TPBank", "970403": "Sacombank",
    "970437": "HDBank", "970441": "VIB", "970443": "SHB", "970431": "Eximbank", "970426": "MSB", "970448": "OCB",
    "970440": "SeABank", "970449": "LPBank", "970428": "Nam A Bank", "970427": "VietABank", "970409": "Bac A Bank",
    "970425": "ABBANK", "970412": "PVcomBank", "970452": "KienlongBank", "970419": "NCB", "970429": "SCB",
    "970454": "BVBank", "970430": "PGBank", "970433": "VietBank", "970438": "BaoViet Bank", "970446": "Co-opBank",
    "970400": "Saigonbank", "970424": "Shinhan Bank", "970406": "Vikki Bank", "970414": "MBV",
    "546034": "Cake", "546035": "Ubank", "963388": "Timo",
}


def _field(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def _crc(text: str) -> str:
    crc = 0xFFFF
    for byte in text.encode("ascii"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return f"{crc:04X}"


def payload(bank: str, account: str, amount: int, content: str) -> str:
    """Raises ValueError when the bank, the account or the amount cannot make a working code."""
    account = re.sub(r"[\s.-]", "", str(account or ""))
    if bank not in BANKS or not re.fullmatch(r"[A-Za-z0-9]{4,19}", account):
        raise ValueError("bank account is not valid")
    if not 0 < int(amount) < 10**13:
        raise ValueError("amount is not valid")
    words = re.sub(r"[^A-Za-z0-9 ]", " ", fold(content).upper())
    receiver = _field("00", "A000000727") + _field("01", _field("00", bank) + _field("01", account)) + _field("02", "QRIBFTTA")
    text = (
        _field("00", "01") + _field("01", "12") + _field("38", receiver) + _field("53", "704") + _field("54", str(int(amount)))
        + _field("58", "VN") + _field("62", _field("08", " ".join(words.split())[:25])) + "6304"
    )
    return text + _crc(text)
