"""Instructions and inputs for the two extraction passes.

What: the fixed instructions of pass 1 (the preamble: title, dates, parties)
and pass 2 (each chunk: clauses, governing law, term), and the function that
builds the input of pass 2.

Why these rules: every fact is later kept only if its quote is in the chunk
(verify.py) and its value is in its quote (Task 5), so the model is told to
copy, not to paraphrase. Names follow the ground truth's conventions (short
jurisdiction name, legal party name), since compare_graphs counts a
different name as a different fact. The party list from pass 1 is given to
pass 2 so that "Client" in chunk 20 is known to be Vitamin Shoppe.
"""

from contract_graphrag.ingestion.extraction.facts import PartyFact

_QUOTE_RULES = """\
Quotes:
- Every quote must be copied word for word from the text given, with the same
  case and punctuation. Never paraphrase, shorten inside, or join two places.
- Keep each quote to the shortest passage that proves the fact.
- Text in brackets such as [*****] is redacted: never guess what it hides."""

HEADER_INSTRUCTIONS = f"""\
You read the first part of a commercial contract and return its header.

- title: the agreement's name as written, in title case (e.g. "Sponsorship Agreement").
- contract_type: the kind of agreement in one or two words (e.g. "Sponsorship"), or null.
- agreement_date, effective_date: calendar dates (YYYY-MM-DD) when the text gives
  them, else null.
- parties: every company or person that signs. For each:
  - name: the full legal name as written (e.g. "Excite, Inc.").
  - role: the defined term the contract uses for that party (e.g. "Client"); if the
    contract only uses a short form of the name, use that short form (e.g. "Excite").
  - aliases: every name the contract defines for the party, including the role.
  - quote: the passage that introduces the party.
- quote: the passage that names the agreement.

{_QUOTE_RULES}"""

