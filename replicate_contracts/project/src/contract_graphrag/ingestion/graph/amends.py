"""AMENDS links between CUAD contracts, read from their file names.

What: find which contracts are amendments and which agreement each one
changes, as (amendment, agreement) pairs for the AMENDS relationship.

Why: CUAD names an amendment after its base agreement plus a suffix
("..._AMENDMENT", "..._SECONDAMENDMENT"), so the names already say who amends
whom; no LLM call is needed (decision D3 of the phase 3 plan). Every amendment
points to the base agreement, as spec 4.3 states ("Federated Second
Amendment amends the Services Agreement"). Other suffixes, such as _POWEROF
(a power of attorney), are not amendments.
"""

import re

# "_AMENDMENT", "_SECONDAMENDMENT", "_THIRDAMENDMENT"... at the end of the name.
_AMENDMENT = re.compile(r"_(?:[A-Z]+)?AMENDMENT$")


def amendment_links(contract_keys: list[str]) -> list[tuple[str, str]]:
    """(amendment key, base agreement key) pairs, in the order of contract_keys.

    An amendment whose base agreement is not among the keys gets no pair: an
    AMENDS edge to a contract that is not loaded would point to nothing.
    """
    present = set(contract_keys)
    links = []
    for key in contract_keys:
        match = _AMENDMENT.search(key)
        if match and key[: match.start()] in present:
            links.append((key, key[: match.start()]))
    return links
