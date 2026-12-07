# Third-party notices and licensing scope

## Original contributions

Copyright © 2026 [yionna](https://github.com/yionna), for original contributions over which I hold copyright.
The root `LICENSE` applies to those original contributions only. It does not
assert ownership of pre-existing materials or replace their applicable terms.

## Externally supplied scaffolding and schema

The pre-existing portions of `contract.py`, `check_contract.py`, `run_sql.py`,
`submission.json` and `schema.sql` are externally supplied materials. `run_agent.py`
and `sql_tool.py` also derive from externally supplied scaffolding; the project's
licence applies only to original additions and modifications over which the
contributor holds copyright, not the underlying pre-existing portions.

No standalone upstream licence notice accompanied these files locally. No broader
licence for their pre-existing content is asserted here; applicable rights and
obligations remain with their respective holders. Do not treat their inclusion
as placing them under PolyForm Noncommercial or in the public domain.

## DuckDB

DuckDB is a runtime dependency, installed separately rather than vendored in this
source distribution. Its primary licence is MIT, reproduced below from the
installed 2.0.1 distribution. DuckDB and its bundled components retain their own
licences and notices; preserve those notices if redistributing them.

Source: https://github.com/duckdb/duckdb/blob/main/LICENSE

```text
Copyright 2018-2026 Stichting DuckDB Foundation

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

## Other dependencies and tools

Python, uv and any separately installed model server remain subject to their
respective licences. This project's licence grants no additional rights in those
components, model weights, datasets or external reference materials.
