"""Reading and writing of time-based request lists (`time,src,dst`) and of simulation outputs."""

from __future__ import annotations

import csv
import io
import json
from typing import Iterable, List, Optional

from .model import Request


class RequestFormatError(ValueError):
    pass


def _fmt(x: float) -> str:
    return f"{x:.3f}".rstrip("0").rstrip(".") if x != int(x) else str(int(x))


def _write_rows(fh, requests: Iterable[Request]) -> None:
    w = csv.writer(fh)
    w.writerow(["time", "src", "dst"])
    for r in requests:
        w.writerow([_fmt(r.time), r.src, r.dst])


def write_requests(path: str, requests: Iterable[Request]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        _write_rows(fh, requests)


def requests_to_csv(requests: Iterable[Request]) -> str:
    buf = io.StringIO(newline="")
    _write_rows(buf, requests)
    return buf.getvalue()


def read_requests(path: str, floors: Optional[int] = None) -> List[Request]:
    """Read a request list from CSV (`time,src,dst`, header optional) or JSON (list of objects/triples)."""
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    return parse_requests(text, floors, is_json=path.lower().endswith(".json"), label=path)


def parse_requests(text: str, floors: Optional[int] = None, is_json: Optional[bool] = None, label: str = "requests") -> List[Request]:
    path = label
    if is_json is None:
        is_json = text.lstrip().startswith("[")
    rows = []
    try:
        if is_json:
            for item in json.loads(text):
                if isinstance(item, dict):
                    rows.append((item["time"], item["src"], item["dst"]))
                else:
                    rows.append(tuple(item[:3]))
        else:
            for lineno, rec in enumerate(csv.reader(io.StringIO(text)), start=1):
                if not rec or rec[0].strip().startswith("#"):
                    continue
                if lineno == 1 and not _is_number(rec[0]):
                    continue
                if len(rec) < 3:
                    raise RequestFormatError(f"{path}:{lineno}: expected 'time,src,dst'")
                rows.append((rec[0], rec[1], rec[2]))
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise RequestFormatError(f"{path}: malformed request list ({exc})") from exc
    out: List[Request] = []
    last = -1.0
    for i, (t, s, d) in enumerate(rows):
        try:
            t, s, d = float(t), int(s), int(d)
        except (TypeError, ValueError) as exc:
            raise RequestFormatError(f"{path}: request {i}: bad number ({exc})") from exc
        if t < 0 or t < last:
            raise RequestFormatError(f"{path}: request {i}: times must be non-negative and non-decreasing")
        if s == d:
            raise RequestFormatError(f"{path}: request {i}: src == dst ({s})")
        if floors is not None and not (0 <= s < floors and 0 <= d < floors):
            raise RequestFormatError(f"{path}: request {i}: floor out of range 0..{floors - 1}")
        last = t
        out.append(Request(i, t, s, d))
    return out


def _is_number(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False
