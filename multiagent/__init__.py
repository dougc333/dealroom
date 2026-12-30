"""Standalone Multi-Agent M&A Due Diligence Deal Team (`multiagent`).

Self-contained package (pure Python 3.9+ stdlib, zero imports from other repo
directories) implementing a hierarchical Multi-Agent Deal Team:
  1. DealLeadAgent        — Extracts Deal Spine & Disclosure Schedule Charter
  2. WorkstreamAgents (7) — Parallel tool-using domain specialists
  3. ManagingPartnerAgent — Cross-workstream canonicalization, QA & report writer
"""

from multiagent.agents import run_deal_team
from multiagent.types import DealFinding, DealTeamConfig, DealTeamResult

__all__ = ["DealFinding", "DealTeamConfig", "DealTeamResult", "run_deal_team"]
