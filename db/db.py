"""Keep existing API imports and ROOT overrides bound to the same module."""

import sys

from database import db

sys.modules[__name__] = db
