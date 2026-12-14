"""Vietnamese shipping (GHN, GHTK; Viettel Post / J&T planned) for confirmed NaNa orders. See docs/SHIPPING.md.

Importing this package registers its tables on `Base.metadata` (via `.models`) and exposes `router`.
"""

from . import models  # noqa: F401  (registers tables before `init_db()` runs create_all)
from .router import router  # noqa: F401