# What each category means, as CUAD's annotators defined it (CUAD_v1_README.txt,
# "Category List"; CUAD is CC BY 4.0). Sent with the names because a bare name
# let the model guess: on the first Vitamin Shoppe run it filed "Client will
# retain all right" under IP Ownership Assignment and an estimate "not
# guaranteed" under Minimum Commitment (Task 6 review).
CATEGORY_DEFINITIONS: dict[str, str] = {
    "Most Favored Nation": "Is there a clause that if a third party gets better terms on the licensing or sale of technology/goods/services described in the contract, the buyer of such technology/goods/services under the contract shall be entitled to those better terms?",
    "Competitive Restriction Exception": "This category includes the exceptions or carveouts to Non-Compete, Exclusivity and No-Solicit of Customers.",
    "Non-Compete": "Is there a restriction on the ability of a party to compete with the counterparty or operate in a certain geography or business or technology sector?",
    "Exclusivity": 'Is there an exclusive dealing commitment with the counterparty? This includes a commitment to procure all "requirements" from one party of certain technology, goods, or services or a prohibition on licensing or selling technology, goods or services to third parties, or a prohibition on collaborating or working with other parties, whether during the contract or after the contract ends (or both).',
    "No-Solicit Of Customers": "Is a party restricted from contracting or soliciting customers or partners of the counterparty, whether during the contract or after the contract ends (or both)?",
    "No-Solicit Of Employees": "Is there a restriction on a party's soliciting or hiring employees and/or contractors from the counterparty, whether during the contract or after the contract ends (or both)?",
    "Non-Disparagement": "Is there a requirement on a party not to disparage the counterparty?",
    "Termination For Convenience": "Can a party terminate this contract without cause (solely by giving a notice and allowing a waiting period to expire)?",
    "Rofr/Rofo/Rofn": "Is there a clause granting one party a right of first refusal, right of first offer or right of first negotiation to purchase, license, market, or distribute equity interest, technology, assets, products or services?",
    "Change Of Control": "Does one party have the right to terminate or is consent or notice required of the counterparty if such party undergoes a change of control, such as a merger, stock sale, transfer of all or substantially all of its assets or business, or assignment by operation of law?",
    "Anti-Assignment": "Is consent or notice required of a party if the contract is assigned to a third party?",
    "Revenue/Profit Sharing": "Is one party required to share revenue or profit with the counterparty for any technology, goods, or services?",
    "Price Restrictions": "Is there a restriction on the ability of a party to raise or reduce prices of technology, goods, or services provided?",
    "Minimum Commitment": "Is there a minimum order size or minimum amount or units per-time period that one party must buy from the counterparty under the contract?",
    "Volume Restriction": "Is there a fee increase or consent requirement, etc. if one party's use of the product/services exceeds certain threshold?",
    "Ip Ownership Assignment": "Does intellectual property created by one party become the property of the counterparty, either per the terms of the contract or upon the occurrence of certain events?",
    "Joint Ip Ownership": "Is there any clause providing for joint or shared ownership of intellectual property between the parties to the contract?",
    "License Grant": "Does the contract contain a license granted by one party to its counterparty?",
    "Non-Transferable License": "Does the contract limit the ability of a party to transfer the license being granted to a third party?",
    "Affiliate License-Licensor": "Does the contract contain a license grant by affiliates of the licensor or that includes intellectual property of affiliates of the licensor?",
    "Affiliate License-Licensee": "Does the contract contain a license grant to a licensee (incl. sublicensor) and the affiliates of such licensee/sublicensor?",
    "Unlimited/All-You-Can-Eat-License": 'Is there a clause granting one party an "enterprise," "all you can eat" or unlimited usage license?',
    "Irrevocable Or Perpetual License": "Does the contract contain a license grant that is irrevocable or perpetual?",
    "Source Code Escrow": "Is one party required to deposit its source code into escrow with a third party, which can be released to the counterparty upon the occurrence of certain events (bankruptcy, insolvency, etc.)?",
    "Post-Termination Services": "Is a party subject to obligations after the termination or expiration of a contract, including any post-termination transition, payment, transfer of IP, wind-down, last-buy, or similar commitments?",
    "Audit Rights": "Does a party have the right to audit the books, records, or physical locations of the counterparty to ensure compliance with the contract?",
    "Uncapped Liability": "Is a party's liability uncapped upon the breach of its obligation in the contract? This also includes uncap liability for a particular type of breach such as IP infringement or breach of confidentiality obligation.",
    "Cap On Liability": "Does the contract include a cap on liability upon the breach of a party's obligation? This includes time limitation for the counterparty to bring claims or maximum amount for recovery.",
    "Liquidated Damages": "Does the contract contain a clause that would award either party liquidated damages for breach or a fee upon the termination of a contract (termination fee)?",
    "Warranty Duration": "What is the duration of any warranty against defects or errors in technology, products, or services provided under the contract?",
    "Insurance": "Is there a requirement for insurance that must be maintained by one party for the benefit of the counterparty?",
    "Covenant Not To Sue": "Is a party restricted from contesting the validity of the counterparty's ownership of intellectual property or otherwise bringing a claim against the counterparty for matters unrelated to the contract?",
    "Third Party Beneficiary": "Is there a non-contracting party who is a beneficiary to some or all of the clauses in the contract and therefore can enforce its rights against a contracting party?",
}

_CATEGORY_LIST = "\n".join(f"- {name}: {text}" for name, text in CATEGORY_DEFINITIONS.items())

# Near misses seen on the first Vitamin Shoppe run and in the audit of the
# first full evaluation (Task 6b), written as general rules.
_NOT_A_MATCH = """\
Common near misses, which do NOT belong to the category named:
- An estimate or target that is not guaranteed is not a Minimum Commitment.
- A party keeping ("retains") its own intellectual property is not
  Ip Ownership Assignment: that needs IP to pass to the other party.
- A disclaimer of warranties with no time period is not Warranty Duration.
- A right to terminate after a breach or a named event is not Termination
  For Convenience, which needs no cause.
- Keeping the agreement confidential or approving press releases is not
  Non-Disparagement.
- Limits on showing competitors' advertising are not Price Restrictions,
  which are about raising or lowering prices.
- A right to terminate on force majeure, insolvency, a change in law, or a
  decision not to renew at expiry is not Termination For Convenience.
- A sentence saying the agreement gives no rights or benefits to anyone
  other than the parties is the opposite of Third Party Beneficiary; the
  parties' successors and assigns are not third parties either.
- A non-exclusive grant, or a statement that the agreement is not
  exclusive, is not Exclusivity; nor is "subject exclusively to the terms
  of this Agreement"."""

