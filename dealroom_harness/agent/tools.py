"""ToolRegistry, <TOOL_CALL> protocol, dealroom tool wiring, and MemorySession loop."""

from __future__ import annotations

import difflib
import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from dealroom_harness.agent.compaction import clip_tool_result, compact_messages, MultiHeadMemory
from dealroom_harness.agent.memory import FindingsStore, make_memory_tools
from dealroom_harness.agent.terminal import make_terminal_tool
from dealroom_harness.tokens import count_message_tokens, count_tokens
from tools.file_numbers import of_folder
from dealroom_harness.types import (
    AgentConfig,
    AgentResult,
    EmailRecord,
    LMCallable,
    Message,
    ParsedResponse,
    ToolCall,
    ToolResult,
    ToolSpec,
)

OPEN_TAG = "<TOOL_CALL>"
CLOSE_TAG = "</TOOL_CALL>"
_MAX_MALFORMED_STRIKES = 3


# ---------- Pure-Stdlib JSON Schema Validation ----------


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        # Crucial Python pitfall: bool is a subclass of int!
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_json_schema(instance: Any, schema: Dict[str, Any], path: str = "$") -> Optional[str]:
    """Validate `instance` against a JSON Schema subset (type, required, properties, enum, items)."""
    if not isinstance(schema, dict):
        return None

    expected_type = schema.get("type")
    if isinstance(expected_type, str):
        if not _matches_type(instance, expected_type):
            return f"{path}: expected {expected_type}, got {type(instance).__name__}"
    elif isinstance(expected_type, list):
        if not any(_matches_type(instance, t) for t in expected_type if isinstance(t, str)):
            return f"{path}: expected one of {expected_type}, got {type(instance).__name__}"

    if "enum" in schema and isinstance(schema["enum"], list):
        if not any(instance == opt and type(instance) is type(opt) for opt in schema["enum"]):
            return f"{path}: value {instance!r} must be one of {schema['enum']}"

    if isinstance(instance, dict):
        required = schema.get("required") or []
        for key in required:
            if key not in instance:
                return f"{path}: missing required property {key!r}"
        props = schema.get("properties") or {}
        if isinstance(props, dict):
            for key, subschema in props.items():
                if key in instance and isinstance(subschema, dict):
                    err = validate_json_schema(instance[key], subschema, path=f"{path}.{key}")
                    if err:
                        return err

    if isinstance(instance, list) and isinstance(schema.get("items"), dict):
        item_schema = schema["items"]
        for idx, elem in enumerate(instance):
            err = validate_json_schema(elem, item_schema, path=f"{path}[{idx}]")
            if err:
                return err

    return None


# ---------- ToolRegistry ----------


class ToolRegistry:
    """Validates and executes ToolSpecs without ever raising unhandled exceptions."""

    def __init__(self, tools: List[ToolSpec]) -> None:
        self._tools: Dict[str, ToolSpec] = {t.name: t for t in tools}

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._tools.get(name)

    def schemas(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters,
                "read_only": spec.read_only,
            }
            for spec in self._tools.values()
        ]

    def validate(self, name: str, args: Any) -> Optional[ToolResult]:
        spec = self._tools.get(name)
        if spec is None:
            return ToolResult(
                status="unknown_tool",
                content=f"Unknown tool {name!r}. Available tools: {', '.join(sorted(self._tools))}",
            )
        if not isinstance(args, dict):
            return ToolResult(
                status="invalid_args",
                content=f"Tool {name!r} arguments must be a JSON object, got {type(args).__name__}.",
            )
        err = validate_json_schema(args, spec.parameters)
        if err:
            return ToolResult(status="invalid_args", content=f"Invalid arguments for {name!r}: {err}")
        return None

    def execute(self, name: str, args: Any) -> ToolResult:
        bad = self.validate(name, args)
        if bad is not None:
            return bad
        spec = self._tools[name]
        try:
            out = spec.fn(**args)
        except Exception as exc:
            return ToolResult(status="tool_error", content=f"{type(exc).__name__}: {exc}")
        if isinstance(out, str):
            text = out
        else:
            try:
                text = json.dumps(out, indent=2, ensure_ascii=False, default=str)
            except Exception:
                text = str(out)
        return ToolResult(status="ok", content=text)


