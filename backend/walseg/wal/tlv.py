"""页内 TLV 扫描与序列化。"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from walseg.wal.constants import FOOTER_CRC_OFFSET, HEADER_SIZE, MAX_TLV_PAYLOAD


@dataclass(slots=True)
class TlvRecord:
    rtype: int
    payload: bytes
    offset: int


class TlvError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def iter_records(page: bytes, start: int = HEADER_SIZE) -> list[TlvRecord]:
    """顺序扫描 TLV 记录。

    编码端把记录连续打包，页内剩余区域一律零填充；游标在记录边界遇到
    0x00 类型字节即视为填充尾，停止扫描（否则零填充会被误切成大量
    rtype=0/len=0 的空记录，污染解码面的记录计数）。
    """
    records: list[TlvRecord] = []
    off = start
    while off + 3 <= FOOTER_CRC_OFFSET:
        rtype = page[off]
        if rtype == 0x00:
            break
        (length,) = struct.unpack_from("<H", page, off + 1)
        end = off + 3 + length
        if length > MAX_TLV_PAYLOAD:
            raise TlvError("LEN_PAST_PAGE", f"记录长度 {length} 超出页界")
        if end > FOOTER_CRC_OFFSET:
            raise TlvError("LEN_PAST_PAGE", "记录体穿出页脚 CRC 区")
        payload = bytes(page[off + 3 : end])
        records.append(TlvRecord(rtype=rtype, payload=payload, offset=off))
        off = end
    return records


def pack_record(rtype: int, payload: bytes) -> bytes:
    if len(payload) > MAX_TLV_PAYLOAD:
        raise TlvError("LEN_PAST_PAGE", "载荷过长")
    return bytes([rtype & 0xFF]) + struct.pack("<H", len(payload)) + payload


def records_byte_size(records: list[tuple[int, bytes]]) -> int:
    total = 0
    for _rtype, payload in records:
        total += 3 + len(payload)
    return total
