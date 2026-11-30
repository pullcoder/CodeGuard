import json
import pickle

import yaml


def load_settings(path):
    with open(path) as fh:
        return yaml.load(fh)


def load_safe(path):
    with open(path) as fh:
        return yaml.safe_load(fh)


def load_cache(blob):
    return pickle.loads(blob)


def load_json(text):
    return json.loads(text)


def read_lines(path):
    fh = open(path)
    return fh.read().splitlines()
