"""A small, local-only reference for validated voice-tool intents.

This is not a telephony service, authentication mechanism, or durable ledger.
All actions operate on fictional data in the current Python process.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import threading
import uuid
from dataclasses import dataclass
from typing import Any

MAX_LINE_BYTES = 4096
MAX_REQUESTS = 256
REQUEST_ID = re.compile(r"[A-Za-z0-9_-]{8,64}\Z")
REVIEW_ID = re.compile(r"[a-f0-9]{32}\Z")
HOURS = {"studio": "Mon-Fri 09:00-17:00", "support": "Mon-Fri 10:00-16:00"}


def _rejected(code: str) -> dict[str, Any]:
    # Do not echo an invalid input value, exception, or untrusted identifier.
    return {"status": "rejected", "code": code}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(_: str) -> None:
    raise ValueError("non-finite number")


def parse_message(data: bytes) -> Any:
    """Parse bounded UTF-8 JSON and reject ambiguous object keys/constants."""
    if len(data) > MAX_LINE_BYTES:
        raise ValueError("message too large")
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                          parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ValueError("invalid JSON") from exc


def _valid_id(value: Any, pattern: re.Pattern[str]) -> bool:
    return type(value) is str and pattern.fullmatch(value) is not None


def _text(value: Any, maximum: int) -> bool:
    return (type(value) is str and 0 < len(value) <= maximum
            and bool(value.strip()) and value.isprintable())


def _valid_intent(message: Any) -> bool:
    if type(message) is not dict or set(message) != {"type", "request_id", "action", "arguments"}:
        return False
    if message["type"] != "intent" or not _valid_id(message["request_id"], REQUEST_ID):
        return False
    action, args = message["action"], message["arguments"]
    if type(action) is not str or type(args) is not dict:
        return False
    if action == "lookup_demo_hours":
        return (set(args) == {"department"} and type(args["department"]) is str
                and args["department"] in HOURS)
    if action == "save_demo_note":
        return (set(args) == {"topic", "text"} and _text(args["topic"], 40)
                and _text(args["text"], 160))
    return False


def _valid_confirmation(message: Any) -> bool:
    return (type(message) is dict
            and set(message) == {"type", "request_id", "review_id", "decision"}
            and message["type"] == "confirmation"
            and _valid_id(message["request_id"], REQUEST_ID)
            and _valid_id(message["review_id"], REVIEW_ID)
            and type(message["decision"]) is str
            and message["decision"] in ("approve", "deny"))


@dataclass
class _Record:
    """One in-process immutable intent plus evolving terminal state."""
    fingerprint: str
    action: str
    arguments: dict[str, str]
    response: dict[str, Any]
    review_id: str | None = None
    decision: str | None = None


class Bridge:
    """Deterministic policy and synthetic handlers, scoped to a single process.

    `submit` is the entry point for tool intents. `confirm` is a distinct path
    that production callers would have to protect with independent human auth.
    The CLI's `process` dispatcher is only a convenient local test driver.
    """

    def __init__(self, max_requests: int = MAX_REQUESTS) -> None:
        if type(max_requests) is not int or not 1 <= max_requests <= 1024:
            raise ValueError("max_requests must be between 1 and 1024")
        self._max_requests = max_requests
        self._records: dict[str, _Record] = {}
        self._notes: list[dict[str, str]] = []
        self._lock = threading.RLock()

    @property
    def note_count(self) -> int:
        with self._lock:
            return len(self._notes)

    @staticmethod
    def _response(record: _Record, replayed: bool = False) -> dict[str, Any]:
        result = copy.deepcopy(record.response)
        result["replayed"] = replayed
        return result

    def submit(self, message: Any) -> dict[str, Any]:
        """Validate intent, reserve request ID, and execute only permitted actions."""
        if not _valid_intent(message):
            return _rejected("invalid_intent")
        request_id = message["request_id"]
        action, args = message["action"], dict(message["arguments"])
        # Exact validated values, with key order normalized. No trimming or
        # normalization that could make two distinct intents equivalent.
        fingerprint = json.dumps([action, args], sort_keys=True,
                                 separators=(",", ":"), ensure_ascii=True)
        with self._lock:
            existing = self._records.get(request_id)
            if existing is not None:
                if existing.fingerprint != fingerprint:
                    return _rejected("request_id_conflict")
                return self._response(existing, replayed=True)
            if len(self._records) >= self._max_requests:
                # Never evict a request silently: eviction would permit replay.
                return _rejected("store_full")
            record = _Record(fingerprint, action, args, {"status": "pending"})
            self._records[request_id] = record
            if action == "save_demo_note":
                record.review_id = uuid.uuid4().hex
                record.response = {
                    "status": "confirmation_required", "request_id": request_id,
                    "review_id": record.review_id,
                    "preview": {"action": action, "arguments": args},
                }
            else:
                self._complete(record, request_id)
            return self._response(record)

    def confirm(self, message: Any) -> dict[str, Any]:
        """A separate **trusted-host** review path, not an auth implementation."""
        if not _valid_confirmation(message):
            return _rejected("invalid_confirmation")
        request_id = message["request_id"]
        with self._lock:
            record = self._records.get(request_id)
            if record is None or record.review_id != message["review_id"]:
                return _rejected("review_not_found")
            decision = message["decision"]
            if record.decision is not None:
                if record.decision != decision:
                    return _rejected("decision_conflict")
                return self._response(record, replayed=True)
            if record.response["status"] != "confirmation_required":
                return _rejected("review_not_pending")
            record.decision = decision
            if decision == "deny":
                record.response = {"status": "denied", "request_id": request_id}
            else:
                self._complete(record, request_id)
            return self._response(record)

    def _complete(self, record: _Record, request_id: str) -> None:
        # Called under the lock, after reservation/authorization. No external
        # I/O or dynamic dispatch. Hold after unexpected execution failure:
        # the reference never silently retries a possibly applied action.
        try:
            if record.action == "lookup_demo_hours":
                result: dict[str, Any] = {
                    "department": record.arguments["department"],
                    "hours": HOURS[record.arguments["department"]],
                    "synthetic": True,
                }
            elif record.action == "save_demo_note" and record.decision == "approve":
                self._notes.append(dict(record.arguments))
                result = {"saved_locally": True, "note_count": len(self._notes),
                          "synthetic": True}
            else:
                raise RuntimeError("unexpected action")
            record.response = {"status": "completed", "request_id": request_id, "result": result}
        except Exception:
            record.response = {"status": "held", "request_id": request_id,
                               "code": "execution_state_unknown"}

    def process(self, message: Any) -> dict[str, Any]:
        """Dispatch a local demo message; do not expose this as a public route."""
        if type(message) is not dict:
            return _rejected("invalid_message")
        if message.get("type") == "intent":
            return self.submit(message)
        if message.get("type") == "confirmation":
            return self.confirm(message)
        return _rejected("invalid_message")


def _emit(response: dict[str, Any]) -> None:
    print(json.dumps(response, ensure_ascii=True, sort_keys=True), flush=True)


def run_stream(bridge: Bridge) -> int:
    """Read bounded JSON Lines from stdin until EOF; never fetch or dial."""
    stream = sys.stdin.buffer
    while True:
        line = stream.readline(MAX_LINE_BYTES + 1)
        if not line:
            return 0
        # Bound memory even if the input contains a giant logical line.
        if len(line) > MAX_LINE_BYTES:
            while line and not line.endswith(b"\n"):
                line = stream.readline(MAX_LINE_BYTES + 1)
            _emit(_rejected("message_too_large"))
            continue
        try:
            message = parse_message(line)
        except ValueError:
            _emit(_rejected("invalid_json"))
            continue
        _emit(bridge.process(message))


def demo() -> int:
    """Scripted synthetic walkthrough, including a simulated operator approval."""
    bridge = Bridge()
    _emit(bridge.submit({"type": "intent", "request_id": "hours-0001",
                         "action": "lookup_demo_hours", "arguments": {"department": "studio"}}))
    request = {"type": "intent", "request_id": "note-0001", "action": "save_demo_note",
               "arguments": {"topic": "training", "text": "Fictional practice note"}}
    pending = bridge.submit(request)
    _emit(pending)
    # Deliberately scripted demo confirmation, not evidence of real human auth.
    confirm = {"type": "confirmation", "request_id": request["request_id"],
               "review_id": pending["review_id"], "decision": "approve"}
    _emit(bridge.confirm(confirm))
    _emit(bridge.confirm(confirm))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="Run a scripted fictional walkthrough")
    args = parser.parse_args()
    return demo() if args.demo else run_stream(Bridge())


if __name__ == "__main__":
    raise SystemExit(main())
