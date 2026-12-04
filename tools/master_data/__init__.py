"""Master data tools (items, vendors, locations ...)."""

from tools.master_data.warehouse import (
    get_warehouse_info,
    get_company_info,
    get_location_info,
    get_area_zone_info,
    get_business_partner_detail,
    get_kind_header,
)

MASTER_DATA_TOOLS = [
    get_warehouse_info,
    get_company_info,
    get_location_info,
    get_area_zone_info,
    get_business_partner_detail,
    get_kind_header,
]
