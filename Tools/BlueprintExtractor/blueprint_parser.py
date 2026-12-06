"""Build blueprint JSON from Star Citizen DataCore records.

Adapted from SC Blueprint Tracker's blueprint parser.
Copyright (C) 2026 ShoGy-HR
Licensed under GPL-3.0-or-later. See LICENSE and NOTICE.
"""

import logging
import re
from pathlib import Path

if __package__:
    from .datacore import DataCoreFile
else:
    from datacore import DataCoreFile

LOGGER = logging.getLogger(__name__)


def load_localization(path: Path | None) -> dict[str, str]:
    """Read localization key/value pairs from global.ini."""
    values = {}
    if path is None:
        return values
    with path.open(encoding="utf-8-sig", errors="replace") as file:
        for line in file:
            if "=" not in line:
                continue
            key, value = line.rstrip("\r\n").split("=", 1)
            values[key.split(",", 1)[0].strip().lower()] = value
    return values


def seconds(time_value: dict | None) -> int | float:
    if not time_value:
        return 0
    return (
        time_value.get("days", 0) * 86400
        + time_value.get("hours", 0) * 3600
        + time_value.get("minutes", 0) * 60
        + time_value.get("seconds", 0)
    )


def round_six(value: int | float) -> int | float:
    rounded = round(float(value), 6)
    return int(rounded) if rounded == int(rounded) and abs(rounded) < 1e15 else rounded


