import subprocess
import tempfile

ALLOWED = {"csv", "json"}


def export(fmt):
    out = f"/tmp/orders.{fmt}"
    subprocess.run(f"dump-orders --format {fmt} > {out}", shell=True, check=True)
    return out


def cleanup():
    subprocess.run("rm -rf /var/cache/shop/*", shell=True, check=False)


def safe_export(fmt):
    if fmt not in ALLOWED:
        raise ValueError(fmt)
    with tempfile.NamedTemporaryFile(suffix="." + fmt, delete=False) as fh:
        subprocess.run(["dump-orders", "--format", fmt], stdout=fh, check=True)
        return fh.name
