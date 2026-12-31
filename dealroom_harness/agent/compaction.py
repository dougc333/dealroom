"""3-tier context compaction with Multi-Head Recurrent Memory (MHM-LRU).

Reference: planrecurrent.md (Multi-Head Recurrent Memory Agents, arXiv:2607.01523).
Partitions session memory into H independent heads updated one at a time via LRU
selection so the other H - 1 heads stay structurally shielded across compactions.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence

from dealroom_harness.tokens import count_message_tokens, count_tokens
from dealroom_harness.types import LMCallable, Message
from tools.file_numbers import FileNumbers, from_ranges, ranges

MEMORY_HEADER = "[Recurrent Memory Bank (Multi-Head LRU)]"
PINNED_FILES_HEADER = "[Pinned Exact VDR Filenames — use ONLY these exact names]: "
PINNED_NUMBERS_HEADER = "[Files seen so far, as number name. Use the number]: "
_ALSO_SEEN = "Also seen, by number only: "
_TOOL_RESULT_PREFIX = "Tool "
_TRUNC_MARKER = "\n...[truncated]..."
_FILENAME_RE = re.compile(
    r"\b([A-Za-z0-9][A-Za-z0-9._-]{1,100}\.(?:xlsx|docx|pdf|eml|csv|txt|pptx|md))\b",
    re.IGNORECASE,
)


def _extract_pinned_filenames(messages: Sequence[Message], files: Optional[FileNumbers] = None) -> List[str]:
    """Every exact VDR file name in the messages, the last one mentioned first.

    The pattern can't read names with spaces, brackets and the like. Those are looked up in `files`, the real list.
    """
    odd = [n for n in files.names() if not _FILENAME_RE.fullmatch(n)] if files else []
    last: Dict[str, str] = {}
    for m in messages:
        text = str(m.get("content") or "")
        low_text = text.lower()
        found = [(match.start(), match.group(1)) for match in _FILENAME_RE.finditer(text)]
        found += [(at, text[at:at + len(n)]) for n in odd if (at := low_text.rfind(n)) >= 0]
        for _, name in sorted(found):
            low = name.lower()
            if low != "task.json":
                last.pop(low, None)
                last[low] = name
    return list(last.values())[::-1]


def _pinned_line(messages: Sequence[Message], max_tokens: int, files: Optional[FileNumbers] = None) -> str:
    """The files seen so far, for after a compaction. There is no limit on how many, only on the tokens.

    Names come first, the latest first. When `max_tokens` is reached, the rest is kept by number, "12-57, 90", so no file is lost.
    Without `files` (no data room on disk) there are no numbers: then it says how many names were left out.
    """
    names = _extract_pinned_filenames(messages, files)
    if files is None:
        kept = _fit(names, max_tokens - count_tokens(PINNED_FILES_HEADER) - 12)
        left = len(names) - len(kept)
        return PINNED_FILES_HEADER + ", ".join(kept) + (f" (and {left} more: look them up in the manifest)" if left else "") if names else ""
    seen = list(dict.fromkeys(n for name in names for n in files.named(name)))
    for m in messages:  # numbers that an earlier compaction kept without their name
        for text in re.findall(re.escape(_ALSO_SEEN) + r"([\d, -]+)", str(m.get("content") or "")):
            seen += [n for n in from_ranges(text) if n < len(files.paths) and n not in seen]
    if not seen:
        return ""

    def entry(n: int) -> str:
        path = files.paths[n]
        name = path.rsplit("/", 1)[-1]
        return f"{n} {path if len(files.named(name)) > 1 else name}"

    kept = _fit([entry(n) for n in seen], max_tokens - count_tokens(PINNED_NUMBERS_HEADER))
    while True:
        rest = _ALSO_SEEN + ranges(seen[len(kept):]) if len(kept) < len(seen) else ""
        line = PINNED_NUMBERS_HEADER + "; ".join(kept) + ("\n" + rest if rest else "")
        if not kept or count_tokens(line) <= max_tokens:
            return line
        kept = kept[: len(kept) * 3 // 4]


def _fit(items: List[str], max_tokens: int) -> List[str]:
    used, out = 0, []
    for x in items:
        used += count_tokens(x) + 1
        if used > max_tokens:
            break
        out.append(x)
    return out


def clip_tool_result(content: str, context_budget: int) -> str:
    """Cap a single tool output to max(200, context_budget // 2) tokens."""
    if not content:
        return ""
    cap_tokens = max(200, context_budget // 2)
    if count_tokens(content) <= cap_tokens:
        return content
    max_chars = max(0, cap_tokens * 4 - len(_TRUNC_MARKER))
    clipped = content[:max_chars] + _TRUNC_MARKER
    while clipped and count_tokens(clipped) > cap_tokens:
        max_chars = max(0, max_chars - 32)
        clipped = content[:max_chars] + _TRUNC_MARKER
    return clipped


def _cap_to_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if count_tokens(text) <= max_tokens:
        return text
    limit_chars = max(0, max_tokens * 4)
    out = text[:limit_chars].rstrip()
    while out and count_tokens(out) > max_tokens:
        limit_chars = max(0, limit_chars - 16)
        out = text[:limit_chars].rstrip()
    return out


class MultiHeadMemory:
    """Partitioned H-head recurrent memory updated with MHM-LRU select-then-update."""

    def __init__(self, num_heads: int = 4) -> None:
        if num_heads < 1:
            raise ValueError("num_heads must be >= 1")
        self.num_heads = num_heads
        self.heads: List[str] = [""] * num_heads
        self.last_updated: List[int] = [-1] * num_heads
        self.step: int = 0

    def select_head(self) -> int:
        """Select least-recently-updated head (fills empty heads 0, 1, ..., H-1 first)."""
        return min(range(self.num_heads), key=lambda i: (self.last_updated[i], i))

    def has_content(self) -> bool:
        return any(bool(h.strip()) for h in self.heads)

    def render(self, *, head_indices: Optional[List[int]] = None) -> str:
        indices = head_indices if head_indices is not None else list(range(self.num_heads))
        lines: List[str] = []
        for i in indices:
            if 0 <= i < self.num_heads and self.heads[i].strip():
                lines.append(f"[Head {i}]: {self.heads[i].strip()}")
        if not lines:
            return ""
        return MEMORY_HEADER + "\n" + "\n".join(lines)


def _format_evicted(messages: List[Message], max_chars: int = 12_000) -> str:
    chunks: List[str] = []
    used = 0
    for msg in messages:
        role = msg.get("role", "user").upper()
        content = msg.get("content", "")
        if len(content) > 1200:
            content = content[:1200] + " ...[truncated]"
        line = f"{role}: {content}"
        if used + len(line) > max_chars:
            rem = max(0, max_chars - used)
            if rem > 40:
                chunks.append(line[:rem])
            break
        chunks.append(line)
        used += len(line) + 1
    return "\n".join(chunks)


def update_one_head(
    mhm: MultiHeadMemory,
    evicted_messages: List[Message],
    aux_lm: LMCallable,
    max_tokens_per_head: int,
) -> int:
    """Update exactly ONE head (selected by MHM-LRU), shielding all other H - 1 heads."""
    k = mhm.select_head()
    other_lines = [
        f"[Head {i}]: {mhm.heads[i].strip()}"
        for i in range(mhm.num_heads)
        if i != k and mhm.heads[i].strip()
    ]
    other_text = "\n".join(other_lines) if other_lines else "(empty)"
    cur_head_text = mhm.heads[k].strip() or "(empty)"
    evicted_text = _format_evicted(evicted_messages)
    max_words = max(40, int(max_tokens_per_head * 0.65))

    prompt: List[Message] = [
        {
            "role": "system",
            "content": (
                f"You are updating ONLY Memory Head {k} of a {mhm.num_heads}-head memory bank. "
                f"Write a concise factual summary under {max_words} words. "
                "Preserve exact dollar amounts, percentages, dates, entity names, permit/contract/docket IDs, "
                "citations, and user constraints. If Head "
                f"{k} already has content, merge the new evicted facts into it without dropping important existing facts. "
                "Do NOT repeat facts already stored in the read-only other heads. "
                "Ignore verbose raw tool output and filler."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Other heads (READ-ONLY, do not repeat):\n{other_text}\n\n"
                f"Current content of Head {k} (to update):\n{cur_head_text}\n\n"
                f"Newly evicted conversation turns:\n{evicted_text}"
            ),
        },
    ]

    candidate = ""
    try:
        candidate = aux_lm(prompt) or ""
    except Exception as exc:
        # Handle OutputTruncated (carries partial .text) and any other failure safely
        candidate = str(getattr(exc, "text", "") or "")

    candidate = candidate.strip()
    if candidate:
        mhm.heads[k] = _cap_to_tokens(candidate, max_tokens_per_head)
    # Advance LRU clock even if reply was empty so we don't pin-loop one failing head forever
    mhm.step += 1
    mhm.last_updated[k] = mhm.step
    return k


def _find_current_user_idx(messages: List[Message], current_user_msg: str) -> int:
    for idx in range(len(messages) - 1, 0, -1):
        if messages[idx].get("role") == "user" and messages[idx].get("content") == current_user_msg:
            return idx
    for idx in range(len(messages) - 1, 0, -1):
        if messages[idx].get("role") == "user":
            return idx
    return max(0, len(messages) - 1)


def _is_tool_result_msg(msg: Message) -> bool:
    if msg.get("role") != "user":
        return False
    c = msg.get("content", "")
    return c.startswith(_TOOL_RESULT_PREFIX) and " returned:" in c[:120]


def _is_memory_msg(msg: Message) -> bool:
    return msg.get("role") == "user" and msg.get("content", "").startswith(MEMORY_HEADER)


def compact_messages(
    messages: List[Message],
    context_budget: int,
    aux_lm: LMCallable,
    current_user_msg: str,
    mhm: Optional[MultiHeadMemory] = None,
    files: Optional[FileNumbers] = None,
) -> List[Message]:
    """Compact conversation messages using 3 tiers to guarantee token budget compliance.

    Fast path: unchanged if already <= context_budget.
    Tier 1: shorten older tool-result messages before the active turn (no LLM call).
    Tier 2: MHM-LRU select-then-update on ONE head via aux_lm.
    Tier 3: hard safety fallback guaranteeing count_message_tokens(result) <= context_budget.
    """
    if count_message_tokens(messages) <= context_budget:
        return list(messages)
    if not messages:
        return []

    bank = mhm if mhm is not None else MultiHeadMemory(num_heads=4)
    max_tokens_per_head = min(400, max(100, context_budget // 24))

    msgs = [dict(m) for m in messages]
    # Harvest exact VDR filenames BEFORE any tier compacts or trims messages. They may take a quarter of the budget.
    pinned_line = _pinned_line(msgs, context_budget // 4, files)
    cur_idx = _find_current_user_idx(msgs, current_user_msg)

    # Tier 1: Cheap — shorten old tool-result messages strictly before the active turn
    tier1_changed = False
    for idx in range(1, cur_idx):
        if _is_tool_result_msg(msgs[idx]) and len(msgs[idx].get("content", "")) > 180:
            header = msgs[idx]["content"].split("\n", 1)[0][:100]
            msgs[idx] = {
                "role": "user",
                "content": f"{header} [Earlier tool output omitted to stay within context budget.]",
            }
            tier1_changed = True
    if tier1_changed:
        # The shortened outputs held file names too, so the list goes in here as well, in place of an older one
        shorter = [m for m in msgs[1:] if not _is_memory_msg(m)]
        memory = "\n\n".join(x for x in (bank.render() or MEMORY_HEADER, pinned_line) if x)
        if pinned_line or bank.has_content():
            shorter.insert(0, {"role": "user", "content": memory})
        shorter.insert(0, msgs[0])
        if count_message_tokens(shorter) <= context_budget:
            return shorter

    # Tier 2: MHM-LRU select-then-update on evicted older turns (excluding existing memory bank)
    system_msg = msgs[0]
    cur_idx = _find_current_user_idx(msgs, current_user_msg)
    older = [m for m in msgs[1:cur_idx] if not _is_memory_msg(m)]
    if older:
        update_one_head(bank, older, aux_lm, max_tokens_per_head)

    tail = msgs[cur_idx:]
    rendered_mem = bank.render()
    if pinned_line:
        rendered_mem = (f"{rendered_mem}\n\n{pinned_line}" if rendered_mem else f"{MEMORY_HEADER}\n{pinned_line}")
    rebuilt: List[Message] = [dict(system_msg)]
    if rendered_mem:
        rebuilt.append({"role": "user", "content": rendered_mem})
    rebuilt.extend(dict(m) for m in tail)

    if count_message_tokens(rebuilt) <= context_budget:
        return rebuilt

    # Tier 3: Hard safety fallback — keep system_msg + memory_msg + current_user + most recent tail
    cur_entry = dict(tail[0]) if tail else {"role": "user", "content": current_user_msg}
    after_cur = [dict(m) for m in tail[1:]]

    # First keep as many trailing messages as fit with full memory view
    base_prefix: List[Message] = [dict(system_msg)]
    if rendered_mem:
        base_prefix.append({"role": "user", "content": rendered_mem})
    base_prefix.append(cur_entry)

    if count_message_tokens(base_prefix) <= context_budget:
        kept_tail: List[Message] = []
        for msg in reversed(after_cur):
            candidate = base_prefix + [msg] + kept_tail
            if count_message_tokens(candidate) <= context_budget:
                kept_tail.insert(0, msg)
            else:
                break
        # If even the latest tool result alone didn't fit, clip its content
        if not kept_tail and after_cur:
            latest = dict(after_cur[-1])
            room = context_budget - count_message_tokens(base_prefix) - 8
            if room > 16:
                latest["content"] = _cap_to_tokens(latest.get("content", ""), room)
                cand = base_prefix + [latest]
                if count_message_tokens(cand) <= context_budget:
                    kept_tail.append(latest)
        return base_prefix + kept_tail

    # Drop oldest heads from the rendered view for this call only (do not erase bank.heads)
    if bank.has_content():
        by_recency = sorted(
            [i for i in range(bank.num_heads) if bank.heads[i].strip()],
            key=lambda i: -bank.last_updated[i],
        )
        for keep_n in range(len(by_recency) - 1, 0, -1):
            sub_render = bank.render(head_indices=sorted(by_recency[:keep_n]))
            cand = [dict(system_msg), {"role": "user", "content": sub_render}, cur_entry]
            if count_message_tokens(cand) <= context_budget:
                return cand

    # Still over budget without memory message: drop memory message for this call
    minimal = [dict(system_msg), cur_entry]
    if count_message_tokens(minimal) <= context_budget:
        return minimal

    # Extreme budget edge case: trim current_user_msg (and system_msg only if required)
    sys_copy = dict(system_msg)
    cur_copy = dict(cur_entry)
    if pinned_line and pinned_line not in cur_copy.get("content", ""):
        cur_copy["content"] = f"{pinned_line}\n\n{cur_copy.get('content', '')}"
    overhead = 12
    avail = max(0, context_budget - overhead)
    sys_tokens = count_tokens(sys_copy.get("content", ""))
    cur_tokens = count_tokens(cur_copy.get("content", ""))
    if sys_tokens >= avail:
        # Allocate half to system, half to current user
        half = max(0, avail // 2)
        sys_copy["content"] = _cap_to_tokens(sys_copy.get("content", ""), half)
        cur_copy["content"] = _cap_to_tokens(cur_copy.get("content", ""), max(0, avail - count_tokens(sys_copy["content"])))
    else:
        room_for_cur = max(0, avail - sys_tokens)
        if cur_tokens > room_for_cur:
            cur_copy["content"] = _cap_to_tokens(cur_copy.get("content", ""), room_for_cur)
    result = [sys_copy, cur_copy]
    # Final guaranteed shrink loop
    while count_message_tokens(result) > context_budget and len(cur_copy["content"]) > 0:
        cur_copy["content"] = cur_copy["content"][:-16]
    while count_message_tokens(result) > context_budget and len(sys_copy["content"]) > 0:
        sys_copy["content"] = sys_copy["content"][:-16]
    return result
