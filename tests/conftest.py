import os
import sys

HERE = os.path.dirname(__file__)
FUNCTIONS = os.path.abspath(os.path.join(HERE, "..", "functions"))

# Same layout as the Lambda zip: handler.py and shared/ side by side.
sys.path.insert(0, FUNCTIONS)
sys.path.insert(0, os.path.join(FUNCTIONS, "notify"))
