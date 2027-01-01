"""The Python packages in the sandbox, for saying before the start whether a project can run there.

`tests/sources/test_projects.py` compares them with the sandbox's own list and says what to change.
"""

_NAMES = """
annotated-doc annotated-types anyio beautifulsoup4 certifi cffi charset-normalizer click
cloudpickle contourpy cryptography cycler duckdb et-xmlfile fastapi fonttools formulaic greenlet
h11 icalendar idna iniconfig interface-meta jinja2 joblib kiwisolver lxml manifold3d mapbox-earcut
mapbox-vector-tile markdown-it-py markupsafe matplotlib mdit-py-plugins mdurl mpmath narwhals
networkx numpy openpyxl opentelemetry-api packaging pandas patsy pdfminer-six pdfplumber pillow
playwright pluggy protobuf pyclipper pycparser pydantic pydantic-core pygments pyparsing pypdf
pypdfium2 pyproj pyshp pytest python-dateutil python-docx python-pptx pyyaml requests ruff
scikit-learn scipy shapely soundfile soupsieve starlette statsmodels sympy threadpoolctl trimesh
typing-extensions typing-inspection tzdata urllib3 uvicorn verovio wrapt xlsxwriter zxing-cpp
"""
PACKAGES = frozenset(_NAMES.split())
