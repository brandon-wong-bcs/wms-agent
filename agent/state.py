import json
from typing import NotRequired

from langgraph.types import Command
from langchain_core.messages import SystemMessage

from langchain.agents.middleware import AgentMiddleware, AgentState


class WMSState(AgentState):
    """Agent state: the usual messages plus the documents being discussed.

    Each field holds a document number only. "active" is the document the user
    is working on now; "last" is the one active before it.
    """

    # NotRequired: a new conversation has no active document until a tool sets one.
    active_receipt: NotRequired[str | None]
    last_receipt: NotRequired[str | None]
    active_po: NotRequired[str | None]
    last_po: NotRequired[str | None]


def _receipt_no(data, args):
    # Old: get_receipt_detail used to return "receiptNo". The new views return
    # "documentNo" at the top level only when one receipt is fixed
    # (documentNo searches and combinations). SKU-only and LPN-only results
    # have none, so they leave the active receipt unchanged.
    # return data.get("receiptNo")
    return data.get("documentNo")


def _po_no(data, args):
    # get_PO_detail returns header and lines with no top-level number,
    # so take it from the call's own argument.
    return str(args.get("purchaseOrderNo", "")).strip() or None


# tool name -> (state key prefix, how to find the document number)
TRACKED_TOOLS = {
    "get_receipt_detail": ("receipt", _receipt_no),
    # Container tool removed; restore with the tool.
    # "get_receipt_container": ("receipt", _receipt_no),
    "get_PO_detail": ("po", _po_no),
}

# state key prefix -> label shown to the model
LABELS = {"receipt": "Receipt", "po": "PO"}


class ReceiptStateMiddleware(AgentMiddleware):
    state_schema = WMSState

    def wrap_tool_call(self, request, handler):
        result = handler(request)

        tracked = TRACKED_TOOLS.get(request.tool_call["name"])
        if tracked is None:
            return result
        kind, get_number = tracked

        # A failed lookup must not change which document is active.
        try:
            data = json.loads(result.content)
        except (TypeError, ValueError):
            return result
        if not isinstance(data, dict) or "error" in data:
            return result

        number = get_number(data, request.tool_call.get("args", {}))
        if not number:
            return result

        update = {"messages": [result]}
        current = request.state.get(f"active_{kind}")
        if number != current:
            # A different document: the old active one becomes last active.
            if current:
                update[f"last_{kind}"] = current
            update[f"active_{kind}"] = number
        return Command(update=update)

    def wrap_model_call(self, request, handler):
        parts = []
        for kind, label in LABELS.items():
            active = request.state.get(f"active_{kind}")
            last = request.state.get(f"last_{kind}")
            if active:
                parts.append(f"active{label}={active}")
            if last:
                parts.append(f"last{label}={last}")

        if parts:
            context = f"[context: {', '.join(parts)}]"
            base = request.system_message.content if request.system_message else ""
            request = request.override(
                system_message=SystemMessage(content=f"{base}\n\n{context}")
            )
        return handler(request)
