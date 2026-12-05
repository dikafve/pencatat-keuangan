from types import SimpleNamespace

from ai_parser import (
    AIParsedItem,
    AIParsedResponse,
    parse_receipt_with_gemini,
    parse_text_with_gemini,
)


class FakeModels:
    def __init__(self, parsed=None, exc=None):
        self._parsed = parsed
        self._exc = exc
        self.calls = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self._exc:
            raise self._exc
        return SimpleNamespace(parsed=self._parsed, text=None)


class FakeClient:
    def __init__(self, parsed=None, exc=None):
        self.models = FakeModels(parsed=parsed, exc=exc)


def test_gemini_text_multi_item():
    fake = FakeClient(
        parsed=AIParsedResponse(
            is_financial=True,
            items=[
                AIParsedItem(tx_type="expense", amount=15000, category="Makanan", note="nasi uduk"),
                AIParsedItem(tx_type="income", amount=500000, category="#Freelance", note="bayaran desain"),
            ],
        )
    )
    outcome = parse_text_with_gemini("beli nasi uduk 15rb sama dapet bayaran desain 500rb", api_key="k", client=fake)
    assert outcome is not None
    assert outcome.is_financial is True
    assert len(outcome.items) == 2
    assert outcome.items[0].category == "makanan"
    assert outcome.items[1].category == "freelance"
    assert outcome.items[1].tx_type == "income"
    assert outcome.items[0].source == "gemini"


def test_gemini_text_non_financial():
    fake = FakeClient(
        parsed=AIParsedResponse(is_financial=False, items=[], reason="Bukan transaksi")
    )
    outcome = parse_text_with_gemini("halo jam 2 ketemu yuk", api_key="k", client=fake)
    assert outcome is not None
    assert outcome.is_financial is False
    assert outcome.items == []


def test_gemini_error_returns_none_for_fallback():
    fake = FakeClient(exc=RuntimeError("quota exceeded"))
    outcome = parse_text_with_gemini("makan 25rb", api_key="k", client=fake)
    assert outcome is None


def test_gemini_receipt_ocr():
    fake = FakeClient(
        parsed=AIParsedResponse(
            is_financial=True,
            items=[
                AIParsedItem(tx_type="expense", amount=87500, category="belanja", note="Indomaret (roti, susu)"),
            ],
        )
    )
    outcome = parse_receipt_with_gemini(
        image_bytes=b"\xff\xd8\xff\xe0fakejpeg",
        mime_type="image/jpeg",
        caption="belanja bulanan",
        api_key="k",
        client=fake,
    )
    assert outcome is not None
    assert outcome.is_financial is True
    assert outcome.items[0].amount == 87500
    assert outcome.items[0].source == "gemini-ocr"
