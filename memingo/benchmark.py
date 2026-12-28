"""Reproducible end-to-end timing of a bounded prime-counting workload."""
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

from .native import NativeError, build

MEMINGO = """ritual prime(n: whole): based {
    when n < 2 { drop cringe }
    vibe divisor: whole = 2
    grind divisor * divisor <= n {
        when n % divisor == 0 { drop cringe }
        divisor = divisor + 1
    }
    drop based
}
vibe n: whole = 2
vibe count: whole = 0
grind n <= 100000 {
    when prime(n) { count = count + 1 }
    n = n + 1
}
spill count
"""

RUST = """fn prime(n: i64) -> bool {
    if n < 2 { return false; }
    let mut d: i64 = 2;
    while d * d <= n {
        if n % d == 0 { return false; }
        d += 1;
    }
    true
}
fn main() {
    let mut n: i64 = 2;
    let mut count: i64 = 0;
    while n <= 100_000 {
        if prime(n) { count += 1; }
        n += 1;
    }
    println!("{count}");
}
"""


def run_benchmark(repeats=3, compare_vm=False):
    if not 1 <= repeats <= 20:
        raise NativeError("benchmark repeats must be between 1 and 20")
    from .bundle import build as build_bytecode
    with tempfile.TemporaryDirectory(prefix="mgo-bench-") as folder:
        root = Path(folder)
        import os
        suffix = ".exe" if os.name == "nt" else ""
        native = build(MEMINGO, root / ("native" + suffix), optimize=True)
        runners = {"Memingo Native (-O3)": [str(native)]}
        if compare_vm:
            bundle = root / "prime.mgc"
            build_bytecode(MEMINGO, bundle, True)
            # Benchmark only: retain a finite cap but allow this larger workload.
            runners["Memingo bytecode"] = [
                sys.executable, "-c",
                "from memingo.bundle import run; import sys; "
                "print(*run(sys.argv[1], max_steps=100_000_000), sep='\\n')",
                str(bundle),
            ]
        rustc = shutil.which("rustc")
        if rustc:
            rust_source = root / "prime.rs"
            rust_source.write_text(RUST, encoding="utf-8")
            rust_binary = root / ("rust" + suffix)
            subprocess.run([rustc, "-C", "opt-level=3", "-C", "overflow-checks=yes",
                            str(rust_source), "-o", str(rust_binary)], check=True)
            runners["Rust (-O, checked overflow)"] = [str(rust_binary)]
        else:
            print("Rust comparison skipped: rustc not found.")
        print(f"{platform.system()} {platform.machine()} | {repeats} timed processes per implementation")
        print("Prime count up to 100000; compilation excluded, process startup included.")
        rows = {}
        for name, command in runners.items():
            timings = []
            for _ in range(repeats):
                start = time.perf_counter()
                proc = subprocess.run(command, capture_output=True, text=True, timeout=120,
                                      cwd=Path(__file__).resolve().parent.parent)
                elapsed = time.perf_counter() - start
                if proc.returncode or proc.stdout.strip() != "9592":
                    raise NativeError(f"{name} failed output verification: {proc.stderr.strip()}")
                timings.append(elapsed)
            rows[name] = statistics.median(timings)
            print(f"{name:30} median {rows[name] * 1000:9.2f} ms")
        return rows
