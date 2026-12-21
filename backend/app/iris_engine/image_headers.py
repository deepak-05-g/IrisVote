from struct import Struct
from zlib import crc32

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
JPEG_SIGNATURE = b"\xff\xd8\xff"
_UINT = Struct(">I")
_PNG_DIMENSIONS = Struct(">II")
_JPEG_DIMENSIONS = Struct(">HH")
_MAX_PNG_CHUNKS = 8192
_MAX_JPEG_SEGMENTS = 1024


def png_dimensions(data: memoryview) -> tuple[int, int]:
    if len(data) < 45 or data[8:16] != b"\x00\x00\x00\x0dIHDR":
        raise ValueError
    width, height = _PNG_DIMENSIONS.unpack_from(data, 16)
    offset = 8
    has_image_data = False
    for _ in range(_MAX_PNG_CHUNKS):
        if offset + 12 > len(data):
            break
        (size,) = _UINT.unpack_from(data, offset)
        end = offset + size + 12
        if end > len(data):
            break
        kind = bytes(data[offset + 4 : offset + 8])
        if kind in (b"acTL", b"fcTL", b"fdAT") or (offset != 8 and kind == b"IHDR"):
            break
        if crc32(data[offset + 4 : end - 4]) != _UINT.unpack_from(data, end - 4)[0]:
            break
        if kind == b"IDAT":
            has_image_data = True
        if kind == b"IEND":
            if size == 0 and end == len(data) and has_image_data:
                return width, height
            break
        offset = end
    raise ValueError


def jpeg_dimensions(data: memoryview) -> tuple[int, int]:
    if data[-2:] != b"\xff\xd9":
        raise ValueError
    offset = 2
    dimensions = None
    for _ in range(_MAX_JPEG_SEGMENTS):
        if offset + 4 >= len(data) or data[offset] != 0xFF:
            break
        offset += 1
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset + 3 >= len(data):
            break
        marker = data[offset]
        if marker in (0x00, 0x01) or 0xD0 <= marker <= 0xD9:
            break
        size = int.from_bytes(data[offset + 1 : offset + 3], "big")
        end = offset + 1 + size
        if size < 2 or end >= len(data) - 2:
            break
        if marker in (0xC0, 0xC1, 0xC2):
            if dimensions is not None or size < 8:
                break
            height, width = _JPEG_DIMENSIONS.unpack_from(data, offset + 4)
            dimensions = width, height
        if marker == 0xDA and dimensions is not None and size >= 6:
            return dimensions
        offset = end
    raise ValueError
