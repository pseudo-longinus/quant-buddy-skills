"""Per-turn state isolation for cross-turn independent pages.

When the same session creates a second independent page (different turn, new topic),
state files (routing-credential.json, execution-plan.json, etc.) must not collide
with the first page's state.

Design:
- A "turn-scoped task_id" is derived: f"{task_id}__t{turn_short}"
- All state operations for the new page use this derived task_id
- A turn_index.json at the original task_id records the mapping
- export_delivery.py and finish_research_delivery.py resolve via the index

Three boundaries:
1. Same turn: no change — all anti-duplicate/idempotent locks unchanged
2. Cross-turn same page (follow-up): uses original task_id, reuses page_id
3. Cross-turn new topic: uses derived task_id, creates independent page
"""
import json
import os
import re
from pathlib import Path

import common as C

TURN_INDEX_FILE = "turn_index.json"


def _safe_turn_suffix(turn_id):
    """Filesystem-safe short suffix for the turn_id."""
    safe = re.sub(r"[^0-9A-Za-z._-]+", "_", str(turn_id or "")).strip("._-")
    # Use at most 16 chars for readability
    return safe[:16] if safe else "unknown"


def turn_index_path(task_id):
    """Path to the turn index file under the original task directory."""
    return C.task_temp_path(task_id, TURN_INDEX_FILE, create_parent=True)


def read_turn_index(task_id):
    """Read the turn index; returns {'turns': {turn_id: {effective_task_id, page_id}}}."""
    path = turn_index_path(task_id)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, dict) and isinstance(value.get("turns"), dict):
            return value
    except (OSError, ValueError, TypeError):
        pass
    return {"turns": {}}


def write_turn_index(task_id, index):
    """Atomically write the turn index."""
    import execution_plan as EP
    path = turn_index_path(task_id)
    EP.atomic_json(path, index)


def derive_effective_task_id(task_id, turn_id):
    """Compute the derived task_id for a turn-scoped independent page."""
    suffix = _safe_turn_suffix(turn_id)
    return f"{str(task_id).strip()}__t{suffix}"


def register_turn(task_id, turn_id, page_id=""):
    """Register a new turn-scoped independent page. Returns the effective task_id."""
    effective = derive_effective_task_id(task_id, turn_id)
    index = read_turn_index(task_id)
    index["turns"][str(turn_id)] = {
        "effective_task_id": effective,
        "page_id": str(page_id),
    }
    write_turn_index(task_id, index)
    return effective


def deregister_turn(task_id, turn_id):
    """撤销一次 turn 隔离登记。

    cmd_new_page 在校验前登记（兼容"先 templates 后 new_page"的顺序），但同页
    follow-up 误走 new_page 时会被 PLANNED_PAGE_ALREADY_CREATED 拦下——页面没有
    创建，登记却是副作用，会把本轮后续状态操作全部劫持到空的隔离目录（收尾
    delivery_status 因此误报 PLAN_REQUIRED）。未真正创建独立页时必须撤销。
    """
    index = read_turn_index(task_id)
    turns = index.get("turns", {})
    if str(turn_id) in turns:
        turns.pop(str(turn_id))
        write_turn_index(task_id, index)


def resolve_turn_task_id(task_id, turn_id):
    """Resolve the effective task_id for a given (task_id, turn_id) pair.

    Returns the original task_id if no turn-scoped entry exists (backward compatible).
    """
    index = read_turn_index(task_id)
    entry = index.get("turns", {}).get(str(turn_id))
    if entry and entry.get("effective_task_id"):
        return entry["effective_task_id"]
    return str(task_id)


def update_turn_page_id(task_id, turn_id, page_id):
    """Update the page_id for a registered turn."""
    index = read_turn_index(task_id)
    entry = index.get("turns", {}).get(str(turn_id))
    if entry:
        entry["page_id"] = str(page_id)
        write_turn_index(task_id, index)


def is_new_independent_turn(task_id, turn_id):
    """Check if this turn is creating an independent page (different from existing page's turn).

    Returns True ONLY when:
    1. There's an existing page (routing credential has page_id)
    2. There's an existing execution plan for this task_id
    3. The existing page belongs to a DIFFERENT turn (read from delivery-state/page-bootstrap)
    4. The current turn hasn't already registered in the turn index

    Returns False (preserving same-turn locks) when:
    - current_turn == existing_turn_id (same turn, don't bypass any locks)
    - No existing page or plan
    """
    import execution_plan as EP
    import static_page as SP
    import delivery_state as DS
    # Check if there's already a page created
    cred, _, cred_error = SP._read_routing_credential(task_id)
    if cred_error or not cred or not str(cred.get("page_id") or "").strip():
        return False
    # Check if there's an execution plan
    try:
        plan = EP.load(task_id)
    except (EP.PlanError, Exception):
        return False
    if not plan:
        return False
    current_turn = str(turn_id or "")
    if not current_turn:
        return False
    # Check if this turn is already registered
    index = read_turn_index(task_id)
    if current_turn in index.get("turns", {}):
        return False
    # Read the existing page's turn_id from delivery-state.json
    page_id = str(cred.get("page_id") or "")
    try:
        state = DS.load(task_id, page_id)
        existing_turn = str(state.get("turn_id") or "")
    except (EP.PlanError, Exception):
        existing_turn = ""
    # If we can determine the existing turn and it matches current → same turn, don't isolate
    if existing_turn and existing_turn == current_turn:
        return False
    # If delivery-state doesn't have turn_id, try page-bootstrap.json
    if not existing_turn:
        try:
            import bootstrap_publication as bootstrap
            boot = bootstrap.load(task_id)
            existing_turn = str((boot or {}).get("turn_id") or "")
        except (EP.PlanError, Exception):
            pass
    if existing_turn and existing_turn == current_turn:
        return False
    # Different turn → independent page
    return True
