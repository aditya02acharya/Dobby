# What others made

Dobby builds its images on your own computer, from the packages named here. This page is a list and not
advice: read the licences before you pass an image on.

| What | Licence | Where its text is |
|---|---|---|
| **Web app**: its npm packages, in `frontend/package.json` | most MIT | `node_modules` of each |
| Its fonts Faustina, Rosario, Chivo Mono | SIL Open Font License 1.1 | `frontend/public/licences`, and in the npm packages `@fontsource-variable/*` |
| **Backend**: its Python packages, in `backend/pyproject.toml` | most MIT, BSD or Apache 2.0 | `*.dist-info` of each, in `/app/lib/python3.14/site-packages` |
| Among them psycopg | LGPL 3.0 | the same |
| **Sandbox**: the Python packages of the group `agent`, in `sandbox/pyproject.toml` | most MIT, BSD or Apache 2.0 | `*.dist-info` of each, in `/opt/agent/lib/python3.14/site-packages` |
| Among them verovio | LGPL 3.0 | the same |
| Inside shapely: GEOS | LGPL 2.1 | `LICENSE_GEOS` of shapely |
| Inside soundfile: libsndfile, and in it LAME and mpg123 | LGPL 2.1, LAME 2.0 | `_soundfile_data/COPYING` for libsndfile |
| Inside scipy: libquadmath | LGPL 2.1 | named in the `METADATA` of scipy |
| Chromium | BSD, with parts under others | `LICENSE.headless_shell` in `/opt/browsers` |
| LibreOffice | Mozilla Public License 2.0, with parts under others | `/usr/lib/libreoffice/LICENSE.html` |
| The other packages of Ubuntu, named in `sandbox/Dockerfile` | their own | not in the image, which leaves out `/usr/share/doc` |
| axe-core | Mozilla Public License 2.0 | `/opt/axe/LICENSE` |
| Fonts for posters and lettering, in `sandbox/fonts/display.toml` | SIL Open Font License 1.1 | beside each font, `/usr/share/fonts/truetype/display/*-OFL.txt` |
| **Shelf for pages**: Chart.js, D3, uPlot, KaTeX, matter.js, JSXGraph | MIT, D3 ISC | at the top of each block that goes into a page |
| **Images that are only fetched**: Caddy, PostgreSQL, SearXNG | Apache 2.0, PostgreSQL, AGPL 3.0 | with each project |

What is under the LGPL are unchanged libraries of their own, which can be replaced in the image. None of
their code goes into a page or a file that Dobby hands over.
