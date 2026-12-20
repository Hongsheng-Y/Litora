"""Local state is never resolved relative to the source tree."""
import os
from pathlib import Path


def litora_home():
    default = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'Litora' / 'Workspace'
    return Path(os.environ.get('LITORA_HOME') or default).expanduser().resolve()


def data_dir():
    return Path(os.environ.get('LITORA_DATA_DIR') or litora_home()/'data').resolve()


def db_path():
    # Optional v1.6 import only. New installations use litora.db exclusively.
    return data_dir()/'paperflow.db'