# ---------- <TOOL_CALL> Wire Protocol ----------


def render_tools(schemas: List[Dict[str, Any]]) -> str:
    """Render tool schemas and strict single-call XML protocol instructions."""
    lines = [
        "Available tools (emit AT MOST ONE tool call per turn):",
        f"To invoke a tool, output:\n{OPEN_TAG}{{\"name\": \"<tool_name>\", \"args\": {{...}}}}{CLOSE_TAG}",
        "When you have finished your investigation, respond directly with your final answer (no <TOOL_CALL> tag).",
        "",
    ]
    for s in schemas:
        lines.append(f"- {s['name']}: {s.get('description', '')}")
        lines.append(f"  parameters: {json.dumps(s.get('parameters', {}), ensure_ascii=False)}")
    return "\n".join(lines)


def format_tool_call(text: str, call: ToolCall) -> str:
    """Format an assistant turn containing optional prose and one <TOOL_CALL> block."""
    payload = json.dumps({"name": call.name, "args": call.args}, ensure_ascii=False)
    tag = f"{OPEN_TAG}{payload}{CLOSE_TAG}"
    prefix = (text or "").rstrip()
    return f"{prefix}\n{tag}" if prefix else tag


def parse_response(text: str) -> ParsedResponse:
    """Parse an assistant response using JSONDecoder.raw_decode for truncation & nesting safety."""
    if text is None:
        return ParsedResponse(text="", tool_call=None, error="Empty response.")
    open_idx = text.find(OPEN_TAG)
    if open_idx == -1:
        if CLOSE_TAG in text:
            return ParsedResponse(
                text=text.strip(),
                tool_call=None,
                error=f"Stray {CLOSE_TAG} without matching {OPEN_TAG}.",
            )
        return ParsedResponse(text=text.strip(), tool_call=None, error=None)

    lead_text = text[:open_idx].strip()
    after_open = open_idx + len(OPEN_TAG)
    ws_idx = after_open
    while ws_idx < len(text) and text[ws_idx].isspace():
        ws_idx += 1

    if ws_idx >= len(text):
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error=f"Truncated {OPEN_TAG}: missing JSON payload.",
        )

    decoder = json.JSONDecoder()
    try:
        obj, end_idx = decoder.raw_decode(text, ws_idx)
    except json.JSONDecodeError as exc:
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error=f"Malformed JSON inside {OPEN_TAG}: {exc.msg}",
        )

    # Skip whitespace after parsed JSON object and verify closing marker
    # (accept standard </TOOL_CALL> as well as DeepSeek native </｜DSML｜...> stop tags).
    tail_idx = end_idx
    while tail_idx < len(text) and text[tail_idx].isspace():
        tail_idx += 1
    if text[tail_idx : tail_idx + len(CLOSE_TAG)].upper() == CLOSE_TAG:
        after_close = tail_idx + len(CLOSE_TAG)
    elif text.startswith("</\uff5cDSML\uff5c", tail_idx) or text.startswith("</|DSML|", tail_idx):
        after_close = len(text)
    else:
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error=f"Missing or misplaced {CLOSE_TAG} immediately after JSON tool call.",
        )

    remainder = text[after_close:]
    if OPEN_TAG in remainder:
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error=f"Multiple {OPEN_TAG} blocks detected; emit at most one tool call per turn.",
        )

    if not isinstance(obj, dict):
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error="Tool call JSON must be an object with 'name' and 'args'.",
        )
    name = obj.get("name")
    args = obj.get("args", {})
    if not isinstance(name, str) or not name.strip():
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error="Tool call JSON requires a non-empty string 'name'.",
        )
    if not isinstance(args, dict):
        return ParsedResponse(
            text=lead_text,
            tool_call=None,
            error="Tool call JSON 'args' must be an object.",
        )
    return ParsedResponse(text=lead_text, tool_call=ToolCall(name=name.strip(), args=args), error=None)


# ---------- Dealroom Tool Wiring ----------


