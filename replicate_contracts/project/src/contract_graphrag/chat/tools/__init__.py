"""The agent tools (spec section 5): plain functions the agent of phase 5 calls.

TOOLS is the toolset in the order of the spec. Each docstring is the
description the LLM reads to choose a tool.
"""

from contract_graphrag.chat.tools.graph_tools import filter_contracts, get_contract_details, get_graph_context
from contract_graphrag.chat.tools.text_tools import search_chunks

TOOLS = [search_chunks, get_graph_context, filter_contracts, get_contract_details]
