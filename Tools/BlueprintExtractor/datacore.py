"""DataCore reader adapted from SC Blueprint Tracker's DataCore reader.

Copyright (C) 2026 ShoGy-HR
Licensed under GPL-3.0-or-later. See LICENSE and NOTICE.
"""

import struct
from functools import lru_cache
from pathlib import Path

BOOL, I8, I16, I32, I64, U8, U16, U32, U64, STRING, F32, F64, LOCALIZED, GUID, ENUM, CLASS, SMART_PTR, WEAK_PTR, REFERENCE = (
    1,
    2,
    3,
    4,
    5,
    6,
    7,
    8,
    9,
    0xA,
    0xB,
    0xC,
    0xD,
    0xE,
    0xF,
    0x10,
    0x110,
    0x210,
    0x310,
)

VALUE_SIZES = {
    BOOL: 1,
    I8: 1,
    I16: 2,
    I32: 4,
    I64: 8,
    U8: 1,
    U16: 2,
    U32: 4,
    U64: 8,
    STRING: 4,
    F32: 4,
    F64: 8,
    LOCALIZED: 4,
    GUID: 16,
    ENUM: 4,
    SMART_PTR: 8,
    WEAK_PTR: 8,
    REFERENCE: 20,
}

STRUCT_FORMATS = {
    BOOL: "<?",
    I8: "<b",
    I16: "<h",
    U32: "<I",
    I64: "<q",
    U8: "<B",
    U16: "<H",
    I32: "<i",
    U32: "<I",
    U64: "<Q",
    F32: "<f",
    F64: "<d",
}

NO_PARENT = 0xFFFFFFFF


def format_guid(raw: bytes) -> str:
    """Format a DataCore GUID."""
    if len(raw) != 16:
        raise ValueError("A DataCore GUID must contain 16 bytes")
    value = raw[7::-1].hex() + raw[15:7:-1].hex()
    return (
        f"{value[:8]}-{value[8:12]}-{value[12:16]}-"
        f"{value[16:20]}-{value[20:32]}"
    )