def _resolve_workbook_path(workbook: str | int, documents_dir: Optional[Path]) -> str:
    """The path of a workbook, given by its file number, path or name."""
    base = Path(documents_dir).resolve() if documents_dir is not None else None
    numbers = of_folder(base) if base is not None else None
    if numbers is not None:
        workbook = numbers.name(workbook)
    raw = Path(str(workbook)).expanduser()
    if raw.is_file():
        return str(raw.resolve())
    if base is not None and numbers is not None:
        candidate = base / raw
        if candidate.is_file():
            return str(candidate.resolve())
        for n in numbers.named(raw.name):
            return str(base / numbers.paths[n])
        books = {p: p.rsplit("/", 1)[-1].lower() for p in numbers.paths if p.lower().endswith(".xlsx") and not p.rsplit("/", 1)[-1].startswith("~$")}
        near = sorted(books) if len(books) <= 15 else sorted(books, key=lambda p: -difflib.SequenceMatcher(None, raw.name.lower(), books[p]).ratio())[:8]
        raise FileNotFoundError(
            f"Workbook not found: {workbook}. {'Available .xlsx workbooks in VDR:' if len(books) <= 15 else 'Closest real workbooks:'} {[numbers.shown(p) for p in near]}. Use the number."
        )
    return str(raw)


def _with_numbers(result: Any, documents_dir: Optional[Path]) -> Any:
    """Puts the file number in front of every document or workbook in a tool result."""
    if documents_dir is None:
        return result
    root, numbers = Path(documents_dir).resolve(), of_folder(documents_dir)

    def walk(x: Any) -> Any:
        if isinstance(x, list):
            return [walk(v) for v in x]
        if not isinstance(x, dict):
            return x
        out = {k: walk(v) for k, v in x.items()}
        key = next((k for k in ("doc_id", "workbook") if isinstance(out.get(k), str)), None)
        if key is not None and "file" not in out:
            path = out[key]
            if path.startswith(str(root)):
                path = out[key] = Path(path).relative_to(root).as_posix()
            same = numbers.named(path)
            n = numbers.number(path) if numbers.number(path) is not None else same[0] if len(same) == 1 else None
            if n is not None:
                out = {"file": n, **out}
        return out

    return walk(result)


def _fallback_read_doc(documents_dir: Path, doc_id: str | int, start_line: int = 1, max_tokens: int = 1500) -> Dict[str, Any]:
    from dealroom_harness.agent.proof import file_lines, resolve_file

    target = resolve_file(doc_id, documents_dir)[0]
    lines = file_lines(target)

    total = len(lines)
    idx = max(0, int(start_line) - 1)
    selected: List[str] = []
    used_toks = 0
    end_idx = idx
    while end_idx < total:
        ln = lines[end_idx]
        t = count_tokens(ln) + 1
        if selected and used_toks + t > max_tokens:
            break
        selected.append(f"{end_idx + 1}: {ln}")
        used_toks += t
        end_idx += 1
    return {
        "doc_id": str(target.relative_to(documents_dir.resolve())),
        "start_line": idx + 1,
        "end_line": end_idx,
        "total_lines": total,
        "text": "\n".join(selected),
    }


