"""The tests run on the 20 sample items (their expectations were written for them); the big
kirana list (app/kirana_items.py) has its own tests in test_kirana_catalog.py."""
import os

os.environ.setdefault("BKO_KIRANA_ITEMS", "0")