class DataCoreFile:
    """Read structs, records, arrays, and references from a DataCore file."""

    def __init__(self, path: Path):
        self.data = path.read_bytes()
        if len(self.data) < 120:
            raise ValueError("The DataCore file is smaller than its header")

        header = struct.unpack_from("<30I", self.data, 0)
        self.version = header[1]
        if self.version < 6:
            raise ValueError(f"Unsupported DataCore version: {self.version}")

        (
            struct_count,
            property_count,
            enum_count,
            map_count,
            self.record_count,
            bool_count,
            i8_count,
            i16_count,
            i32_count,
            i64_count,
            u8_count,
            u16_count,
            u32_count,
            u64_count,
            f32_count,
            f64_count,
            guid_count,
            string_count,
            localized_count,
            enum_value_count,
            smart_ptr_count,
            weak_ptr_count,
            reference_count,
            enum_offset_count,
            text_size,
            blob_size,
        ) = header[4:30]

        offset = 120
        self.structs = self._read_table(offset, struct_count, "<IIHHI", 16)
        offset += struct_count * 16
        self.properties = self._read_table(
            offset, property_count, "<IHHHH", 12
        )
        offset += property_count * 12
        self.enums = self._read_table(offset, enum_count, "<IHH", 8)
        offset += enum_count * 8
        self.maps = self._read_table(offset, map_count, "<II", 8)
        offset += map_count * 8

        self.record_offset = offset
        self.record_size = 36 if self.version >= 8 else 32
        offset += self.record_count * self.record_size
        self.array_offsets = {}
        for data_type, count, size in (
            (I8, i8_count, 1),
            (I16, i16_count, 2),
            (I32, i32_count, 4),
            (I64, i64_count, 8),
            (U8, u8_count, 1),
            (U16, u16_count, 2),
            (U32, u32_count, 4),
            (U64, u64_count, 8),
            (BOOL, bool_count, 1),
            (F32, f32_count, 4),
            (F64, f64_count, 8),
            (GUID, guid_count, 16),
            (STRING, string_count, 4),
            (LOCALIZED, localized_count, 4),
            (ENUM, enum_value_count, 4),
            (SMART_PTR, smart_ptr_count, 8),
            (WEAK_PTR, weak_ptr_count, 8),
            (REFERENCE, reference_count, 20),
        ):
            self._ensure(offset, count * size)
            self.array_offsets[data_type] = offset
            offset += count * size

        offset += enum_offset_count * 4
        self.text_offset = offset
        offset += text_size
        self.blob_offset = offset
        offset += blob_size
        self.instance_offset = {}
        for count, struct_index in self.maps:
            self.instance_offset[struct_index] = (offset, count)
            offset += count * self.struct_size(struct_index)
        self._ensure(0, offset)

    def _ensure(self, offset: int, size: int) -> None:
        if offset < 0 or size < 0 or offset + size > len(self.data):
            raise ValueError("The DataCore file contains an invalid offset or size")

    def _read_table(
        self, offset: int, count: int, format_string: str, row_size: int
    ) -> list[tuple[int, ...]]:
        self._ensure(offset, count * row_size)
        return [
            struct.unpack_from(format_string, self.data, offset + index * row_size)
            for index in range(count)
        ]

    def _table_string(self, base: int, string_offset: int) -> str:
        if string_offset < 0:
            raise ValueError("The DataCore file contains an invalid string offset")
        start = base + string_offset
        self._ensure(start, 1)
        end = self.data.find(b"\0", start)
        if end < 0:
            raise ValueError("The DataCore file contains an unterminated string")
        return self.data[start:end].decode("utf-8", "replace")

    def text(self, offset: int) -> str:
        return self._table_string(self.text_offset, offset)

    def name(self, offset: int) -> str:
        return self._table_string(self.blob_offset, offset)

    @lru_cache(maxsize=None)
    def all_properties(self, struct_index: int) -> tuple[int, ...]:
        if not 0 <= struct_index < len(self.structs):
            raise ValueError(f"Invalid DataCore struct index: {struct_index}")
        _, parent_index, property_count, first_property, _ = self.structs[struct_index]
        inherited = (
            self.all_properties(parent_index)
            if parent_index != NO_PARENT
            else ()
        )
        end = first_property + property_count
        if end > len(self.properties):
            raise ValueError("The DataCore struct has invalid properties")
        return inherited + tuple(range(first_property, end))

    @lru_cache(maxsize=None)
    def struct_size(self, struct_index: int) -> int:
        size = 0
        for property_index in self.all_properties(struct_index):
            _, nested_struct, data_type, array_count, _ = self.properties[property_index]
            if array_count:
                size += 8
            elif data_type == CLASS:
                size += self.struct_size(nested_struct)
            elif data_type in VALUE_SIZES:
                size += VALUE_SIZES[data_type]
            else:
                raise ValueError(f"Unsupported DataCore type: {data_type:#x}")
        return size

    def struct_name(self, struct_index: int) -> str:
        return self.name(self.structs[struct_index][0])

    def _value(self, data_type: int, offset: int):
        if data_type in STRUCT_FORMATS:
            self._ensure(offset, VALUE_SIZES[data_type])
            return struct.unpack_from(STRUCT_FORMATS[data_type], self.data, offset)[0]
        if data_type in {STRING, LOCALIZED, ENUM}:
            self._ensure(offset, 4)
            return self.text(struct.unpack_from("<I", self.data, offset)[0])
        if data_type == GUID:
            self._ensure(offset, 16)
            return format_guid(self.data[offset : offset + 16])
        if data_type in {SMART_PTR, WEAK_PTR}:
            self._ensure(offset, 8)
            struct_index, instance_index = struct.unpack_from("<II", self.data, offset)
            if struct_index == NO_PARENT:
                return None
            kind = "ptr" if data_type == SMART_PTR else "wptr"
            return kind, struct_index, instance_index
        if data_type == REFERENCE:
            self._ensure(offset, 20)
            raw_guid = self.data[offset + 4 : offset + 20]
            if raw_guid == bytes(16):
                return None
            return "ref", format_guid(raw_guid)
        raise ValueError(f"Unsupported DataCore type: {data_type:#x}")

    def instance(
        self, struct_index: int, instance_index: int, depth: int = 0, follow: bool = True
    ) -> dict:
        if struct_index not in self.instance_offset:
            raise ValueError(f"Missing DataCore instances for struct {struct_index}")
        base, count = self.instance_offset[struct_index]
        if not 0 <= instance_index < count:
            raise ValueError(
                f"Invalid DataCore instance index {instance_index} for struct {struct_index}"
            )
        return self.read(
            struct_index,
            base + instance_index * self.struct_size(struct_index),
            depth,
            follow,
        )

    def read(
        self, struct_index: int, offset: int, depth: int = 0, follow: bool = True
    ) -> dict:
        if depth > 100:
            raise ValueError("DataCore pointer depth exceeds the safety limit")
        result = {"_t": self.struct_name(struct_index)}
        for property_index in self.all_properties(struct_index):
            property_name, nested_struct, data_type, array_count, _ = self.properties[
                property_index
            ]
            name = self.name(property_name)
            if array_count:
                self._ensure(offset, 8)
                count, first = struct.unpack_from("<II", self.data, offset)
                offset += 8
                if data_type == CLASS:
                    value = [
                        self.instance(nested_struct, first + item, depth + 1, follow)
                        for item in range(count)
                    ]
                else:
                    if data_type not in self.array_offsets:
                        raise ValueError(f"Unsupported DataCore array type: {data_type:#x}")
                    size = VALUE_SIZES[data_type]
                    start = self.array_offsets[data_type] + first * size
                    self._ensure(start, count * size)
                    value = [
                        self._value(data_type, start + item * size)
                        for item in range(count)
                    ]
                    if data_type == SMART_PTR and follow:
                        value = [
                            self.instance(item[1], item[2], depth + 1, follow)
                            if item
                            else None
                            for item in value
                        ]
            elif data_type == CLASS:
                value = self.read(nested_struct, offset, depth + 1, follow)
                offset += self.struct_size(nested_struct)
            else:
                size = VALUE_SIZES.get(data_type)
                if size is None:
                    raise ValueError(f"Unsupported DataCore type: {data_type:#x}")
                value = self._value(data_type, offset)
                offset += size
                if data_type == SMART_PTR and follow and value:
                    value = self.instance(value[1], value[2], depth + 1, follow)
            result[name] = value
        return result

    def records(self) -> list[dict]:
        records = []
        for index in range(self.record_count):
            offset = self.record_offset + index * self.record_size
            self._ensure(offset, self.record_size)
            name_offset, file_offset, _, struct_index = struct.unpack_from(
                "<IIII", self.data, offset
            )
            guid_start = offset + self.record_size - 20
            raw_guid = self.data[guid_start : guid_start + 16]
            instance_index, _ = struct.unpack_from(
                "<HH", self.data, guid_start + 16
            )
            records.append(
                {
                    "name": self.name(name_offset),
                    "file": self.text(file_offset),
                    "si": struct_index,
                    "guid": format_guid(raw_guid),
                    "ii": instance_index,
                    "raw": raw_guid,
                }
            )
        return records
