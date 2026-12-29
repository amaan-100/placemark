from app.job_pay import parse_pay


def test_monthly_stipend_range():
    monthly, label = parse_pay("Stipend: ₹15,000 - ₹25,000 per month for 6 months.")
    assert monthly == 20000
    assert "15,000" in label and "25,000" in label


def test_single_monthly_stipend():
    monthly, label = parse_pay("₹30,000/month")
    assert monthly == 30000
    assert label == "₹30,000/mo"


def test_lpa_range_and_single():
    monthly, label = parse_pay("CTC: 6-8 LPA depending on interview.")
    assert monthly == round(7 * 100_000 / 12)
    assert label == "₹6–8 LPA"

    monthly, label = parse_pay("Full-time role, up to 9 LPA.")
    assert monthly == round(9 * 100_000 / 12)
    assert label == "₹9 LPA"


def test_lakh_suffix_and_structured_field():
    monthly, label = parse_pay("", "₹20L – ₹30L")
    assert monthly == round(20 * 100_000 / 12)
    assert "20L" in label


def test_foreign_currency_stays_a_label_only():
    monthly, label = parse_pay("", "$90k–120k/yr")
    assert monthly is None
    assert label == "$90k–120k/yr"


def test_no_pay_mentioned():
    assert parse_pay("Great internship for final-year students.", "") == (None, "")
