"""Compare a GPU fault page with G9_TRACE_HOST_MAP output from that same run."""
import argparse
import re
from pathlib import Path

MAP = re.compile(r"g9-map device=(-?\d+) name=([\w-]+) index=(\d+) base=(0x[\da-fA-F]+) bytes=(\d+)")


def matches(lines, address, device=None, page_size=4096):
    page = address - address % page_size
    for line in lines:
        found = MAP.search(line)
        if not found:
            continue
        dev, name, index, base, length = found.groups()
        if device is not None and device != int(dev):
            continue
        start = int(base, 16)
        if start < page + page_size and page < start + int(length):
            yield f"device={dev} name={name} index={index} base={base} bytes={length}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("address", type=lambda v: int(v, 0))
    parser.add_argument("--device", type=int, help="HIP device ordinal, not PCI bus number")
    args = parser.parse_args()
    with args.log.open(errors="replace") as lines:
        hits = list(matches(lines, args.address, args.device))
    if not hits:
        print("No logged mapping overlaps this 4 KiB page. Other allocations are possible.")
        return 1
    print("Possible mappings at allocation time. Confirm the slot was still live.")
    print(*hits, sep="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
