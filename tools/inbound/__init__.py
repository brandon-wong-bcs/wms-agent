"""Inbound tools: purchase orders and receipts."""

from tools.inbound.purchase_order import get_PO_list, get_PO_detail, get_all_PO_vendor
from tools.inbound.receipt import get_receipt_list, get_receipt_detail, get_receipt_container

INBOUND_TOOLS = [
    get_PO_list,
    get_PO_detail,
    get_all_PO_vendor,
    get_receipt_list,
    get_receipt_detail,
    get_receipt_container,
]
