import hashlib
import yaml


def file_digest(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def load_config(raw: str) -> dict:
    return yaml.load(raw)


def parse_expr(expr: str):
    return eval(expr)
