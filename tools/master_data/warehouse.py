import os
import logging
import requests
from typing import Literal

from langchain_core.tools import tool
from agent.wms_client import call_wms, pick
from collections import Counter

from fields.master_data import (
    LOCATION_INFO_FIELDS,
    KIND_ROW_FIELDS,
    KIND_COUNT_FIELDS,
    SEARCH_REQUIRED_KINDS,
)

logger = logging.getLogger(__name__)

WAREHOUSE = os.environ["WMS_WAREHOUSE"]
COMPANY = os.environ["WMS_COMPANY"]
MAX_PAGES = 10
PAGE_SIZE = 200
ROW_LIMIT = 5     # rows shown per get_kind_header call

@tool
def get_company_info(
    code: Literal["D1HQ", "MHQ"],
) -> str:
    """
    Retrieve official profile and details for a specific company entity.

    Use this tool when the user asks about a company's full name, address and location
    or general overview for one of our entities. Do NOT use this tool
    to compare multiple companies at once

    Args:
        code: The unique company entity code. Must be one of:
            - "D1HQ": [Mr Dollar Headquarters]
            - "MHQ": [Mr DIY Headquarters]

    Returns kind, code, name, active, fullAddress, city, stateCode and url.
    url links to the WMS company master page, which lists all companies and
    is not filtered to this one: call it the company master page.
    """
    kind = "company"

    logger.info(
        "get_company_info called: kind = %r, code = %r",
        kind, code
    )

    data = call_wms(
        "/api/app/foundation-master/detail",
        {
            "kind": kind, 
            "code":code
        },
    )

    addressParts = [data.get("address1"), data.get("address2")]

    return {
        "kind" : data.get("kind"),
        "code" : data.get("code"),
        "name" : data.get("name"),
        "active" : data.get("active"),
        "fullAddress": " ".join(p.strip() for p in addressParts if p),
        "city" : data.get("city"),
        "stateCode" : data.get("stateCode"),
        "url" : "https://localhost:44342/MasterData/Foundation?kind=company"
    }

@tool
def get_warehouse_info(
    code: Literal['WMWHSE1']
):
    """
    Retrieve official profile and details for a specific warehouse entity.

    Use this tool when the user asks about a warehouse's full name, address and location
    or general overview for one of our entities. Do NOT use this tool
    to compare multiple warehouses at once

    Args:
        code: The unique warehouse code. Must be one of:
            - "WMWHSE1" : [Warehouse 1]

    Returns kind, code, name, active, fullAddress, city, stateCode and url.
    url links to the WMS warehouse master page, which lists all warehouses
    and is not filtered to this one: call it the warehouse master page.
    """
    kind = "warehouse"
    logger.info(
        "get_warehouse_info called: kind = %r, code = %r",
        kind, code
    )

    data = call_wms(
        "/api/app/foundation-master/detail",
        {
            "kind": kind, 
            "code":code
        },
    )

    addressParts = [data.get("address1"), data.get("address2")]

    return {
        "kind" : data.get("kind"),
        "code" : data.get("code"),
        "name" : data.get("name"),
        "active" : data.get("active"),
        "fullAddress": " ".join(p.strip() for p in addressParts if p),
        "city" : data.get("city"),
        "stateCode" : data.get("stateCode"),
        "url": "https://localhost:44342/MasterData/Foundation?kind=warehouse"
    }

@tool
def get_location_info(
    warehouseCode: Literal['WMWHSE1'],
    location : str = "",
):
    """
        Retrieve the setup of ONE warehouse storage location by its exact code.

        Use this tool when the user asks how a location is configured: its area,
        zone, group or type, status, putaway zone, size, whether it is a pick face,
        whether it allows mixed items/lots/UOMs, or whether it tracks containers
        or lots. Do NOT use it for stock: it returns no items, quantities or LPNs
        in the location. Do NOT use it to search or list locations; it needs one
        complete location code.

        Args:
            warehouseCode: The warehouse the location belongs to. Must be "WMWHSE1".
            location: The full, exact location code, e.g. "1L0-01-01-A". Do not
                guess or shorten it; ask the user if it is unknown or partial.

        Returns the location's setup fields and url. url links to the WMS
        location master page, which is not filtered to this location: call it
        the location master page, and tell the user to search for the code there.
    """
    if not location:
        return {
            "error": "Location must be provided"
        }

    logger.info(
        "get_location_info called: kind = %r, code = %r",
        warehouseCode, location
    )

    data = call_wms(
        "/api/app/foundation-master/location-detail",
        {
            "warehouseCode": warehouseCode, 
            "location" : location
        },
    )
    data = pick(data, LOCATION_INFO_FIELDS)
    data["url"] = "https://localhost:44342/MasterData/Foundation?kind=location"

    return data

