# TODO

## Add units to the TESS-W4C plain-text file header

- **Problem:** `TESSW4C._get_header` (`dspp_reader/tessw4c/tessw4c.py`) writes only the file name and the column
  names. The SQM-LE header (`SQMLE._get_header` in `dspp_reader/sqmle/sqmle.py`) also writes one `# column: unit`
  line for each `astropy.units.Quantity` value.
- **Goal:** the TESS-W4C files should record the unit of each column the same way, including the per-channel
  `F1`–`F4` frequency and magnitude columns and the ambient and sky temperatures, so that the files explain
  themselves and stay usable in the long term.
- **Why now:** the ADASS 2026 proceedings paper (P824) says that the file headers record the units of each column.
  This change must be released on PyPI before the paper is submitted.
- **Status:** done on branch `tessw4c-header-units` (2026-12-31); still needs a PyPI release before the paper is submitted.
