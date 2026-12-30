"""The Python packages in the sandbox, for saying before the start whether a project can run there.

`tests/sources/test_projects.py` compares them with the sandbox's own list and says what to change.
"""

_NAMES = """
annotated-doc annotated-types anyio beautifulsoup4 certifi cffi charset-normalizer click
cloudpickle contourpy cryptography cycler duckdb et-xmlfile fastapi fonttools formulaic greenlet
h11 idna iniconfig interface-meta jinja2 joblib kiwisolver lxml markdown-it-py markupsafe
matplotlib mdit-py-plugins mdurl mpmath narwhals networkx numpy openpyxl opentelemetry-api
packaging pandas patsy pdfminer-six pdfplumber pillow playwright pluggy pycparser pydantic
pydantic-core pygments pyparsing pypdf pypdfium2 pytest python-dateutil python-docx python-pptx
pyyaml requests ruff scikit-learn scipy soupsieve starlette statsmodels sympy threadpoolctl
typing-extensions typing-inspection tzdata urllib3 uvicorn wrapt xlsxwriter
"""
PACKAGES = frozenset(_NAMES.split())
