"""Entry point for Streamlit Community Cloud: `streamlit run streamlit_app.py`."""

import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
runpy.run_path(str(Path(__file__).parent / "src" / "trs398" / "app.py"), run_name="__main__")
