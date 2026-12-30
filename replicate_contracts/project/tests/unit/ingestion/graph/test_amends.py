"""Tests for AMENDS links from CUAD file names (phase 3, Task 2, decision D3).

CUAD names an amendment after the agreement it changes, plus a suffix
(_AMENDMENT, _SECONDAMENDMENT). The links come from those names, with no LLM.
"""

from contract_graphrag.ingestion.graph.amends import amendment_links

BASE = "FEDERATEDGOVERNMENTINCOMESECURITIESINC_04_28_2020-EX-99.SERV AGREE-SERVICES AGREEMENT"
FIRST = BASE + "_AMENDMENT"
SECOND = BASE + "_SECONDAMENDMENT"
POWER = BASE + "_POWEROF"
VITAMIN = "VITAMINSHOPPECOMINC_09_13_1999-EX-10.26-SPONSORSHIP AGREEMENT"


def test_federated_chain():
    # Every amendment points to the agreement it changes (spec 4.3: "Federated
    # Second Amendment amends the Services Agreement"), newer -> older.
    keys = [VITAMIN, BASE, FIRST, POWER, SECOND]
    assert amendment_links(keys) == [(FIRST, BASE), (SECOND, BASE)]


def test_power_of_attorney_is_not_an_amendment():
    assert amendment_links([BASE, POWER]) == []


def test_amendment_without_its_base_is_skipped():
    # Nothing to point to: no link, rather than an edge to a missing contract.
    assert amendment_links([FIRST, SECOND]) == []
    # The second amendment does not need the first one to be there.
    assert amendment_links([BASE, SECOND]) == [(SECOND, BASE)]