@tool
def get_area_zone_info(
    locType: Literal["zone", "area"]
):
    """
    Get the link to the WMS zone or area master page.

    get_kind_header lists zone and area codes, names, types and statuses.
    Other zone and area details (settings, which locations belong to them)
    are not available to you. This tool returns only a link to the WMS page
    where the user can look them up. Use it when the user asks how a zone or
    area is set up or what it contains, for example after get_location_info
    returned zone "STD_PK" or area "LASRS". Do NOT use it for one location's
    setup (use get_location_info) or for stock.

    Args:
        locType: "zone" for zone details, "area" for area details. If the
            question covers both, call once for each.

    Returns {"url": ...}: a link to the zone or area master page. It lists
    all zones or areas and is not filtered to any one code: call it the zone
    (or area) master page and tell the user to search for the code there.
    Say plainly that you cannot see those details yourself, and never
    explain or guess what a zone or area code means.
    """
    if locType == "zone":
        return {
            "url": "https://localhost:44342/MasterData/Foundation?kind=zone&fixed=true"
        }
    elif locType == "area":
        return {
            "url": "https://localhost:44342/MasterData/Foundation?kind=area&fixed=true"
        }

@tool
def get_business_partner_detail(
    kind: Literal["vendor", "customer"],
    code: str = "",
):
    """
    Retrieve the profile of ONE vendor or customer by its exact code.

    Use this tool when the user asks for a vendor's or customer's full name,
    address, city, type or whether it is active, and gives the code. Set kind
    to "vendor" for suppliers we buy from and "customer" for parties we ship
    to. It needs the complete, exact code: it cannot search by name or
    partial code. If the user gives only a name or part of a code, find the
    code first with get_kind_header (kind vendor or customer, with search).
    If it is unclear whether the code is a vendor or a customer, ask. Do NOT use it for orders, receipts, shipments, items or
    performance; it returns the partner record only.

    Args:
        kind: "vendor" or "customer".
        code: The full, exact vendor or customer code. Do not guess, shorten
            or derive it from a name.

    Returns kind, code, type, fullName, active, fullAddress, city and url.
    type is a code: report it as returned and do not explain it. Missing or
    null fields are unknown. url links to the WMS vendor or customer master
    page, which is not filtered to this partner: call it the vendor (or
    customer) master page and tell the user to search for the code there.
    """
    code = code.strip()
    if not code:
        return {
            "error": f"A {kind} code must be provided."
        }

    logger.info(
        "get_business_partner_detail called: kind = %r, code = %r",
        kind, code
    )

    data = call_wms(
        "/api/app/foundation-master/business-partner-detail",
        {
            "kind": kind,
            "companyCode": COMPANY,
            "code": code,
        },
    )
    addressParts = [data.get("address1"), data.get("address2"), data.get("address3")]
    fullAddress = " ".join(p.strip() for p in addressParts if p)

    return {
        "kind" : kind,
        "code" : data.get("code"),
        "type" : data.get("type"),
        "shortName": data.get("shortName"),
        "fullName" : data.get("fullName"),
        "active" : data.get("active"),
        "fullAddress" : fullAddress,
        "city" : data.get("city"),
        "url" : f"https://localhost:44342/MasterData/Foundation?kind={kind}&fixed=true"
    }

def fetch_all_items(filters, endpoint):
    items = []
    total_count = None
    for _ in range(MAX_PAGES):
        data = call_wms(
            endpoint,
            {**filters, "MaxResultCount": PAGE_SIZE, "SkipCount": len(items)},
        )
        page = data.get("items", [])
        total_count = data.get("totalCount")
        items.extend(page)
        if not page or (total_count is not None and len(items) >= total_count):
            break
    complete = total_count is not None and len(items) >= total_count
    return items, total_count, complete