def build_dealroom_tools(
    lm: LMCallable,
    config: AgentConfig,
    store: FindingsStore,
    room_index: Any = None,
    emails: Optional[List[EmailRecord]] = None,
) -> List[ToolSpec]:
    """Build the full suite of read-only VDR investigation + Findings Register tools."""
    docs_dir = Path(config.documents_dir).resolve() if config.documents_dir is not None else None
    lazy_index_holder: Dict[str, Any] = {"index": room_index}
    index_lock = threading.Lock()

    def _get_room_index() -> Any:
        """The BM25 index over all files. A room of the benchmark has a stored one; any other folder gets one in memory. An error is not hidden."""
        with index_lock:
            if lazy_index_holder["index"] is None:
                if docs_dir is None:
                    raise RuntimeError("documents_dir is not configured for search_room.")
                from dealroom_harness.data import load_vdr_corpus
                from dealroom_harness.pipelines.room_index import build_or_open_vdr_index, build_room_index
                from tools.xlsx_tools import DEFAULT_ROOT

                stored = DEFAULT_ROOT in docs_dir.parents
                lazy_index_holder["index"] = build_or_open_vdr_index(docs_dir) if stored else build_room_index(load_vdr_corpus(docs_dir)[0])
            return lazy_index_holder["index"]

    def _tool_get_room_manifest(max_tokens: int = 2500, refresh: bool = False) -> Dict[str, Any]:
        from tools.room_manifest import get_room_manifest

        return get_room_manifest(
            documents_dir=str(docs_dir) if docs_dir else None,
            max_tokens=max_tokens,
            refresh=refresh,
        )

    def _tool_get_folder_manifest(folder: str, max_tokens: int = 1800) -> Dict[str, Any]:
        from tools.room_manifest import get_folder_manifest

        return get_folder_manifest(
            folder=folder,
            documents_dir=str(docs_dir) if docs_dir else None,
            max_tokens=max_tokens,
        )

    def _tool_list_sheets(workbook: str) -> Dict[str, Any]:
        from tools.xlsx_tools import list_sheets

        return _with_numbers(list_sheets(_resolve_workbook_path(workbook, docs_dir)), docs_dir)

    def _tool_search_sheets(query: str, k: int = 8) -> Dict[str, Any]:
        from tools.xlsx_tools import search_sheets

        return _with_numbers(search_sheets(query=query, k=k, root=str(docs_dir) if docs_dir else None), docs_dir)

    def _tool_query_sql(workbook: str, sql: str, max_rows: int = 200) -> Dict[str, Any]:
        from tools.xlsx_tools import query_sql

        return _with_numbers(query_sql(_resolve_workbook_path(workbook, docs_dir), sql=sql, max_rows=max_rows), docs_dir)

    def _tool_read_range(
        workbook: str,
        sheet: str,
        start_row: int = 1,
        end_row: int = 50,
        show_formulas: bool = True,
    ) -> Dict[str, Any]:
        from tools.xlsx_tools import read_range

        got = read_range(
            _resolve_workbook_path(workbook, docs_dir),
            sheet=sheet,
            start_row=start_row,
            end_row=end_row,
            show_formulas=show_formulas,
        )
        return _with_numbers(got, docs_dir)

    def _tool_formula_audit(workbook: str) -> Dict[str, Any]:
        from tools.xlsx_tools import formula_audit

        return _with_numbers(formula_audit(_resolve_workbook_path(workbook, docs_dir)), docs_dir)

    def _search_room(query: str, k: int = 8) -> Any:
        from dealroom_harness.pipelines.room_index import search_room

        return search_room(_get_room_index(), query, k=k)

    def _read_doc(doc_id: str, start_line: int = 1, max_tokens: int = 1500) -> Any:
        if docs_dir is None:
            raise RuntimeError("documents_dir is not configured for read_doc.")
        return _fallback_read_doc(docs_dir, doc_id, start_line=start_line, max_tokens=max_tokens)

    def _tool_search_room(query: str, k: int = 8) -> Any:
        return _with_numbers(_search_room(query, k), docs_dir)

    def _tool_read_doc(doc_id: str | int, start_line: int = 1, max_tokens: int = 1500) -> Any:
        name = of_folder(docs_dir).name(doc_id) if docs_dir else str(doc_id)
        return _with_numbers(_read_doc(name, start_line, max_tokens), docs_dir)

    file_ref = {"type": ["integer", "string"], "description": "File number from the manifest or a search result, for example 177"}
    tools: List[ToolSpec] = [
        ToolSpec(
            name="get_room_manifest",
            description="Return the zero-LLM data room manifest (anchors, folder rollup, entities, IDs, amounts).",
            parameters={
                "type": "object",
                "properties": {
                    "max_tokens": {"type": "integer"},
                    "refresh": {"type": "boolean"},
                },
                "required": [],
            },
            fn=_tool_get_room_manifest,
            read_only=True,
        ),
        ToolSpec(
            name="get_folder_manifest",
            description="Inspect files, headings, and spreadsheet schemas inside a specific VDR folder.",
            parameters={
                "type": "object",
                "properties": {
                    "folder": {"type": "string"},
                    "max_tokens": {"type": "integer"},
                },
                "required": ["folder"],
            },
            fn=_tool_get_folder_manifest,
            read_only=True,
        ),
        ToolSpec(
            name="list_sheets",
            description="List sheets, dimensions, headers, formula counts, and cross-sheet links for an .xlsx workbook.",
            parameters={
                "type": "object",
                "properties": {"workbook": file_ref},
                "required": ["workbook"],
            },
            fn=_tool_list_sheets,
            read_only=True,
        ),
        ToolSpec(
            name="search_sheets",
            description="BM25 search across all .xlsx spreadsheets in the data room.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer"},
                },
                "required": ["query"],
            },
            fn=_tool_search_sheets,
            read_only=True,
        ),
        ToolSpec(
            name="query_sql",
            description="Run a read-only SELECT/WITH SQL query against all sheets of an .xlsx workbook.",
            parameters={
                "type": "object",
                "properties": {
                    "workbook": file_ref,
                    "sql": {"type": "string"},
                    "max_rows": {"type": "integer"},
                },
                "required": ["workbook", "sql"],
            },
            fn=_tool_query_sql,
            read_only=True,
        ),
        ToolSpec(
            name="read_range",
            description="Read rows from an .xlsx sheet with cell coordinates, values, and raw formulas.",
            parameters={
                "type": "object",
                "properties": {
                    "workbook": file_ref,
                    "sheet": {"type": "string"},
                    "start_row": {"type": "integer"},
                    "end_row": {"type": "integer"},
                    "show_formulas": {"type": "boolean"},
                },
                "required": ["workbook", "sheet"],
            },
            fn=_tool_read_range,
            read_only=True,
        ),
        ToolSpec(
            name="formula_audit",
            description="Audit SUM() formulas vs cached values, Excel errors, and reconciliation notes in an .xlsx workbook.",
            parameters={
                "type": "object",
                "properties": {"workbook": file_ref},
                "required": ["workbook"],
            },
            fn=_tool_formula_audit,
            read_only=True,
        ),
        ToolSpec(
            name="search_room",
            description="Lexical BM25 search across all data room files (Word, Excel, PowerPoint, email, text) with grounded snippets.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "k": {"type": "integer"},
                },
                "required": ["query"],
            },
            fn=_tool_search_room,
            read_only=True,
        ),
        ToolSpec(
            name="read_doc",
            description="Read a bounded line window from a data room document starting at start_line.",
            parameters={
                "type": "object",
                "properties": {
                    "doc_id": file_ref,
                    "start_line": {"type": "integer"},
                    "max_tokens": {"type": "integer"},
                },
                "required": ["doc_id"],
            },
            fn=_tool_read_doc,
            read_only=True,
        ),
        make_terminal_tool(config),
        *make_memory_tools(store, docs_dir if config.require_quotes else None, docs_dir),
    ]

    if config.user is not None:
        user_io = config.user

        def _ask_user(question: str) -> str:
            return user_io.ask(question)

        tools.append(
            ToolSpec(
                name="ask_user",
                description="Ask the user or lead deal partner a concise clarifying question.",
                parameters={
                    "type": "object",
                    "properties": {"question": {"type": "string"}},
                    "required": ["question"],
                },
                fn=_ask_user,
                read_only=True,
            )
        )

    _ = emails  # Reserved for optional email search tool integration
    return tools


