import pandas as pd
import pytest


# The browser build runs pandas 3, where text columns are a string type with NaN for blanks.
# This laptop runs pandas 2, so every test also runs with that behaviour switched on.
@pytest.fixture(autouse=True, params=[False, True], ids=["pandas2", "pandas3-strings"])
def string_mode(request):
    with pd.option_context("future.infer_string", request.param):
        yield
