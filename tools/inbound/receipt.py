import os
import logging
import requests
from collections import Counter

from langchain_core.tools import tool

from agent.wms_client import call_wms, pick
from fields.receipt import RECEIPT_FIELDS, RECEIPT_LINE_FIELDS, RECEIPT_CONTAINER_FIELDS

logger = logging.getLogger(__name__)

WAREHOUSE = os.environ["WMS_WAREHOUSE"]
COMPANY = os.environ["WMS_COMPANY"]

# RETRIEVAL BOUNDARIES
PAGE_SIZE = 200   # API maximum for MaxResultCount
MAX_PAGES = 10    # safety cap: at most 2000 POs per search
ROW_LIMIT = 5     # rows are returned only when this many POs or fewer match
DETAIL_SAMPLE = 5  # SKUs / Recs listed by get_rec_detail

# Host only, e.g. https://localhost:44342 (not set -> no links)
WEB_URL = os.environ.get("WMS_WEB_URL", "").rstrip("/")

def fetch_all_receipts(filters):
    """
    Read every page of the Receipt list for the given filters.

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
            "/api/app/receipt",
            {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
        )
        page = data.get("items", [])
        total_count = data.get("totalCount")
        items.extend(page)
        if total_count == None:
            break
        if len(items) >= total_count:
            has_more = False
        else:
            has_more = True
        if not page or not has_more:
            break
    complete = total_count is not None and not has_more and len(items) >= total_count
    return items, total_count, complete

@tool
def get_receipt_list(
    receiptNo: str = "",
    poNo: str = "",
    hostReference: str = "",
    statusCode: str = "",
    vendor: str = "",
    createdFrom: str = "", # date from
    createdTo: str = "", # date to
    includeCompleted: bool = False,
) -> dict:
    """
    Search for receipts in the WMS

    Use this tool when the user wants to find or list receipts using one or
    more of these filters (at least one is required, filters combine):
    - receiptNo: receipt number
    - poNo: purchase order number
    - hostReference: host reference number
    - statusCode: receipt status code
    - vendor: vendor code or name
    - createdFrom, createdTo: receipt creation date range
    Completed and cancelled receipts are left out unless includeCompleted
    is true.

    The tool reads every matching receipt itself, so there is no paging.

    Returns:
    - totalCount: how many receipts matched.
    - complete: false means the results may not cover every matching receipt.
    - byStatus: number of matching receipts per status name.
    - rows: the receipt headers (receiptNo, poNo, receiptTypeName, poDate,
      closedDate, receiptStatusName, vendorCode, vendorName, createdDate,
      and url), only when 5 receipts or fewer match.
    - url: a link to the WMS receipt page, when more than 5 match. Tell the
      user to narrow the search with more filters to see the rows.

    This returns receipt headers only, not lines or quantities. Use
    get_receipt_detail for the lines of one receipt.
    """

    logger.info(
        "get_receipt_list called: "
        "receiptNo=%r poNo=%r hostReference=%r "
        "statusCode=%r vendor=%r createdFrom=%r createdTo=%r includeCompleted=%r",
        receiptNo,
        poNo,
        hostReference,
        statusCode,
        vendor,
        createdFrom,
        createdTo,
        includeCompleted,
    )

    receiptNo = receiptNo.strip()
    poNo = poNo.strip()
    hostReference = hostReference.strip()
    statusCode = statusCode.strip()
    vendor = vendor.strip()
    createdFrom = createdFrom.strip()
    createdTo = createdTo.strip()

    if not any([
        receiptNo,
        poNo,
        hostReference,
        statusCode,
        vendor,
        createdFrom,
        createdTo,
        includeCompleted,
    ]):
        return {
            "error": "At least one receipt filter is required."
        }

    filters = {
        "WarehouseCode": WAREHOUSE,
        "ReceiptNo": receiptNo,
        "PoNo": poNo,
        "HostHeaderNo": hostReference,
        "ReceiptStatus": statusCode,
        "Vendor": vendor,
        "CreatedFrom": createdFrom,
        "CreatedTo": createdTo,
        "IncludeCompleted": includeCompleted,
    }
    
    try:
        items, total_count, complete = fetch_all_receipts(filters)
    except requests.RequestException as e:
        logger.exception("get_receipt_list: WMS request failed")
        if e.response is not None:
            return {
                "error": f"The WMS request failed (HTTP {e.response.status_code}). "
                         "Tell the user the search could not be completed."
            }
        return {
            "error": "Could not reach the WMS. "
                     "Tell the user the search could not be completed."
        }

    by_status = dict(Counter(
        item.get("receiptStatusName") or "Unknown" for item in items
    ))

    result = {
        "totalCount": total_count,
        "complete": complete,
        "byStatus": by_status,
    }
    if len(items) <= ROW_LIMIT:
        rows = []
        for item in items:
            row = pick(item, RECEIPT_FIELDS)
            if WEB_URL:
                row["url"] = (
                    f"{WEB_URL}/Receiving"
                    f"?receiptId={item['receiptHeaderId']}"
                )
            rows.append(row)
        result["rows"] = rows
    elif WEB_URL:
        result["url"] = f"{WEB_URL}/Receiving"
    return result

def fetch_all_lines(filters):
    """
    Read every page of the Receipt line rows for the given filters.

    filters is the query dict without paging keys (WarehouseCode, DocumentNo, Sku, ...).
    Returns (items, totalCount, complete). complete is False when the loop
    stopped early (page cap, an empty page arrived before the count was reached or totalCount was missing).
    This endpoint has no hasMore, so the loop stops once it has collected totalCount rows.
    """
    items = []
    total_count = None
    for _ in range(MAX_PAGES):
        data = call_wms(
            "/api/app/inbound-inquiry/receiving-details",
            {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
        )
        page = data.get("items", [])
        total_count = data.get("totalCount")
        items.extend(page)
        if not page or (total_count is not None and len(items) >= total_count):
            break
    complete = total_count is not None and len(items) >= total_count
    return items, total_count, complete

def detail_triple_view(rows):
    return {
        "lpn": rows[0].get("lpn"),
        "documentNo": rows[0].get("documentNo"),
        "status": rows[0].get("status"),
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "totalQuantity": sum((r.get("quantity") or 0) for r in rows),
        "totalLines": len(rows),
    }

def detail_lpn_rec_view(rows):
    groups = {}
    for r in rows:
        key = r.get("sku")
        if key not in groups:
            groups[key] = {
                "sku": r.get("sku"),
                "description": r.get("description"),
                "quantity": 0,
            }
        groups[key]["quantity"] += (r.get("quantity") or 0)
    lines = list(groups.values())
    metadata = {
        "lpn": rows[0].get("lpn"),
        "documentNo": rows[0].get("documentNo"),
        "status": rows[0].get("status"),
        "totalSkus": len({r.get("sku") for r in rows if r.get("sku")}),
        "totalQuantity": sum((r.get("quantity") or 0) for r in rows),
        "totalLines": len(rows),
    }
    top = sorted(lines, key=lambda line: line["quantity"], reverse=True)[:ROW_LIMIT]
    return {**metadata, "lines": top, "linesShown": len(top)}

def detail_sku_rec_view(rows):
    lines = [
        {
            "lineNumber": r.get("lineNumber"),
            "origRequestedQty": r.get("origRequestedQty"),
            "orderedQty": r.get("orderedQty"),
            "quantity": r.get("quantity"),
            "pendingQuantity": r.get("pendingQuantity"),
            "packUomCode": r.get("packUomCode"),
            "displayPendingQty": r.get("displayPendingQty"),
            "displayUom": r.get("displayUom"),
            "lpn": r.get("lpn"),
        } for r in rows
    ]
    metadata = {
        "documentNo": rows[0].get("documentNo"),
        "status": rows[0].get("status"),
        "vendorCode": rows[0].get("vendorCode"),
        "vendorFullName": rows[0].get("vendorFullName"),
        "poNo": rows[0].get("poNo"),
        "poTypeName": rows[0].get("poTypeName"),
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "quantityUnit": rows[0].get("quantityUnit"),
        "firstLineCreated": min((row.get("createdDt") for row in rows if row.get("createdDt")), default=None),
        **get_totals(rows),
        "pendingLines": len([row for row in rows if (row.get('pendingQuantity') or 0) > 0]),
        "totalLines": len(rows),
    }
    top = sorted(lines, key = lambda line : line.get("pendingQuantity") or 0, reverse = True)[:ROW_LIMIT]
    return{
        **metadata,
        "lines": top,
        "linesShown": len(top),
    }

def detail_sku_lpn_view(rows):
    groups = {}
    for r in rows:
        key = r.get("documentNo")
        if key not in groups:
            groups[key] = {
                "documentNo": r.get("documentNo"),
                "quantity": 0,
                "lines": 0,
            }
        groups[key]["quantity"] += (r.get("quantity") or 0)
        groups[key]["lines"] += 1
    lines = list(groups.values())
    metadata = {
        "lpn": rows[0].get("lpn"),
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "totalQuantity": sum((r.get("quantity") or 0) for r in rows),
        "totalReceipts": len({r.get("documentNo") for r in rows if r.get("documentNo")}),
        "totalLines": len(rows),
    }
    top = sorted(lines, key=lambda line: line["quantity"], reverse=True)[:ROW_LIMIT]
    return {**metadata, "lines": top, "linesShown": len(top)}

def detail_lpn_view(rows):
    groups = {}
    for r in rows:
        key = r.get("sku")
        if key not in groups:
            groups[key] = {
                "sku": r.get("sku"),
                "description": r.get("description"),
                "quantity": 0,
                "receipts": set(),
            }
        groups[key]["quantity"] += (r.get("quantity") or 0)
        if r.get("documentNo"):
            groups[key]["receipts"].add(r.get("documentNo"))
    lines = [{**g, "receipts": len(g["receipts"])} for g in groups.values()]
    metadata = {
        "lpn": rows[0].get("lpn"),
        "totalSkus": len({r.get("sku") for r in rows if r.get("sku")}),
        "totalQuantity": sum((r.get("quantity") or 0) for r in rows),
        "totalReceipts": len({r.get("documentNo") for r in rows if r.get("documentNo")}),
        "totalLines": len(rows),
    }
    top = sorted(lines, key=lambda line: line["quantity"], reverse=True)[:ROW_LIMIT]
    return {**metadata, "lines": top, "linesShown": len(top)}

def detail_sku_view(rows):
    lines = [
        {
            "documentNo": r.get("documentNo"),
            "status": r.get("status"),
            "vendorCode": r.get("vendorCode"),
            "vendorFullName": r.get("vendorFullName"),
            "poNo": r.get("poNo"),
            "poTypeName": r.get("poTypeName"),
            "createdDt": r.get("createdDt"),

            "lineNumber": r.get("lineNumber"),
            "origRequestedQty": r.get("origRequestedQty"),
            "orderedQty": r.get("orderedQty"),
            "quantity": r.get("quantity"),
            "pendingQuantity": r.get("pendingQuantity"),
            "quantityUnit": r.get("quantityUnit"),
            "packUomCode": r.get("packUomCode"),
            "displayPendingQty": r.get("displayPendingQty"),
            "displayUom": r.get("displayUom"),
            "lpn": r.get("lpn"),
        } for r in rows
    ]
    state_by_order = {
        r.get("documentNo"): r.get("status")
        for r in rows
        if r.get("documentNo") and r.get("status")
    }
    metadata={
        "sku" : rows[0].get("sku"),
        "description" : rows[0].get("description"),
        "totalReceipts": len({row.get("documentNo") for row in rows if row.get("documentNo")}),
        "totalLines": len(rows),
        **get_totals(rows),
        "quantityUnit": rows[0].get("quantityUnit"),
        "byStatus": dict(Counter(state_by_order.values())),
        "pendingLines": len([row for row in rows if (row.get('pendingQuantity') or 0) > 0]),
    }
    top = sorted(lines, key = lambda line : line.get("pendingQuantity") or 0, reverse = True)[:ROW_LIMIT]
    return{
        **metadata, 
        "lines": top,
        "linesShown": len(top),
    }

def detail_rec_view(rows):
    lines = [
        {
            "sku" : r.get("sku"),
            "description" : r.get("description"),
            "lineNumber": r.get("lineNumber"),
            "origRequestedQty": r.get("origRequestedQty"),
            "orderedQty": r.get("orderedQty"),
            "quantity": r.get("quantity"),
            "pendingQuantity": r.get("pendingQuantity"),
            "quantityUnit": r.get("quantityUnit"),
            "packUomCode": r.get("packUomCode"),
            "displayPendingQty": r.get("displayPendingQty"),
            "displayUom": r.get("displayUom"),
            "lpn": r.get("lpn"),
        } for r in rows
    ]
    metadata = {
        "documentNo": rows[0].get("documentNo"),
        "status": rows[0].get("status"),
        "vendorCode": rows[0].get("vendorCode"),
        "vendorFullName": rows[0].get("vendorFullName"),
        "poNo": rows[0].get("poNo"),
        "poTypeName": rows[0].get("poTypeName"),
        "firstLineCreated": min((row.get("createdDt") for row in rows if row.get("createdDt")), default=None),
        **get_totals(rows),
        "pendingLines": len([row for row in rows if (row.get('pendingQuantity') or 0) > 0]),
        "totalLines": len(rows),
    }
    top = sorted(lines, key = lambda line : line.get("pendingQuantity") or 0, reverse = True)[:ROW_LIMIT]
    return{
        **metadata, 
        "lines": top,
        "linesShown": len(top),
    }

def get_totals(rows):
    totalRequested = sum((row.get("origRequestedQty") or 0) for row in rows)
    totalReceived = sum((row.get("quantity") or 0) for row in rows)
    totalPending = sum((row.get("pendingQuantity") or 0) for row in rows)
    return {
        "totalRequested": totalRequested,
        "totalReceived": totalReceived,
        "totalPending": totalPending,
    }

def search_receipt_details(filters, documentNo, sku, lpn):
    """Fetch every page, then keep only exact matches on documentNo and sku.

    The API matches partial text, so rows for other POs or SKUs can come back.
    Returns (rows, complete).
    """
    items, _total, complete = fetch_all_lines(filters)
    rows = [
        r for r in items
        if (not documentNo or str(r.get("documentNo", "")).lower() == documentNo.lower())
        and (not sku or str(r.get("sku", "")).lower() == sku.lower())
        and (not lpn or str(r.get("lpn", "")).lower() == lpn.lower())
    ]
    return rows, complete

@tool
def get_receipt_detail(
    documentNo: str = "",
    sku: str = "",
    lpn: str = "",
    includeCompleted: bool = False
) -> dict:
    """
    Search receipt lines in the WMS and return a summary with at most 5 lines.

    Filters (at least one is required; exact match; they combine):
    - documentNo: a receipt number (for example REC26072800006).
    - sku: a SKU.
    - lpn: an LPN (pallet or container id).
    Use documentNo for the lines of one receipt, sku to see which receipts
    contain a SKU, and combinations to narrow further. Do not call
    get_receipt_list first for a known receipt number. Completed and
    cancelled receipts are left out unless includeCompleted is true; if
    nothing matches, the tool retries with them and sets searchedCompleted.

    Returns, by filter combination (totals cover ALL matching lines; lines
    holds at most 5, with linesShown saying how many):
    - documentNo: receipt status, vendor, poNo, firstLineCreated, totals
      (totalRequested, totalReceived, totalPending, totalLines, pendingLines)
      and lines (sku, lineNumber, quantities), pending first.
    - sku: sku, description, totalReceipts, byStatus, the totals, and lines
      (one per receipt line, with documentNo, status, vendor, poNo).
    - documentNo and sku: receipt and SKU details once, the totals, and
      lines with lineNumber and quantities.
    - lpn: totalSkus, totalQuantity, totalReceipts, and lines (one per SKU
      with its summed quantity). No requested or pending quantities.
    - lpn with documentNo: the same, for that receipt only.
    - lpn with sku: totalQuantity, totalReceipts, and lines (one per receipt).
    - documentNo, sku and lpn: one flat summary (totalQuantity, totalLines),
      no lines.
    Every result also has complete (false means the totals may not cover
    every line) and a url to the inquiry page when configured.

    quantity is the received quantity, origRequestedQty the expected one,
    pendingQuantity what is left. Few lines carry an LPN, so an empty LPN
    result does not prove the LPN holds nothing.
    """

    logger.info(
        "get_receipt_detail called: documentNo = %r, sku = %r, lpn = %r, includeCompleted = %r",
        documentNo, sku, lpn, includeCompleted,
    )

    documentNo = documentNo.strip()
    sku = sku.strip()
    lpn = lpn.strip()

    if not any([
        documentNo, sku, lpn,
    ]):
        return {
            "error": "At least one receipt detail filter is required."
        }
    
    filters = {
        "WarehouseCode": WAREHOUSE,
        "DocumentNo": documentNo,
        "Sku": sku,
        "Lpn": lpn,
        "IncludeCompleted": includeCompleted
    }

    searched_completed = False
    try:
        rows, complete = search_receipt_details(filters, documentNo, sku, lpn)
        if not rows and not includeCompleted:
            rows, complete = search_receipt_details(
                {**filters, "IncludeCompleted": True}, documentNo, sku, lpn
            )
            searched_completed = True
    except requests.RequestException as e:
        logger.exception("get_receipt_detail: WMS request failed")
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
            "message": "No receipt lines matched.",
            "complete": complete,
            "searchedCompleted": searched_completed,
        }
    if documentNo and sku and lpn:
        result = detail_triple_view(rows)
    elif documentNo and lpn:
        result = detail_lpn_rec_view(rows)
    elif documentNo and sku:
        result = detail_sku_rec_view(rows)
    elif sku and lpn:
        result = detail_sku_lpn_view(rows)
    elif lpn:
        result = detail_lpn_view(rows)
    elif documentNo:
        result = detail_rec_view(rows)
    else:
        result = detail_sku_view(rows)

    result["complete"] = complete
    if searched_completed:
        result["searchedCompleted"] = True
    if WEB_URL:
        result["url"] = f"{WEB_URL}/InboundInquiry?kind=receivingDetails"
    return result


def search_container_details(filters, documentNo, sku, lpn):
    """Fetch every page, then keep only exact matches on documentNo and sku.

    The API matches partial text, so rows for other POs or SKUs can come back.
    Returns (rows, complete).
    """
    items, _total, complete = fetch_all_lines(filters)
    rows = [
        r for r in items
        if (not documentNo or str(r.get("documentNo", "")).lower() == documentNo.lower())
        and (not sku or str(r.get("sku", "")).lower() == sku.lower())
        and (not lpn or str(r.get("lpn", "")).lower() == lpn.lower())
    ]
    return rows, complete

def count_lpns_by_status(rows):
    by = {}
    for r in rows:
        if r.get("lpn"):
            by.setdefault(r.get("status") or "Unknown", set()).add(r["lpn"])
    return {s: len(l) for s, l in by.items()}

def container_triple_view(rows):
    pass

def container_lpn_rec_view(rows):
    pass

def container_sku_rec_view(rows):
    pass

def container_sku_lpn_view(rows):
    pass

def container_lpn_view(rows):
    # keep lpn 
    lines = [
        {
            "documentNo": r.get("documentNo"),
            "lineNumber": r.get("lineNumber"),
            "poNo": r.get("poNo"),
            "hostHeaderNo": r.get("hostHeaderNo"),
            "hostDetailNo": r.get("hostDetailNo"),
            "itemDesc": r.get("itemDesc"),
            "skuFullName": r.get("skuFullName"),
            "sku": r.get("sku"),
            "description": r.get("description"),
            "packUomCode": r.get("packUomCode"),
            "displayUom": r.get("displayUom"),
            "baseQuantity": r.get("baseQuantity"),
            "basePendingQuantity": r.get("basePendingQuantity"),
            "baseQuantityUnit": r.get("baseQuantityUnit"),
            "status": r.get("status"),
            "inventorySts": r.get("inventorySts"),
            "location": r.get("location"),
            "putawayRule": r.get("putawayRule"),
            "recvDt": r.get("recvDt"),
            "expiryDt": r.get("expiryDt"),
            "manufactureDt": r.get("manufactureDt"),
            "createdDt": r.get("createdDt"),
        }
        for r in rows
    ]
    top = sorted(lines, key=lambda line: line.get("basePendingQuantity") or 0, reverse=True)[:ROW_LIMIT]
    metadata = {
        "lpn": rows[0].get("lpn"),
        "totalSkus": len({r.get("sku") for r in rows if r.get("sku")}),
        "totalReceipts": len({r.get("documentNo") for r in rows if r.get("documentNo")}),
        "totalQuantity": sum((r.get("baseQuantity") or 0) for r in rows),
        "totalRows": len(rows),
        "firstReceived": min((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "lastReceived": max((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "earliestExpiry": min((r.get("expiryDt") for r in rows if r.get("expiryDt")), default=None),
    }
    return {
        **metadata,
        "lines": top,
        "linesShown": len(top),
    }

def container_sku_view(rows): 
    # keep sku and description
    lines = [
        {
            "documentNo": r.get("documentNo"),
            "lineNumber": r.get("lineNumber"),
            "poNo": r.get("poNo"),
            "hostHeaderNo": r.get("hostHeaderNo"),
            "hostDetailNo": r.get("hostDetailNo"),
            "lpn": r.get("lpn"),
            "packUomCode": r.get("packUomCode"),
            "displayUom": r.get("displayUom"),
            "baseQuantity": r.get("baseQuantity"),
            "basePendingQuantity": r.get("basePendingQuantity"),
            "baseQuantityUnit": r.get("baseQuantityUnit"),
            "status": r.get("status"),
            "inventorySts": r.get("inventorySts"),
            "location": r.get("location"),
            "putawayRule": r.get("putawayRule"),
            "recvDt": r.get("recvDt"),
            "expiryDt": r.get("expiryDt"),
            "manufactureDt": r.get("manufactureDt"),
            "createdDt": r.get("createdDt"),
        }
        for r in rows
    ]
    top = sorted(lines, key=lambda line: line.get("basePendingQuantity") or 0, reverse=True)[:ROW_LIMIT]
    metadata = {
        "sku": rows[0].get("sku"),
        "description": rows[0].get("description"),
        "itemDesc": rows[0].get("itemDesc"),
        "skuFullName": rows[0].get("skuFullName"),
        "totalReceipts": len({r.get("documentNo") for r in rows if r.get("documentNo")}),
        "totalQuantity": sum((r.get("baseQuantity") or 0) for r in rows),
        "totalContainers": len({r.get("lpn") for r in rows if r.get("lpn")}),
        "totalRows": len(rows),
        "firstReceived": min((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "lastReceived": max((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "byStatus": count_lpns_by_status(rows),
        "earliestExpiry": min((r.get("expiryDt") for r in rows if r.get("expiryDt")), default=None),
    }
    return {
        **metadata,
        "lines": top,
        "linesShown": len(top),
    }

def container_rec_view(rows):
    # keep receipt no
    lines = [
        {
            "lineNumber": r.get("lineNumber"),
            "poNo": r.get("poNo"),
            "hostHeaderNo": r.get("hostHeaderNo"),
            "hostDetailNo": r.get("hostDetailNo"),
            "sku": r.get("sku"),
            "description": r.get("description"),
            "itemDesc": r.get("itemDesc"),
            "skuFullName": r.get("skuFullName"),
            "lpn": r.get("lpn"),
            "packUomCode": r.get("packUomCode"),
            "displayUom": r.get("displayUom"),
            "baseQuantity": r.get("baseQuantity"),
            "basePendingQuantity": r.get("basePendingQuantity"),
            "baseQuantityUnit": r.get("baseQuantityUnit"),
            "status": r.get("status"),
            "inventorySts": r.get("inventorySts"),
            "location": r.get("location"),
            "putawayRule": r.get("putawayRule"),
            "recvDt": r.get("recvDt"),
            "expiryDt": r.get("expiryDt"),
            "manufactureDt": r.get("manufactureDt"),
            "createdDt": r.get("createdDt"),
        }
        for r in rows
    ]
    metadata = {
        "documentNo": rows[0].get("documentNo"),
        "totalContainers": len({r.get("lpn") for r in rows if r.get("lpn")}),
        "totalSkus": len({r.get("sku") for r in rows if r.get("sku")}),
        "totalRows": len(rows),
        "totalQuantity": sum((r.get("baseQuantity") or 0) for r in rows),
        "byStatus": count_lpns_by_status(rows),
        "firstReceived": min((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "lastReceived": max((r.get("recvDt") for r in rows if r.get("recvDt")), default=None),
        "earliestExpiry": min((r.get("expiryDt") for r in rows if r.get("expiryDt")), default=None),
        "pendingLines": len([r for r in rows if (r.get("basePendingQuantity") or 0) > 0]),
    }
    top = sorted(lines, key=lambda line: line.get("basePendingQuantity") or 0, reverse=True)[:ROW_LIMIT]
    return {
        **metadata,
        "lines": top,
        "linesShown": len(top),
    }

@tool
def get_receipt_container(
    documentNo: str = "",
    sku: str = "",
    lpn: str = "",
    includeCompleted: bool = False
) -> dict:
    """
    Search received containers (LPNs) in the WMS and return a summary with at
    most 5 rows.

    A container row is one SKU on one LPN received against a receipt. Use
    this tool for what was actually received: which LPNs, their status,
    inventory status, putaway rule, location and receive dates. For expected
    versus received quantities per receipt line, use get_receipt_detail.

    Filters (at least one is required; exact match; they combine):
    - documentNo: a receipt number (for example REC26062100046).
    - sku: a SKU.
    - lpn: an LPN (container id).
    Completed and cancelled receipts are left out unless includeCompleted is
    true; if nothing matches, the tool retries with them and sets
    searchedCompleted.

    Returns, by filter combination (totals cover ALL matching rows; lines
    holds at most 5, with linesShown saying how many):
    - documentNo: documentNo, poNo, totalContainers, totalSkus, totalRows,
      totalQuantity, byStatus (containers per status), firstReceived,
      lastReceived, earliestExpiry, pendingLines, and lines (one per row).
    - sku: sku, description, totalReceipts, totalContainers, totalRows,
      totalQuantity, byStatus, firstReceived, lastReceived, earliestExpiry,
      and lines (one per row, with documentNo and lpn).
    - lpn: lpn, totalSkus, totalReceipts, totalQuantity, totalRows,
      firstReceived, lastReceived, earliestExpiry, and lines (one per row).
    Other filter combinations are not available yet.
    Every row has its own status, so one receipt can have open and closed
    containers. Quantities are in base units. Every result also has complete
    (false means the totals may not cover every row) and a url to the
    inquiry page when configured.
    """

    logger.info(
        "get_receipt_container called: documentNo = %r, sku = %r, lpn = %r, includeCompleted = %r",
        documentNo, sku, lpn, includeCompleted,
    )

    documentNo = documentNo.strip()
    sku = sku.strip()
    lpn = lpn.strip()

    if not any([
        documentNo, sku, lpn,
    ]):
        return {
            "error": "At least one receipt container filter is required."
        }
    
    filters = {
        "WarehouseCode": WAREHOUSE,
        "DocumentNo": documentNo,
        "Sku": sku,
        "Lpn": lpn,
        "IncludeCompleted": includeCompleted
    }

    searched_completed = False
    try:
        rows, complete = search_container_details(filters, documentNo, sku, lpn)
        if not rows and not includeCompleted:
            rows, complete = search_container_details(
                {**filters, "IncludeCompleted": True}, documentNo, sku, lpn
            )
            searched_completed = True
    except requests.RequestException as e:
        logger.exception("get_receipt_container: WMS request failed")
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
            "message": "No container lines matched.",
            "complete": complete,
            "searchedCompleted": searched_completed,
        }
    if documentNo and sku and lpn:
        result = container_triple_view(rows)
    elif documentNo and lpn:
        result = container_lpn_rec_view(rows)
    elif documentNo and sku:
        result = container_sku_rec_view(rows)
    elif sku and lpn:
        result = container_sku_lpn_view(rows)
    elif lpn:
        result = container_lpn_view(rows)
    elif documentNo:
        result = container_rec_view(rows)
    else:
        result = container_sku_view(rows)

    result["complete"] = complete
    if searched_completed:
        result["searchedCompleted"] = True
    if WEB_URL:
        result["url"] = f"{WEB_URL}/InboundInquiry?kind=receivingContainers"
    return result

# WIP get_receipt_date: commented out so the module parses. Not registered.
# @tool
# def get_receipt_date(
#     documentNo: str = "",
#     includeCompleted: bool = False
# ) -> dict:
# '''
# it's a tool
# '''
#     logger.info(
#         "get_receipt_container called: documentNo = %r, includeCompleted = %r",
#         documentNo, includeCompleted,
#     )

#     documentNo = documentNo.strip()

#     if not documentNo:
#         return {
#             "error": "documentNo is required to use this tool."
#         }
    
#     try:
#         data = call_wms(
#             "/api/app/inbound-inquiry/receiving-dates",
#             {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
#         )
#         rows, complete = search_receipt_details(filters, documentNo, sku, lpn)
#         if not rows and not includeCompleted:
#             rows, complete = search_receipt_details(
#                 {**filters, "IncludeCompleted": True}, documentNo, sku, lpn
#             )
#             searched_completed = True
#     except requests.RequestException as e:
#         logger.exception("get_receipt_detail: WMS request failed")
#         if e.response is not None:
#             return {
#                 "error": f"The WMS request failed (HTTP {e.response.status_code}). "
#                         "Tell the user the search could not be completed."
#             }
#         return {
#             "error": "Could not reach the WMS. "
#                     "Tell the user the search could not be completed."
#         }