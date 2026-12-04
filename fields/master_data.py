LOCATION_INFO_FIELDS = [
    "warehouseCode",
    "location",
    "template",
    "group",
    "area",
    "type",
    "zone",
    "status",
    "checkDigitActive",
    "checkDigit",
    "containerTracked",
    "mixItem",
    "mixLot",
    "mixUom",
    "deep",
    "stack",
    "maxVolume",
    "maxWeight",
    "pickSequence",
    "pickFaceLocation",
    "active",
    "maxSkuCount",
    "length",
    "width",
    "height",
    "putawaySequence",
    "putawayZone",
    "deepStackUom",
    "allowDynamicPickFace",
    "mixPackId",
    "lotTracked",
]

# get_kind_header: row fields kept per kind (your lists, unchanged).
KIND_ROW_FIELDS = {
    "company": ["code", "name", "active"],
    "warehouse": ["code", "name", "warehouseCode", "shortName", "active"],
    "location": ["code", "name", "warehouseCode", "type", "group", "area", "zone", "status", "active"],
    "vendor": ["code", "name", "shortName", "type", "group", "active"],
    "customer": ["code", "name", "shortName", "type", "group", "active"],
    "area": ["code", "name", "warehouseCode", "area", "active"],
    "zone": ["code", "name", "warehouseCode", "type", "zone", "status", "active"],
    "workzone": ["code", "name", "warehouseCode", "type", "active"],
    "printer": ["code", "name", "warehouseCode", "type", "status", "active"],
    "cartonization": ["code", "name", "warehouseCode", "shortName", "type", "group", "area", "zone", "status", "active"],
    "cartonzone": ["code", "name", "warehouseCode", "type", "status", "active"],
    "subsystem": ["code", "name", "warehouseCode", "type", "area", "zone", "status", "active"],
    "packuom": ["code", "name", "area", "zone", "active"],
    "config": ["code", "name", "type", "active"],
    "master": ["code", "name", "type", "active"],
    "route": ["code", "name", "area", "status", "active"],
    "cartontype": ["code", "name", "status", "active"],
    "country": ["code", "name", "active"],
    "state": ["code", "name", "shortName", "group", "active"],
    "containerconfig": ["code", "name", "type", "active"],
    "runningnumber": ["code", "name", "warehouseCode", "type", "area", "zone", "status", "active"],
    "putawaystrategy": ["code", "name", "warehouseCode", "type", "status", "active"],
    "allocationstrategy": ["code", "name", "warehouseCode", "type", "status", "active"],
    "replenishstrategy": ["code", "name", "warehouseCode", "type", "status", "active"],
    "lotconfig": ["code", "name", "type", "group", "active"],
}

# get_kind_header: fields counted into by<Field> metadata, only where the field
# is a real category for that kind (checked against live data 2026-12-03).
# Left out on purpose: constant fields, fields that repeat the code, and the
# generic columns reused for other data (printer status = location, packuom
# area/zone = numbers, runningnumber area/zone/status = prefix/format/counter).
KIND_COUNT_FIELDS = {
    "location": ["type", "group", "area", "zone", "status"],
    "vendor": ["type"],
    "zone": ["type", "status"],
    "workzone": ["type"],
    "printer": ["type"],
    "subsystem": ["status"],
    "route": ["area"],
    "state": ["group"],
    "lotconfig": ["group"],
}

# get_kind_header: kinds too large to list without a search term
# (location 44k, packuom 166k, vendor/customer 6.5k rows; the fetch stops at 2000).
SEARCH_REQUIRED_KINDS = {"location", "packuom", "vendor", "customer"}