class BlueprintParser:
    """Convert DataCore crafting records to the blueprint catalog format."""

    def __init__(self, dcb_path: Path, localization_path: Path | None = None):
        self.data = DataCoreFile(dcb_path)
        self.localization = load_localization(localization_path)
        self.records = self.data.records()
        self.records_by_guid = {record["guid"]: record for record in self.records}
        self.entity_cache = {}
        self.property_cache = {}
        self.current_output = {}

    def _record_data(self, record: dict, follow: bool = True) -> dict:
        return self.data.instance(
            record["si"], record["ii"], follow=follow
        )

    def _localize(self, key: str | None, fallback: str = "") -> str:
        if not key:
            return fallback
        normalized = key.lstrip("@").lower()
        if normalized in self.localization:
            return self.localization[normalized].strip()
        if normalized in {"loc_placeholder", "loc_empty", ""}:
            return fallback
        return fallback or key

    @staticmethod
    def _short_name(name: str) -> str:
        return name.split(".", 1)[1] if "." in name else name

    def _entity(self, guid: str) -> dict | None:
        if guid in self.entity_cache:
            return self.entity_cache[guid]
        record = self.records_by_guid.get(guid)
        if record is None:
            self.entity_cache[guid] = None
            return None

        entity_data = self._record_data(record)
        short_name = self._short_name(record["name"])
        result = {"UUID": guid, "Class": short_name.lower()}
        for component in entity_data.get("Components") or []:
            if component and component.get("_t") == "SAttachableComponentParams":
                attach_def = component.get("AttachDef") or {}
                localization = attach_def.get("Localization") or {}
                result.update(
                    {
                        "Type": attach_def.get("Type") or "",
                        "Subtype": attach_def.get("SubType") or "",
                        "Grade": str(attach_def.get("Grade", "")),
                        "Name": self._localize(
                            localization.get("Name"), short_name
                        ),
                    }
                )
                break
        else:
            result["Name"] = short_name

        self.entity_cache[guid] = result
        return result

    def _resource_name(self, guid: str) -> str:
        record = self.records_by_guid.get(guid)
        if record is None:
            return guid
        resource = self._record_data(record, follow=False)
        return self._localize(
            resource.get("displayName"), self._short_name(record["name"])
        )

    def _gameplay_property(self, guid: str) -> dict:
        if guid in self.property_cache:
            return self.property_cache[guid]
        record = self.records_by_guid.get(guid)
        if record is None:
            raise ValueError(f"DataCore record not found for property {guid}")
        values = self._record_data(record)
        key = re.sub(r"^GPP_", "", self._short_name(record["name"])).lower()
        result = {
            "Key": key,
            "Name": self._localize(values.get("propertyName"), key),
            "Overrides": [],
        }
        for override in values.get("nameOverrides") or []:
            if not override:
                continue
            condition = override.get("condition") or {}
            result["Overrides"].append(
                (
                    set(condition.get("matchItemTypes") or []),
                    set(condition.get("matchSubTypes") or []),
                    self._localize(override.get("propertyName"), result["Name"]),
                )
            )
        unit_format = self._localize(values.get("unitFormat"), "")
        if unit_format:
            result["UnitFormat"] = unit_format
        transformation = values.get("displayTransformation")
        if transformation and "scale" in transformation:
            result["DisplayScale"] = round_six(transformation["scale"])
        self.property_cache[guid] = result
        return result

    def _modifiers(self, contexts: list | None) -> list[dict]:
        output = []
        for context in contexts or []:
            if not context or context.get("_t") != (
                "CraftingCostContext_ResultGameplayPropertyModifiers"
            ):
                continue
            container = context.get("gameplayPropertyModifiers") or {}
            for modifier in container.get("gameplayPropertyModifiers") or []:
                if not modifier:
                    continue
                property_ref = modifier.get("gameplayPropertyRecord")
                if not property_ref or len(property_ref) < 2:
                    continue
                guid = property_ref[1]
                info = self._gameplay_property(guid)
                ranges = [item for item in modifier.get("valueRanges") or [] if item]
                result = {"UUID": guid, "Key": info["Key"]}
                if not ranges:
                    result.update({"QualityRange": [], "ModifierRange": []})
                elif ranges[0].get("_t", "").endswith("_Linear"):
                    first = ranges[0]
                    result["QualityRange"] = {
                        "Min": first["startQuality"],
                        "Max": first["endQuality"],
                    }
                    result["ModifierRange"] = {
                        "AtMinQuality": round_six(first["modifierAtStart"]),
                        "AtMaxQuality": round_six(first["modifierAtEnd"]),
                    }
                    result["ValueRangeType"] = "linear"
                    if len(ranges) > 1:
                        result["ValueSegments"] = [
                            {
                                "QualityMin": item["startQuality"],
                                "QualityMax": item["endQuality"],
                                "ModifierAtStart": round_six(item["modifierAtStart"]),
                                "ModifierAtEnd": round_six(item["modifierAtEnd"]),
                            }
                            for item in ranges
                        ]
                else:
                    first = ranges[0]
                    result["QualityRange"] = {
                        "Min": first["startQuality"],
                        "Max": first["endQuality"],
                    }
                    result["ModifierRange"] = []
                    result["ValueRangeType"] = "linear_integer_additive"
                    result["ValueSegments"] = [
                        {
                            "QualityMin": item["startQuality"],
                            "QualityMax": item["endQuality"],
                            "AdditiveAtStart": item.get("additiveModifierAtStart"),
                            "AdditiveAtEnd": item.get("additiveModifierAtEnd"),
                        }
                        for item in ranges
                    ]

                result["Name"] = info["Name"]
                for types, subtypes, name in info["Overrides"]:
                    if (
                        (not types or self.current_output.get("Type") in types)
                        and (
                            not subtypes
                            or self.current_output.get("Subtype") in subtypes
                        )
                    ):
                        result["Name"] = name
                        break
                for key in ("UnitFormat", "DisplayScale"):
                    if key in info:
                        result[key] = info[key]
                output.append(result)
        return output

    @staticmethod
    def _quantity_multiplier(contexts: list | None) -> int | float:
        multiplier = 1
        for context in contexts or []:
            if context and context.get("_t") == "CraftingCostContext_QuantityMultiplier":
                multiplier *= context.get("multiplier", 1)
        return multiplier

    def _cost(self, cost: dict, multiplier: int | float = 1) -> dict:
        cost_type = cost.get("_t")
        contexts = cost.get("context")
        if cost_type == "CraftingCost_Select":
            name_info = cost.get("nameInfo") or {}
            debug_name = name_info.get("debugName") or ""
            result = {
                "Kind": "group",
                "Key": debug_name,
                "Name": self._localize(
                    name_info.get("displayName"), debug_name.title()
                ),
                "RequiredCount": cost.get("count", 1),
            }
            modifiers = self._modifiers(contexts)
            if modifiers:
                result["Modifiers"] = modifiers
            nested_multiplier = multiplier * self._quantity_multiplier(contexts)
            result["Children"] = [
                self._cost(child, nested_multiplier)
                for child in cost.get("options") or []
                if child
            ]
            return result

        if cost_type == "CraftingCost_Resource":
            resource = cost.get("resource") or []
            if len(resource) < 2:
                raise ValueError("A resource cost has no DataCore resource link")
            guid = resource[1]
            quantity = (cost.get("quantity") or {}).get("standardCargoUnits", 0)
            result = {
                "Kind": "resource",
                "UUID": guid,
                "Name": self._resource_name(guid),
                "QuantityScu": round_six(
                    quantity * multiplier * self._quantity_multiplier(contexts)
                ),
                "MinQuality": cost.get("minQuality", 0),
            }
        elif cost_type == "CraftingCost_Item":
            entity_class = cost.get("entityClass") or []
            if len(entity_class) < 2:
                raise ValueError("An item cost has no DataCore entity link")
            guid = entity_class[1]
            entity = self._entity(guid) or {}
            result = {
                "Kind": "item",
                "UUID": guid,
                "Name": entity.get("Name", guid),
                "Quantity": round_six(
                    cost.get("quantity", 0)
                    * multiplier
                    * self._quantity_multiplier(contexts)
                ),
                "MinQuality": cost.get("minQuality", 0),
            }
        else:
            return {"Kind": "unknown", "Type": cost_type}

        modifiers = self._modifiers(contexts)
        if modifiers:
            result["Modifiers"] = modifiers
        return result

    def _global_record(self) -> dict:
        for record in self.records:
            if self.data.struct_name(record["si"]) == "CraftingGlobalParams":
                return self._record_data(record)
        raise ValueError("DataCore has no CraftingGlobalParams record")

    def _dismantle_settings(self) -> tuple[int | float, int | float]:
        for record in self.records:
            if self.data.struct_name(record["si"]) != "CraftingBlueprintRecord":
                continue
            record_data = self._record_data(record)
            blueprint = record_data.get("blueprint") or {}
            if blueprint.get("_t") != "GenericCraftingBlueprint":
                continue
            process = blueprint.get("processSpecificData") or {}
            if process.get("_t") == "GenericCraftingProcess_Dismantle":
                return (
                    process.get("efficiency", 0.5),
                    seconds(process.get("dismantleTime")),
                )
        raise ValueError("DataCore has no generic dismantle blueprint settings")

    def _reward_pools(self) -> dict[str, list[dict]]:
        pools = {}
        for record in self.records:
            if self.data.struct_name(record["si"]) != "BlueprintPoolRecord":
                continue
            for reward in self._record_data(record).get("blueprintRewards") or []:
                blueprint_record = reward.get("blueprintRecord") if reward else None
                if blueprint_record and len(blueprint_record) >= 2:
                    pools.setdefault(blueprint_record[1], []).append(
                        {
                            "UUID": record["guid"],
                            "Key": self._short_name(record["name"]),
                        }
                    )
        return pools

    def _dismantle_returns(
        self, requirements: dict, efficiency: int | float, blacklist: set[str]
    ) -> list[dict]:
        returns = []

        def collect(node: dict) -> None:
            for child in node.get("Children", []):
                if child["Kind"] == "group":
                    required_count = child.get("RequiredCount", 1)
                    child_count = len(child.get("Children", []))
                    if required_count < child_count:
                        LOGGER.warning(
                            "Omit dismantle returns for choice group %r: "
                            "the recipe requires %s of %s options",
                            child.get("Key", ""),
                            required_count,
                            child_count,
                        )
                        continue
                    collect(child)
                elif child["Kind"] in {"resource", "item"}:
                    if child["UUID"] in blacklist:
                        continue
                    if child["Kind"] == "resource":
                        returns.append(
                            {
                                "Kind": "resource",
                                "UUID": child["UUID"],
                                "Name": child["Name"],
                                "QuantityScu": round_six(
                                    child["QuantityScu"] * efficiency
                                ),
                            }
                        )
                    else:
                        quantity = int(child["Quantity"] * efficiency)
                        if quantity > 0:
                            returns.append(
                                {
                                    "Kind": "item",
                                    "UUID": child["UUID"],
                                    "Name": child["Name"],
                                    "Quantity": quantity,
                                }
                            )

        collect(requirements)
        return returns

    def parse(self) -> list[dict]:
        global_data = self._global_record()
        default_selection = global_data.get("defaultBlueprintSelection") or {}
        default_blueprints = {
            item[1]
            for item in default_selection.get("blueprintRecords") or []
            if item and len(item) >= 2
        }
        blacklist = {
            item[1]
            for item in (
                global_data.get("dismantleBlacklistResources") or []
            ) + (global_data.get("dismantleBlacklistEntityClasses") or [])
            if item and len(item) >= 2
        }
        dismantle_efficiency, dismantle_time = self._dismantle_settings()
        reward_pools = self._reward_pools()
        blueprint_records = [
            record
            for record in self.records
            if self.data.struct_name(record["si"]) == "CraftingBlueprintRecord"
        ]
        output = []
        for index, record in enumerate(blueprint_records, start=1):
            if index == 1 or index % 100 == 0:
                LOGGER.info(
                    "Reading blueprint records: %d/%d",
                    index,
                    len(blueprint_records),
                )
            record_data = self._record_data(record)
            blueprint = record_data.get("blueprint") or {}
            if blueprint.get("_t") != "CraftingBlueprint":
                continue
            process = blueprint.get("processSpecificData") or {}
            kind = process.get("_t", "").replace("CraftingProcess_", "").lower()
            entity_class = process.get("entityClass") or []
            item = self._entity(entity_class[1]) if len(entity_class) >= 2 else None
            self.current_output = item or {}
            category = blueprint.get("category") or []
            availability_pools = {
                pool["UUID"]: pool
                for pool in reward_pools.get(record["guid"], [])
            }
            result = {
                "UUID": record["guid"],
                "Key": self._short_name(record["name"]),
                "Kind": kind,
                "CategoryUUID": category[1] if len(category) >= 2 else None,
                "Output": item or [],
                "Availability": {
                    "Default": record["guid"] in default_blueprints,
                    "RewardPools": sorted(
                        availability_pools.values(), key=lambda pool: pool["Key"]
                    ),
                },
                "Tiers": [],
            }

            for tier_index, tier in enumerate(blueprint.get("tiers") or []):
                recipe = (tier.get("recipe") or {}).get("costs") or {}
                mandatory_cost = recipe.get("mandatoryCost")
                top_cost = self._cost(mandatory_cost) if mandatory_cost else None
                if (
                    top_cost
                    and top_cost["Kind"] == "group"
                    and top_cost["RequiredCount"] < len(top_cost["Children"])
                ):
                    children = [top_cost]
                elif top_cost and top_cost["Kind"] == "group":
                    children = top_cost["Children"]
                else:
                    children = [top_cost] if top_cost else []
                requirements = {"Kind": "root", "Children": children}
                result["Tiers"].append(
                    {
                        "TierIndex": tier_index,
                        "CraftTimeSeconds": round_six(
                            seconds(recipe.get("craftTime"))
                        ),
                        "Requirements": requirements,
                    }
                )

            result["Dismantle"] = {
                "TimeSeconds": round_six(dismantle_time),
                "Efficiency": round_six(dismantle_efficiency),
                "Returns": (
                    self._dismantle_returns(
                        result["Tiers"][0]["Requirements"],
                        dismantle_efficiency,
                        blacklist,
                    )
                    if result["Tiers"]
                    else []
                ),
            }
            output.append(result)
        LOGGER.info("Read %d blueprints", len(output))
        return output


def parse_blueprints(
    dcb_path: Path, localization_path: Path | None = None
) -> list[dict]:
    """Read a DataCore file and return its blueprint records."""
    return BlueprintParser(dcb_path, localization_path).parse()
