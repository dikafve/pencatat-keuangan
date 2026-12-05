from parser import parse_expense, parse_transactions_regex


def test_parse_basic_expenses():
    items = parse_transactions_regex("makan siang 25rb")
    assert len(items) == 1
    assert items[0].tx_type == "expense"
    assert items[0].amount == 25_000
    assert items[0].category == "makanan"
    assert items[0].note == "makan siang"

    items2 = parse_transactions_regex("kos 1,5jt")
    assert items2[0].amount == 1_500_000
    assert items2[0].category == "tagihan"

    items3 = parse_transactions_regex("bensin 50k #transport")
    assert items3[0].amount == 50_000
    assert items3[0].category == "transport"
    assert items3[0].note == "bensin"


def test_parse_rp_and_dots():
    items = parse_transactions_regex("Rp 125.000 beli sepatu")
    assert items[0].amount == 125_000
    assert items[0].category == "belanja"
    assert items[0].note == "beli sepatu"

    items_dot_suffix = parse_transactions_regex("servis motor 1.500rb")
    assert items_dot_suffix[0].amount == 1_500_000


def test_parse_quantity_does_not_override_amount():
    items = parse_transactions_regex("beli 2 kopi 50rb")
    assert items[0].amount == 50_000
    assert items[0].category == "makanan"


def test_parse_income_variants():
    gaji = parse_transactions_regex("+gaji 7,5jt")[0]
    assert gaji.tx_type == "income"
    assert gaji.amount == 7_500_000
    assert gaji.category == "gaji"

    cashback = parse_transactions_regex("dapat cashback tokped 15rb")[0]
    assert cashback.tx_type == "income"
    assert cashback.amount == 15_000
    assert cashback.category == "transfer"

    tf_masuk = parse_transactions_regex("transfer masuk dari budi 200rb")[0]
    assert tf_masuk.tx_type == "income"
    assert tf_masuk.amount == 200_000

    # Transfer keluar tetap expense
    tf_keluar = parse_transactions_regex("transfer ke mama 500rb")[0]
    assert tf_keluar.tx_type == "expense"
    assert tf_keluar.amount == 500_000


def test_parse_multiline():
    items = parse_transactions_regex("nasi padang 28rb\nparkir 3rb; +bonus 100rb")
    assert len(items) == 3
    assert [i.amount for i in items] == [28_000, 3_000, 100_000]
    assert [i.tx_type for i in items] == ["expense", "expense", "income"]


def test_backward_compatible_parse_expense():
    exp = parse_expense("25.000 kopi")
    assert exp is not None
    assert exp.amount == 25_000
    assert exp.category == "makanan"
    assert parse_expense("halo bot") is None
