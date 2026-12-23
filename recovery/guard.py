"""Run inside an hg9 GPU lease. Monitor the child and preserve each trial."""

import json
import os
import re
import signal
import subprocess as sp
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HALT = Path("/var/lib/study/HALT")
SYS = Path("/sys/bus/pci/devices")
PORTS = "00:02.2 04:00.0 05:00.0 06:00.0 00:03.0 07:00.0 08:00.0 09:00.0".split()
FAULT = re.compile(
    r"gpu reset|page fault|sq_intr: error|ring .*timeout|pcie bus error|soft lockup|ret = -22|amdgpu.*(timed out|failed to reset)",
    re.I,
)


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def read(p):
    return p.read_text().strip()


def links():
    return {
        b: [
            int(read(SYS / ("0000:" + b) / "current_link_width")),
            read(SYS / ("0000:" + b) / "current_link_speed"),
        ]
        for b in PORTS
    }


def boot_id():
    return read(Path("/proc/sys/kernel/random/boot_id"))


def require_full_link(widths):
    for index, b in enumerate(PORTS):
        w, speed = widths[b]
        require(
            w >= (8 if index < 4 else 16) and speed == "8.0 GT/s PCIe",
            f"degraded PCIe path at {b}: x{w} {speed}",
        )


def aer():
    return {b: {p.name: read(p) for p in (SYS / ("0000:" + b)).glob("aer_*") if p.is_file()} for b in PORTS}


def sensors():
    require(not HALT.exists(), "watchdog HALT")
    data = {}
    for bus in ("06", "09"):
        dev = SYS / f"0000:{bus}:00.0"
        h = next((dev / "hwmon").glob("hwmon*"))
        require(int(read(h / "power1_cap")) == 115000000, "115 W cap required on " + bus)
        temps = [int(read(h / f"temp{i}_input")) / 1000 for i in (1, 2, 3)]
        require(all(0 < t < lim for t, lim in zip(temps, [87, 97, 80])), f"sensor on {bus}: {temps}")
        data[bus] = dict(
            temps=temps,
            watts=int(read(h / "power1_input")) / 1e6,
            busy=int(read(dev / "gpu_busy_percent")),
            sclk=next(
                (line.strip() for line in read(dev / "pp_dpm_sclk").splitlines() if "*" in line), "unknown"
            ),
        )
    return data


def health():
    require(
        sp.run(["systemctl", "is-active", "--quiet", "mi25-watchdog"]).returncode == 0, "watchdog inactive"
    )
    require(
        sp.run(["systemctl", "is-active", "hg9-campaign"], capture_output=True, text=True).stdout.strip()
        == "inactive",
        "old campaign active",
    )
    require(not list(Path("/sys/class/kfd/kfd/proc").iterdir()), "other GPU users")
    sensors()


def main():
    tag = sys.argv[1]
    require(re.fullmatch("[a-z0-9-]+", tag), "tag")
    out = ROOT / "results/recovery" / tag
    out.mkdir(exist_ok=False)
    require((ROOT / "run/gpu.lease.json").exists(), "requires hg9 gpu")
    health()
    (out / "boot").write_text(boot_id())
    start = int(time.time())

    def kernel():
        lines = sp.check_output(["journalctl", "-k", "--since=@" + str(start), "--no-pager"], text=True)
        (out / "kernel.log").write_text(lines)
        require(not FAULT.search(lines), "kernel fault")

    initial = aer()
    (out / "aer-before.json").write_text(json.dumps(initial, indent=1))
    row = bool(os.getenv("G9_RSPLIT") or os.getenv("RECOVERY_STRICT"))

    def snapshot(f):
        widths = links()
        if row:
            require_full_link(widths)
        print(json.dumps(dict(time=time.time(), links=widths, cards=sensors())), file=f, flush=True)

    with (out / "monitor.jsonl").open("w") as f:
        snapshot(f)
        p = sp.Popen(sys.argv[2:], process_group=0, env={**os.environ, "RECOVERY_OUTPUT": str(out)})

        def stop(*_):
            raise InterruptedError("stopping trial")

        signal.signal(signal.SIGTERM, stop)
        try:
            next_check = 0
            while p.poll() is None:
                snapshot(f)
                if time.monotonic() >= next_check:
                    kernel()
                    require(aer() == initial, "AER counters changed")
                    require(
                        sp.run(["systemctl", "is-active", "--quiet", "mi25-watchdog"]).returncode == 0,
                        "watchdog inactive",
                    )
                    next_check = time.monotonic() + 1
                time.sleep(0.03 if tag.startswith("link") else 0.5)
            require(p.returncode == 0, f"child failed {p.returncode}")
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(10)
                except sp.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
            final = aer()
            (out / "aer-after.json").write_text(json.dumps(final, indent=1))
            require(final == initial, "AER counters changed")
            kernel()
        snapshot(f)
    health()
    (out / "passed").write_text(str(time.time()))


if __name__ == "__main__":
    main()
