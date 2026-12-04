# IMPORTS
import os
import logging
from langchain_core.tools import tool
from agent.wms_client import call_wms, pick
from fields.purchase_order import PO_FIELDS, PO_LINE_FIELDS, PO_VENDOR_FIELDS
import requests
from collections import Counter
from urllib.parse import urlencode

# LOGGER DECLARATION
logger = logging.getLogger(__name__)

# ENVIRONMENT VARIABLES
WAREHOUSE = os.environ["WMS_WAREHOUSE"]
COMPANY = os.environ["WMS_COMPANY"]

# RETRIEVAL BOUNDARIES
PAGE_SIZE = 200   # API maximum for MaxResultCount
MAX_PAGES = 10    # safety cap: at most 2000 POs per search
ROW_LIMIT = 5     # rows are returned only when this many POs or fewer match
DETAIL_SAMPLE = 5  # SKUs / POs listed by get_PO_detail

# Host only, e.g. https://localhost:44342 (not set -> no links)
WEB_URL = os.environ.get("WMS_WEB_URL", "").rstrip("/")

# FETCH ALL HELPERS
def fetch_all_pos(filters):
    """
    Read every page of the PO list for the given filters.

    filters is the query dict without paging keys (WarehouseCode, Vendor, ...).
    Returns (items, totalCount, complete). complete is False when the loop
    stopped early (page cap, empty page while more was promised, or fewer
    items than the reported total).
    """
    items = []
    total_count = None
    has_more = True
    for _ in range(MAX_PAGES):
        data = call_wms(
            "/api/app/purchase-order",
            {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
        )
        page = data.get("items", [])
        total_count = data.get("totalCount")
        has_more = data.get("hasMore", False)
        items.extend(page)
        if not page or not has_more:
            break
    complete = not has_more and (total_count is None or len(items) >= total_count)
    return items, total_count, complete

def _fetch_all_po_details(filters):
    """
    Read every page of the PO line rows for the given filters.

    filters is the query dict without paging keys (WarehouseCode, DocumentNo, Sku, ...).
    Returns (items, totalCount, complete). complete is False when the loop
    stopped early (page cap, an empty page arrived before the count was reached or totalCount was missing).
    This endpoint has no hasMore, so the loop stops once it has collected totalCount rows.
    """
    items = []
    total_count = None
    for _ in range(MAX_PAGES):
        data = call_wms(
            "/api/app/inbound-inquiry/purchase-order-details",
            {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
        )
        page = data.get("items", [])
        total_count = data.get("totalCount")
        items.extend(page)
        if not page or (total_count is not None and len(items) >= total_count):
            break
    complete = total_count is not None and len(items) >= total_count
    return items, total_count, complete

# DATA MANIPULATION HELPERS
def _search_po_details(filters, documentNo, sku):
    """Fetch every page, then keep only exact matches on documentNo and sku.

    The API matches partial text, so rows for other POs or SKUs can come back.
    Returns (rows, complete).
    """
    items, _total, complete = _fetch_all_po_details(filters)
    rows = [
        r for r in items
        if (not documentNo or str(r.get("documentNo", "")).lower() == documentNo.lower())
        and (not sku or str(r.get("sku", "")).lower() == sku.lower())
    ]
    return rows, complete

def _qty(row, key):
    return row.get(key) or 0

def _totals(rows):
    return {
        "quantity": sum(_qty(r, "quantity") for r in rows),
        "pendingQuantity": sum(_qty(r, "pendingQuantity") for r in rows),
    }

def _units(rows):
    return sorted({r["quantityUnit"] for r in rows if r.get("quantityUnit")})

def _top_by_pending(groups):
    """The DETAIL_SAMPLE groups with the largest pending quantity."""
    ranked = sorted(groups, key=lambda g: g["pendingQuantity"], reverse=True)
    return ranked[:DETAIL_SAMPLE]

def _po_view(rows):
    """Search by PO: one entry per line, so lines for the same SKU stay separate.

    Totals cover every line. "skus" holds the DETAIL_SAMPLE lines with the
    largest pending quantity (key names kept so the prompt needs no change).
    """
    lines = [
        {
            "lineNumber": r.get("lineNumber"),
            "sku": r.get("sku"),
            "description": r.get("description"),
            "quantity": _qty(r, "quantity"),
            "pendingQuantity": _qty(r, "pendingQuantity"),
            "quantityUnit": r.get("quantityUnit"),
        }
        for r in rows
    ]
    shown = _top_by_pending(lines)
    return {
        "documentNo": rows[0].get("documentNo"),
        "totalLines": len(rows),
        "uniqueSkus": len({r.get("sku") for r in rows}),
        **_totals(rows),
        "quantityUnits": _units(rows),
        "lines": shown,
        "linesShown": len(shown),
    }

def _sku_view(rows):
    """Search by SKU: one entry per PO, quantities summed over its lines."""
    by_po = {}
    for r in rows:
        g = by_po.setdefault(r.get("documentNo"), {
            "documentNo": r.get("documentNo"),
            "lines": 0,
            "quantity": 0,
            "pendingQuantity": 0,
        })
        g["lines"] += 1
        g["quantity"] += _qty(r, "quantity")
        g["pendingQuantity"] += _qty(r, "pendingQuantity")
    shown = _top_by_pending(by_po.values())
    return {
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "totalLines": len(rows),
        "totalPOs": len(by_po),
        **_totals(rows),
        "quantityUnits": _units(rows),
        "pos": shown,
        "posShown": len(shown),
    }

def _sku_po_view(rows):
    """Search by PO and SKU: that SKU's lines on that PO, summed.

    With more than one line, lineDetails lists them separately (up to
    DETAIL_SAMPLE, largest pending quantity first).
    """
    result = {
        "documentNo": rows[0].get("documentNo"),
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "lines": len(rows),
        **_totals(rows),
        "quantityUnits": _units(rows),
    }
    if len(rows) > 1:
        result["lineDetails"] = _top_by_pending([
            {
                "lineNumber": r.get("lineNumber"),
                "quantity": _qty(r, "quantity"),
                "pendingQuantity": _qty(r, "pendingQuantity"),
                "quantityUnit": r.get("quantityUnit"),
            }
            for r in rows
        ])
    return result

# TOOL DEFINITIONS
@tool
def get_PO_list(
    purchaseOrderNo: str = "",
    vendor: str = "",
    sku: str = "",
    status: str = "",
    purchaseOrderTypeCode: str = "",
    dateFrom: str = "",
    dateTo: str = "",
    includeClosed: bool = False
) -> dict:
    # DOCSTRING
    """
    Search for purchase orders in the WMS

    Use this tool when the user wants to find or list purchase orders using one or more of the following:
    - purchase order number
    - vendor code or name
    - sku 
    - purchase order status
    - purchase order type code
    - purchase order date range
    - whether closed purchase orders should be included

    Multiple filters can be applied to narrow search.
    At least one search filter must be provided.

    The tool reads every matching purchase order itself, so there is no paging.

    Returns:
    - totalCount: how many purchase orders match.
    - byStatus: how many matching purchase orders have each statusName.
    - complete: false means the search could not cover every match, so
      totalCount and byStatus may be incomplete.
    - rows: the purchase order headers, ONLY when 5 or fewer match. Each row
      has its own url. When rows is absent, answer from totalCount and
      byStatus; narrow the filters if the user needs the individual orders.
    - url: only when more than 5 match. A link to the full, unfiltered
      purchase order list page.

    This tool returns header-level information and does not return individual
    purchase order line details.
    """

    # LOGGER
    logger.info(
        "get_PO_list called: "
        "purchaseOrderNo=%r vendor=%r sku=%r status=%r "
        "purchaseOrderTypeCode=%r dateFrom=%r dateTo=%r includeClosed=%r",
        purchaseOrderNo, vendor, sku, status, purchaseOrderTypeCode, dateFrom, dateTo, includeClosed,
    )

    # CLEAN INPUT VALUES
    purchaseOrderNo = purchaseOrderNo.strip()
    vendor = vendor.strip()
    sku = sku.strip()
    status = status.strip()
    purchaseOrderTypeCode = purchaseOrderTypeCode.strip()
    dateFrom = dateFrom.strip()
    dateTo = dateTo.strip()

    # EMPTY GUARD CHECK 
    if not any([
        purchaseOrderNo, vendor, sku, status, purchaseOrderTypeCode, dateFrom, dateTo,
    ]):
        return {
            "error": "At least one PO filter is required."
        }

    # BUILD FILTERS OBJECT
    filters = {
        "WarehouseCode": WAREHOUSE,
        "PurchaseOrderNo": purchaseOrderNo,
        "Vendor": vendor,
        "Sku": sku,
        "Status": status,
        "PurchaseOrderTypeCode": purchaseOrderTypeCode,
        "DateFrom": dateFrom,
        "DateTo": dateTo,
        "IncludeClosed": includeClosed,
    }
    
    # MAKE CALL TO API
    try:
        items, total_count, complete = fetch_all_pos(filters)
    except requests.RequestException as e:
        logger.exception("get_PO_list: WMS request failed")
        if e.response is not None:
            return {
                "error": f"The WMS request failed (HTTP {e.response.status_code}). "
                         "Tell the user the search could not be completed."
            }
        return {
            "error": "Could not reach the WMS. "
                     "Tell the user the search could not be completed."
        }

    # CREATE METADATA
    by_status = dict(Counter(
        item.get("statusName") or "Unknown" for item in items
    ))

    # BUILD MODEL RETURN OBJECT
    result = {
        "totalCount": total_count,
        "complete": complete,
        "byStatus": by_status,
    }
    if len(items) <= ROW_LIMIT:
        rows = []
        for item in items:
            row = pick(item, PO_FIELDS)
            if WEB_URL:
                row["url"] = (
                    f"{WEB_URL}/PurchaseOrders"
                    f"?purchaseOrderId={item['id']}"
                )
            rows.append(row)
        result["rows"] = rows
    elif WEB_URL:
        result["url"] = f"{WEB_URL}/PurchaseOrders"
    return result

@tool
def get_PO_detail(
    documentNo: str = "",
    sku: str = "",
    includeCompleted: bool = False
) -> dict:
    # DOCSTRING
    """
    Search for purchase order lines by PO number, SKU or both in the WMS

    Give documentNo (a PO number), sku, or both; at least one is required.
    Values must be complete and exact. A partial PO number or SKU finds nothing.

    The tool reads every matching line itself, so there is no paging.
    It searches open purchase orders first. If nothing is found it searches
    completed purchase orders too and sets searchedCompleted. Set
    includeCompleted=true only when the user asks for completed or closed
    purchase orders, history, or "ever ordered". For "open", "pending" or
    "outstanding", leave it false.

    What comes back depends on the arguments:
    - documentNo only: documentNo, totalLines, uniqueSkus, quantity,
      pendingQuantity, quantityUnits, and lines (up to 5 lines, largest
      pending quantity first, each with lineNumber, sku, description,
      quantity, pendingQuantity, quantityUnit), linesShown.
    - sku only: sku, description, totalLines, totalPOs, quantity,
      pendingQuantity, quantityUnits, and pos (up to 5 purchase orders,
      largest pending quantity first, each with lines, quantity,
      pendingQuantity), posShown.
    - documentNo and sku: documentNo, sku, description, lines, quantity,
      pendingQuantity, quantityUnits for that SKU on that PO, and
      lineDetails (up to 5 lines, each with lineNumber, quantity,
      pendingQuantity, quantityUnit) when the SKU has more than one line.
    Every result also has complete (false means the totals may not cover
    every line), url (the WMS page for the same search), and searchedCompleted
    when only completed purchase orders matched. No match returns a message.

    This returns lines, not purchase order headers. Use get_PO_list for
    vendor, dates and status.
    """

    # LOGGER
    logger.info(
        "get_PO_detail called: documentNo = %r sku = %r IncludeCompleted = %r",
        documentNo, sku, includeCompleted
    )

    # CLEAN INPUT VALUES
    documentNo = documentNo.strip()
    sku = sku.strip()

    # EMPTY GUARD CHECK
    if not any([
        documentNo, sku,
    ]):
        return {
            "error": "At least one of document number or sku is required."
        }

    # BUILD FILTERS OBJECT
    filters = {
        "WarehouseCode": WAREHOUSE,
        "DocumentNo": documentNo,
        "Sku": sku,
        "IncludeCompleted": includeCompleted,
    }

    # MAKE CALL TO API
    searched_completed = False
    try:
        rows, complete = _search_po_details(filters, documentNo, sku)
        # Nothing found among open POs: look again including completed POs.
        if not rows and not includeCompleted:
            rows, complete = _search_po_details(
                {**filters, "IncludeCompleted": True}, documentNo, sku
            )
            searched_completed = True
    except requests.RequestException as e:
        logger.exception("get_PO_detail: WMS request failed")
        if e.response is not None:
            return {
                "error": f"The WMS request failed (HTTP {e.response.status_code}). "
                        "Tell the user the search could not be completed."
            }
        return {
            "error": "Could not reach the WMS. "
                    "Tell the user the search could not be completed."
        }

    if not rows:
        return {
            "message": "No purchase order lines matched.",
            "complete": complete,
            "searchedCompleted": searched_completed,
        }

    if documentNo and sku:
        result = _sku_po_view(rows)
    elif documentNo:
        result = _po_view(rows)
    else:
        result = _sku_view(rows)

    result["complete"] = complete
    if searched_completed:
        result["searchedCompleted"] = True
    if WEB_URL:
        params = {"kind": "purchaseOrderDetails", "warehouseCode": WAREHOUSE}
        if documentNo:
            params["documentNo"] = rows[0]["documentNo"]
        if sku:
            params["sku"] = rows[0]["sku"]
        result["url"] = f"{WEB_URL}/InboundInquiry?{urlencode(params)}"
    return result
####################################################################################
@tool
def get_all_PO_vendor(
    search: str = "",
    skipCount: int = 0,
) -> dict:
    """
    Search for purchase order vendors in the WMS.

    Use this tool when the user wants to find or list vendors for purchase orders.

    Use search to filter vendors.

    Results are returned in batches of up to 20 vendors. Do not automatically retrieve
    additional batches, even when more vendors may be available.

    Only retrieve the next batch when the user explicitly asks for more,
    such as "next 20" or "show more". When continuing a previous search,
    preserve the original search value and use the nextSkipCount returned
    by the previous call.

    Returns matching vendor codes and vendor names.

    This tool returns vendor information only and does not return purchase
    orders or purchase order line details.
    """

    logger.info(
        "get_all_PO_vendor called: skipCount = %r, search term = %r",
        skipCount, 
        search
    )

    if skipCount < 0:
        return {
            "error": "skipCount cannot be negative."
        }
    MAX_RESULT_COUNT = 20

    data = call_wms(
        "/api/app/agent-tool/purchase-order-vendors",
        {
            "warehouseCode": WAREHOUSE,
            "companyCode": COMPANY,
            "search": search,
            "skipCount": skipCount,
            "maxResultCount": MAX_RESULT_COUNT,
        },
    )
    
    items = data.get("items", [])
    has_more = data.get("hasMore", False)
    return {
        "vendors": [
            pick(vendor, PO_VENDOR_FIELDS)
            for vendor in items
        ],
        "totalCount": data.get("totalCount", 0),
        "hasMore": has_more,
        "nextSkipCount": (
            skipCount + len(items)
            if has_more
            else None
        ),
    }