# ---------- MemorySession Agent Loop ----------


class _Timed(list):
    """A transcript that notes when each event happened, for the trace page."""

    def append(self, event: Dict[str, Any]) -> None:
        event.setdefault("at", round(time.time(), 3))
        super().append(event)


class MemorySession:
    """Bounded confirmatory diligence agent loop with MHM-LRU compaction and strict guardrails."""

    def __init__(
        self,
        lm: LMCallable,
        tools: Optional[List[ToolSpec]],
        config: AgentConfig,
    ) -> None:
        self.lm = lm
        self.config = config
        self.mode = config.mode if config.mode in ("auto", "confirm") else "auto"
        self.findings_store = FindingsStore(config.memory_dir)
        active_tools = (
            list(tools)
            if tools is not None
            else build_dealroom_tools(lm, config, self.findings_store)
        )
        self.registry = ToolRegistry(active_tools)
        self.mhm = MultiHeadMemory(num_heads=4)
        self.transcript: List[Dict[str, Any]] = _Timed()
        self.tokens_used: int = 0

        system_parts = [
            "You are a senior M&A due-diligence attorney conducting a rigorous, source-grounded red-flag review.",
            "Verify every claim, number, date, entity, permit, and contract clause against primary documents.",
            "Never access task.json or fabricate citations.",
            *(["Every file has a number: [177] in the manifest, \"file\": 177 in results. Give tools the number, not the name."] if tools is None and config.documents_dir is not None else []),
            *(["Every red flag needs quotes, copied word for word from read_doc. The code looks them up and refuses the finding if one is not in the file."] if tools is None and config.documents_dir is not None and config.require_quotes else []),
            render_tools(self.registry.schemas()),
        ]
        mem_prompt = self.findings_store.load_memory_prompt()
        if mem_prompt:
            system_parts.append(mem_prompt)
        self.messages: List[Message] = [{"role": "system", "content": "\n\n".join(system_parts)}]

    def set_mode(self, mode: str) -> None:
        if mode not in ("auto", "confirm"):
            raise ValueError(f"mode must be 'auto' or 'confirm', got {mode!r}")
        self.mode = mode

    def _check_deny_rules(self, call: ToolCall) -> Optional[str]:
        """Enforce deny rules BEFORE user approval.

        - Blocks any reference to `task.json` across ALL tools.
        - Applies all regex patterns in `config.deny_rules` to `run_terminal` commands.
        """
        serialized = json.dumps(call.args, ensure_ascii=False)
        if "task.json" in serialized.lower():
            return "Denied by zero-leakage rule: access to task.json is forbidden across all tools."

        if call.name == "run_terminal":
            cmd = str(call.args.get("cmd", ""))
            for pattern in self.config.deny_rules or []:
                try:
                    if re.search(pattern, cmd, re.I):
                        return f"Denied by terminal deny rule matching pattern {pattern!r}."
                except re.error:
                    if pattern.lower() in cmd.lower():
                        return f"Denied by terminal deny rule matching {pattern!r}."
        return None

    def _poll_steering(self) -> None:
        if self.config.user is None:
            return
        try:
            msg = self.config.user.pending_message()
        except Exception:
            return
        if msg and str(msg).strip():
            text = str(msg).strip()
            self.messages.append({"role": "user", "content": f"[User update]: {text}"})
            self.transcript.append({"event": "steering", "content": text})

    def send(self, message: str) -> AgentResult:
        """Run one bounded user turn through the tool-calling loop."""
        self.messages.append({"role": "user", "content": message})
        self.transcript.append({"event": "user", "content": message})

        aux_lm = self.config.aux_lm if self.config.aux_lm is not None else self.lm
        malformed_strikes = 0
        last_text = ""

        for turn in range(1, self.config.max_turns + 1):
            self._poll_steering()

            before_tokens = count_message_tokens(self.messages)
            before_msgs = len(self.messages)
            self.messages = compact_messages(
                self.messages,
                self.config.context_budget,
                aux_lm,
                current_user_msg=message,
                mhm=self.mhm,
                files=of_folder(self.config.documents_dir) if self.config.documents_dir is not None else None,
            )

            prompt_tokens = count_message_tokens(self.messages)
            if prompt_tokens < before_tokens or len(self.messages) < before_msgs:
                compacted_preview = "\n\n".join(
                    f"[{m.get('role', '?')}] {str(m.get('content', ''))}"
                    for m in self.messages[1:]
                )
                self.transcript.append(
                    {
                        "event": "compaction",
                        "turn": turn,
                        "before_tokens": before_tokens,
                        "after_tokens": prompt_tokens,
                        "messages_before": before_msgs,
                        "messages_after": len(self.messages),
                        "context_budget": self.config.context_budget,
                        "content": compacted_preview,
                    }
                )
            if self.tokens_used + prompt_tokens > self.config.token_budget and self.tokens_used > 0:
                return AgentResult(
                    text=last_text or "Stopped: token budget exhausted.",
                    status="token_budget",
                    transcript=list(self.transcript),
                )
            if self.tokens_used == 0 and prompt_tokens > self.config.token_budget:
                return AgentResult(
                    text="Stopped: token budget too small for initial prompt.",
                    status="token_budget",
                    transcript=list(self.transcript),
                )

            raw_reply = ""
            truncated = False
            t_lm0 = time.perf_counter()
            try:
                raw_reply = self.lm(list(self.messages))
            except Exception as exc:
                if exc.__class__.__name__ == "OutputTruncated" or hasattr(exc, "text"):
                    raw_reply = str(getattr(exc, "text", "") or "")
                    truncated = True
                else:
                    raise

            comp_tokens = count_tokens(raw_reply)
            self.tokens_used += prompt_tokens + comp_tokens
            self.transcript.append(
                {
                    "event": "assistant",
                    "turn": turn,
                    "content": raw_reply,
                    "truncated": truncated,
                    "duration_ms": round((time.perf_counter() - t_lm0) * 1000.0, 2),
                    "cost_usd": getattr(self.lm, "last_cost_usd", None),
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": comp_tokens,
                }
            )

            if self.tokens_used > self.config.token_budget:
                return AgentResult(
                    text=raw_reply or last_text or "Stopped: token budget exhausted.",
                    status="token_budget",
                    transcript=list(self.transcript),
                )

            if truncated:
                malformed_strikes += 1
                self.messages.append({"role": "assistant", "content": raw_reply})
                if malformed_strikes >= _MAX_MALFORMED_STRIKES:
                    return AgentResult(
                        text=raw_reply or "Stopped after repeated truncated responses.",
                        status="malformed",
                        transcript=list(self.transcript),
                    )
                self.messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous response was truncated. Emit a shorter response with either "
                            f"a single complete {OPEN_TAG}...{CLOSE_TAG} JSON object or a concise final answer."
                        ),
                    }
                )
                continue

            parsed = parse_response(raw_reply)
            if parsed.error:
                malformed_strikes += 1
                self.messages.append({"role": "assistant", "content": raw_reply})
                self.transcript.append({"event": "parse_error", "turn": turn, "error": parsed.error})
                if malformed_strikes >= _MAX_MALFORMED_STRIKES:
                    return AgentResult(
                        text=parsed.text or f"Stopped after {_MAX_MALFORMED_STRIKES} malformed responses: {parsed.error}",
                        status="malformed",
                        transcript=list(self.transcript),
                    )
                self.messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Protocol error: {parsed.error} "
                            f"Please emit either ONE valid {OPEN_TAG}{{\"name\": \"...\", \"args\": {{...}}}}{CLOSE_TAG} "
                            "or a final answer with no tool-call tags."
                        ),
                    }
                )
                continue

            # Valid response resets malformed strike counter
            malformed_strikes = 0
            self.messages.append({"role": "assistant", "content": raw_reply})

            if parsed.tool_call is None:
                last_text = parsed.text
                return AgentResult(
                    text=parsed.text,
                    status="done",
                    transcript=list(self.transcript),
                )

            call = parsed.tool_call
            last_text = parsed.text
            self.transcript.append({"event": "tool_call", "turn": turn, "name": call.name, "args": call.args})

            # 1. Deny rules ALWAYS execute BEFORE user approval
            t_tool0 = time.perf_counter()
            deny_reason = self._check_deny_rules(call)
            if deny_reason:
                result = ToolResult(status="denied", content=deny_reason)
            else:
                spec = self.registry.get(call.name)
                if (
                    spec is not None
                    and not spec.read_only
                    and self.mode == "confirm"
                    and self.config.user is not None
                ):
                    decision = self.config.user.approve(call)
                    if not decision.approved:
                        result = ToolResult(
                            status="denied",
                            content=f"User denied execution of {call.name}: {decision.reason or 'rejected'}",
                        )
                    else:
                        result = self.registry.execute(call.name, call.args)
                else:
                    result = self.registry.execute(call.name, call.args)

            tool_ms = round((time.perf_counter() - t_tool0) * 1000.0, 2)
            clipped = clip_tool_result(result.content, self.config.context_budget)
            self.transcript.append(
                {
                    "event": "tool_result",
                    "turn": turn,
                    "name": call.name,
                    "status": result.status,
                    "duration_ms": tool_ms,
                    "content": result.content,
                }
            )
            self.messages.append(
                {
                    "role": "user",
                    "content": f"Tool {call.name} returned: [{result.status}]\n{clipped}",
                }
            )

        return AgentResult(
            text=last_text or f"Stopped after reaching max_turns ({self.config.max_turns}).",
            status="max_turns",
            transcript=list(self.transcript),
        )
