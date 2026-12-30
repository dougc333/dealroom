"""Tests for the document names we give OpenArch.

OpenArch cuts document names at 100 characters. A longer name is stored cut,
so looking it up again by the full name finds nothing and a second document
is created on every run. document_name returns a name that already fits, so
the name we look up is the name OpenArch stored.
"""

from contract_graphrag.openarch.client import document_name
from contract_graphrag.openarch.constants import MAX_NAME_LENGTH

LONG = (
    "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-"
    "SERVICES AGREEMENT_SECONDAMENDMENT.pdf"
)  # 105 characters: a real contract file name of the subset


def test_short_names_are_kept():
    name = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT.PDF"
    assert document_name(name) == name


def test_long_names_fit_and_keep_the_extension():
    name = document_name(LONG)
    assert len(name) <= MAX_NAME_LENGTH
    assert name.startswith("FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020")
    assert name.endswith(".pdf")


def test_long_names_are_stable_and_distinct():
    # Same input, same name on every run (or the lookup would miss again).
    assert document_name(LONG) == document_name(LONG)
    # Two long names that differ only after character 100 must not collide.
    other = LONG.replace("SECONDAMENDMENT", "SECONDAMENDMENTS")
    assert document_name(other) != document_name(LONG)
