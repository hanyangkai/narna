from .bebe import BEBE  # noqa: F401
from .huyenco import HUYENCO  # noqa: F401

# Order matters: the first preset is the primary pilot shown by default in the UI.
PRESETS = {"huyenco": HUYENCO, "bebe": BEBE}
PRIMARY_PRESET = "huyenco"