def count_by(items, field):
    """Count items per value of field. Missing or empty values count as "Unknown"."""
    return dict(Counter(
        item.get(field) if item.get(field) not in (None, "") else "Unknown"
        for item in items
    ))

@tool
def get_kind_header(
    kind: Literal[
        "company",
        "warehouse",
        "location",
        "vendor",
        "customer",
        "area",
        "zone",
        "workzone",
        "printer",
        "cartonization",
        "cartonzone",
        "subsystem",
        "packuom",
        "config",
        "master",
        "route",
        "cartontype",
        "country",
        "state",
        "containerconfig",
        "runningnumber",
        "putawaystrategy",
        "allocationstrategy",
        "replenishstrategy",
        "lotconfig",
    ],
    search: str = "",
    includeInactive: bool = False,
) -> dict:
    """
    List or count master data records of one kind (zones, printers, areas,
    strategies, countries ...), optionally narrowed by a search term.

    Use this tool when the user asks how many records of a kind exist, how they
    break down (for example zones by type), or to find records whose code or
    name contains a term. For the full setup of ONE location use
    get_location_info; for ONE vendor or customer use get_business_partner_detail.

    Args:
        kind: the master data kind to list.
        search: text to match in code, name or short name (partial match). Required for
            location, packuom, vendor and customer, which are too large to list.
        includeInactive: true to include inactive records. Default false
            returns active records only.

    Returns:
    - totalCount: how many records matched.
    - complete: false means not every match was read; then no breakdowns are
      given and totalCount is the only reliable figure.
    - by<Field> (for example byType, byStatus): number of records per value,
      only for fields that are real categories for this kind, and only when
      complete is true. byActive appears when includeInactive is true.
    - uniqueCodes: present when some records share a code, so totalCount is
      higher than the number of distinct codes.
    - rows: at most 5 records, in WMS order (not a ranking); rowsShown says how
      many. Field meanings vary by kind: report values such as status, area
      or zone as returned, and do not explain codes you were not given.
    - url: the WMS master page for this kind, not filtered to the search.
    """
    search = search.strip()
    logger.info(
        "get_kind_header called: kind = %r, search = %r, includeInactive = %r",
        kind, search, includeInactive,
    )

    if kind in SEARCH_REQUIRED_KINDS and not search:
        return {
            "error": f"There are too many {kind} records to list. "
                     "Ask the user for a code or name to search for."
        }

    filters = {
        "Kind": kind,
        "WarehouseCode": WAREHOUSE,
        "Search": search,
        "IncludeInactive": includeInactive,
    }

    try:
        items, total_count, complete = fetch_all_items(filters, "/api/app/foundation-master")
    except requests.RequestException as e:
        logger.exception("get_kind_header: WMS request failed")
        if e.response is not None:
            return {
                "error": f"The WMS request failed (HTTP {e.response.status_code}). "
                         "Tell the user the search could not be completed."
            }
        return {
            "error": "Could not reach the WMS. "
                     "Tell the user the search could not be completed."
        }

    result = {
        "kind": kind,
        "totalCount": total_count,
        "complete": complete,
    }

    # Breakdowns come from ALL fetched items, and only when the fetch is
    # complete: the API returns rows sorted, so a partial fetch is skewed.
    if complete:
        if includeInactive:
            result["byActive"] = count_by(items, "active")
        for field in KIND_COUNT_FIELDS.get(kind, []):
            result["by" + field[0].upper() + field[1:]] = count_by(items, field)
        codes = {item.get("code") for item in items if item.get("code")}
        if len(codes) != len(items):
            result["uniqueCodes"] = len(codes)

    # Rows are capped only after the metadata is built.
    rows = [pick(item, KIND_ROW_FIELDS[kind]) for item in items[:ROW_LIMIT]]
    result["rows"] = rows
    result["rowsShown"] = len(rows)
    result["url"] = f"https://localhost:44342/MasterData/Foundation?kind={kind}"
    return result
