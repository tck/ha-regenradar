"""Minimaler HDF5-Leser in reinem Python für die ODIM_H5-Dateien des DWD.

Unterstützt genau das, was dafür nötig ist:
  - Superblock Version 0/1, Gruppen über Symboltabellen (B-Baum v1 + lokaler Heap)
  - Objekt-Header Version 1 (inkl. Fortsetzungsblöcken)
  - Attribute (Ganzzahl, Gleitkomma, Zeichenkette fester Länge)
  - Datensätze compact/contiguous/chunked (B-Baum v1), Filter deflate und shuffle
"""
from __future__ import annotations

import struct
import zlib

SIGNATURE = b"\x89HDF\r\n\x1a\n"


class Hdf5Error(Exception):
    """Fehler beim Lesen einer HDF5-Datei."""


class Hdf5Reader:
    def __init__(self, data: bytes) -> None:
        if data[:8] != SIGNATURE:
            raise Hdf5Error("Keine HDF5-Datei.")
        ver = data[8]
        if ver > 1:
            raise Hdf5Error(f"HDF5-Superblock Version {ver} wird nicht unterstützt.")
        self.b = data
        self.so = data[13]
        self.sl = data[14]
        p = 24 + (4 if ver == 1 else 0) + 4 * self.so
        self.root = self._addr(p + self.so)
        self._paths: dict[str, int] = {"/": self.root}

    # ---------------------------------------------------------------- Grundbausteine

    def _u8(self, p: int) -> int:
        return self.b[p]

    def _u16(self, p: int) -> int:
        return struct.unpack_from("<H", self.b, p)[0]

    def _u32(self, p: int) -> int:
        return struct.unpack_from("<I", self.b, p)[0]

    def _u64(self, p: int) -> int:
        return struct.unpack_from("<Q", self.b, p)[0]

    def _addr(self, p: int) -> int:
        return self._u64(p) if self.so == 8 else self._u32(p)

    def _len(self, p: int) -> int:
        return self._u64(p) if self.sl == 8 else self._u32(p)

    def _messages(self, addr: int) -> list[tuple[int, int, int]]:
        """Nachrichten eines Objekt-Headers v1 als (typ, start, größe)."""
        if self._u8(addr) != 1:
            raise Hdf5Error("Nur Objekt-Header Version 1 unterstützt.")
        n = self._u16(addr + 2)
        blocks = [(addr + 16, self._u32(addr + 8))]
        out: list[tuple[int, int, int]] = []
        while blocks and len(out) < n:
            p, size = blocks.pop(0)
            end = p + size
            while p + 8 <= end and len(out) < n:
                mtype = self._u16(p)
                msize = self._u16(p + 2)
                data = p + 8
                if mtype == 0x10:  # Fortsetzung
                    blocks.append((self._addr(data), self._len(data + self.so)))
                out.append((mtype, data, msize))
                p = data + msize
        return out

    def _children(self, header: int) -> dict[str, int]:
        for mtype, p, _ in self._messages(header):
            if mtype != 0x11:
                continue
            btree = self._addr(p)
            heap = self._addr(p + self.so)
            heap_data = self._addr(heap + 8 + 2 * self.sl)
            out: dict[str, int] = {}
            self._walk_group_tree(btree, heap_data, out)
            return out
        return {}

    def _walk_group_tree(self, node: int, heap_data: int, out: dict[str, int]) -> None:
        if self.b[node:node + 4] != b"TREE":
            raise Hdf5Error("B-Baum erwartet.")
        level = self._u8(node + 5)
        used = self._u16(node + 6)
        p = node + 8 + 2 * self.so
        for _ in range(used):
            child = self._addr(p + self.sl)
            p += self.sl + self.so
            if level > 0:
                self._walk_group_tree(child, heap_data, out)
                continue
            if self.b[child:child + 4] != b"SNOD":
                raise Hdf5Error("SNOD erwartet.")
            cnt = self._u16(child + 6)
            e = child + 8
            for _ in range(cnt):
                name_off = self._len(e)
                hdr = self._addr(e + self.so)
                start = heap_data + name_off
                name = self.b[start:self.b.index(b"\0", start)].decode("utf-8", "replace")
                out[name] = hdr
                e += 2 * self.so + 24

    def _resolve(self, path: str) -> int:
        path = "/" + path.strip("/")
        if path in self._paths:
            return self._paths[path]
        cur = self.root
        acc = ""
        for part in [p for p in path.split("/") if p]:
            acc += "/" + part
            if acc not in self._paths:
                kids = self._children(cur)
                if part not in kids:
                    raise Hdf5Error(f"HDF5-Pfad nicht gefunden: {acc}")
                self._paths[acc] = kids[part]
            cur = self._paths[acc]
        return cur

    def list(self, path: str) -> list[str]:
        return list(self._children(self._resolve(path)))

    # ---------------------------------------------------------------- Datentypen

    def _datatype(self, p: int) -> dict:
        cv = self._u8(p)
        bits = self._u8(p + 1)
        return {
            "class": cv & 0x0F,
            "size": self._u32(p + 4),
            "signed": bool(bits & 0x08),
            "be": bool(bits & 0x01),
        }

    def _dataspace(self, p: int) -> list[int]:
        ver = self._u8(p)
        rank = self._u8(p + 1)
        if ver == 2 and self._u8(p + 3) == 0:
            return []  # skalar
        q = p + 8 if ver == 1 else p + 4
        return [self._len(q + k * self.sl) for k in range(rank)]

    @staticmethod
    def _value(t: dict, raw: bytes):
        if t["class"] == 3:
            return raw.rstrip(b"\0 ").decode("utf-8", "replace")
        end = ">" if t["be"] else "<"
        if t["class"] == 1:
            return struct.unpack(end + ("d" if t["size"] == 8 else "f"), raw)[0]
        if t["class"] == 0:
            code = {1: "b", 2: "h", 4: "i", 8: "q"}[t["size"]]
            if not t["signed"]:
                code = code.upper()
            return struct.unpack(end + code, raw)[0]
        return None

    # ---------------------------------------------------------------- Öffentliche API

    def attrs(self, path: str) -> dict:
        out: dict = {}
        for mtype, p, _ in self._messages(self._resolve(path)):
            if mtype != 0x0C:
                continue
            ver = self._u8(p)
            name_size = self._u16(p + 2)
            dt_size = self._u16(p + 4)
            ds_size = self._u16(p + 6)

            def pad(n: int) -> int:
                return (n + 7) & ~7 if ver == 1 else n

            q = p + 8 + (1 if ver == 3 else 0)
            name = self.b[q:q + name_size].rstrip(b"\0").decode("utf-8", "replace")
            q += pad(name_size)
            t = self._datatype(q)
            q += pad(dt_size)
            dims = self._dataspace(q)
            q += pad(ds_size)
            count = 1
            for d in dims:
                count *= d
            size = t["size"]
            if count == 1:
                out[name] = self._value(t, self.b[q:q + size])
            else:
                out[name] = [self._value(t, self.b[q + k * size:q + (k + 1) * size]) for k in range(min(count, 64))]
        return out

    def dataset(self, path: str) -> dict:
        """Rohdaten eines Datensatzes: {'dims', 'type', 'data'} (Zeilenfolge wie gespeichert)."""
        dims = dtype = layout = None
        filters: list[int] = []
        for mtype, p, _ in self._messages(self._resolve(path)):
            if mtype == 0x01:
                dims = self._dataspace(p)
            elif mtype == 0x03:
                dtype = self._datatype(p)
            elif mtype == 0x08:
                layout = p
            elif mtype == 0x0B:
                filters = self._filters(p)
        if dims is None or dtype is None or layout is None:
            raise Hdf5Error(f"Unvollständiger Datensatz: {path}")
        es = dtype["size"]
        total = es
        for d in dims:
            total *= d
        ver = self._u8(layout)
        if ver != 3:
            raise Hdf5Error(f"Layout-Version {ver} nicht unterstützt.")
        cls = self._u8(layout + 1)
        if cls == 1:
            a = self._addr(layout + 2)
            data = self.b[a:a + total]
        elif cls == 0:
            size = self._u16(layout + 2)
            data = self.b[layout + 4:layout + 4 + size]
        elif cls == 2:
            rank = self._u8(layout + 2)
            btree = self._addr(layout + 3)
            cdims = [self._u32(layout + 3 + self.so + 4 * k) for k in range(rank - 1)]
            data = self._read_chunks(btree, dims, cdims, es, filters)
        else:
            raise Hdf5Error(f"Layout-Klasse {cls} nicht unterstützt.")
        return {"dims": dims, "type": dtype, "data": data}

    def _filters(self, p: int) -> list[int]:
        ver = self._u8(p)
        n = self._u8(p + 1)
        q = p + (8 if ver == 1 else 2)
        ids = []
        for _ in range(n):
            fid = self._u16(q)
            has_name = ver == 1 or fid >= 256
            name_len = self._u16(q + 2) if has_name else 0
            q += 4 if has_name else 2
            nvals = self._u16(q + 2)
            q += 4
            q += ((name_len + 7) & ~7) if ver == 1 else name_len
            q += 4 * nvals
            if ver == 1 and nvals % 2:
                q += 4
            ids.append(fid)
        return ids

    def _read_chunks(self, btree: int, dims: list[int], cdims: list[int], es: int, filters: list[int]) -> bytes:
        rows, cols = (dims[0], dims[1]) if len(dims) == 2 else (1, dims[0])
        crows, ccols = (cdims[0], cdims[1]) if len(cdims) == 2 else (1, cdims[0])
        rank = len(dims)
        chunks: list[tuple[int, int, list[int], int]] = []
        self._walk_chunk_tree(btree, rank, chunks)
        out = bytearray(rows * cols * es)
        nf = len(filters)
        for size, mask, offs, addr in chunks:
            raw = self.b[addr:addr + size]
            for k, fid in enumerate(reversed(filters)):
                if mask & (1 << (nf - 1 - k)):
                    continue
                if fid == 1:
                    raw = zlib.decompress(raw)
                elif fid == 2:
                    raw = _unshuffle(raw, es)
                else:
                    raise Hdf5Error(f"HDF5-Filter {fid} nicht unterstützt.")
            r0, c0 = (offs[0], offs[1]) if rank == 2 else (0, offs[0])
            if len(chunks) == 1 and r0 == 0 and c0 == 0 and crows == rows and ccols == cols:
                return bytes(raw)  # ein Chunk deckt alles ab (so liefert es der DWD)
            w = min(ccols, cols - c0)
            for r in range(min(crows, rows - r0)):
                src = raw[r * ccols * es:(r * ccols + w) * es]
                dst = ((r0 + r) * cols + c0) * es
                out[dst:dst + w * es] = src
        return bytes(out)

    def _walk_chunk_tree(self, node: int, rank: int, chunks: list) -> None:
        if self.b[node:node + 4] != b"TREE":
            raise Hdf5Error("Chunk-B-Baum erwartet.")
        level = self._u8(node + 5)
        used = self._u16(node + 6)
        key_size = 8 + 8 * (rank + 1)
        p = node + 8 + 2 * self.so
        for _ in range(used):
            size = self._u32(p)
            mask = self._u32(p + 4)
            offs = [self._u64(p + 8 + 8 * d) for d in range(rank)]
            child = self._addr(p + key_size)
            if level > 0:
                self._walk_chunk_tree(child, rank, chunks)
            else:
                chunks.append((size, mask, offs, child))
            p += key_size + self.so


def _unshuffle(raw: bytes, es: int) -> bytes:
    if es <= 1:
        return raw
    n = len(raw) // es
    out = bytearray(len(raw))
    for b in range(es):
        out[b::es] = raw[b * n:(b + 1) * n]
    return bytes(out)