CHUNK_INSTRUCTIONS = f"""\
You read one passage of a commercial contract and return the facts it states.
The parties of the contract are listed before the passage.

clauses: every clause in the passage that belongs to one of these categories
(CUAD), with its category spelled exactly as listed. Each category comes with
the question CUAD asks of it; a clause belongs only if the passage itself
answers that question with yes:
{_CATEGORY_LIST}
A sentence about a related topic is not enough. If you are not sure a clause
fits its definition, leave it out.
{_NOT_A_MATCH}
For each clause:
- binds: the parties the clause imposes an obligation or restriction on.
- benefits: the parties the clause grants a right or protection to.
- A clause that applies to both parties ("each party", "either party",
  "neither party") binds and benefits both. A party the clause does not
  concern gets no entry. Name parties as in the list (name or alias).
One entry per category: if the passage holds several sentences of the same
category, quote the main one and list the parties of all of them.

jurisdiction: the law that governs the contract, by the short name of the state
or country (e.g. "California", not "State of California"), or null.

term: the duration of the contract, or null.
- term_text: the sentence that sets the term.
- expiration_date: only if the text gives a calendar date, else null.
- auto_renew: true or false if the passage says whether it renews, else null.
- notice_period_days: days of notice to stop a renewal, if stated, else null.

Return empty lists and nulls when the passage states none of these.

{_QUOTE_RULES}"""


def chunk_input(chunk_text: str, parties: list[PartyFact]) -> str:
    """The input of pass 2: the parties with their aliases, then the passage."""
    lines = ["Parties of this contract:"]
    for party in parties:
        aliases = ", ".join(f'"{alias}"' for alias in party.aliases) or "none"
        lines.append(f'- {party.name} (role "{party.role}"; also called: {aliases})')
    lines += ["", "Passage:", chunk_text]
    return "\n".join(lines)


# The second pass (Task 6b): one small yes/no question per extracted clause.
# The audit of the first evaluation found that most clauses CUAD lacks were
# wrong labels: the extraction, asked for everything at once, took a clause
# on the same topic for a match. One question on one clause is answered better.
# The first check read the questions too literally and dropped true clauses
# (all 8 Uncapped Liability): CUAD's reading of those categories is now given.
CHECK_INSTRUCTIONS = f"""\
You check one clause found in a commercial contract. You get its category, the
question CUAD asks of that category, the clause, and the passage around it.

fits: true if the passage itself answers the category's question with yes.
A sentence about a related topic is not enough, and neither is a clause that
says the opposite. If the clause given is only a heading or a weak sentence,
judge the passage: fits is true when the passage holds a clause of the category.
reason: one sentence, quoting the decisive words. Write it before deciding.

{_NOT_A_MATCH}

How CUAD's annotators read some categories, which a literal reading misses:
- Cap On Liability includes excluding kinds of damages (e.g. "neither party
  shall be liable for any indirect, incidental or consequential damages"),
  not only a maximum amount or a time limit for claims.
- Uncapped Liability includes an exception to a limitation of liability (e.g.
  "except for its indemnification obligations or gross negligence") and an
  indemnity for a party's breach with no limit stated.
- Anti-Assignment includes a ban on assigning the agreement, an assignment
  in breach of a non-assignment section, and the agreement ending
  automatically when it is assigned."""


def check_input(category: str, quote: str, passage: str) -> str:
    """The input of the check: the category with its question, the clause, the passage."""
    return "\n".join(
        [
            f"Category: {category}",
            f"Question: {CATEGORY_DEFINITIONS[category]}",
            "",
            "Clause:",
            quote,
            "",
            "Passage:",
            passage,
        ]
    )
