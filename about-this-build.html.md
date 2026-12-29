# About this build

This documentation was built on **2026-12-29 19:26 UTC** from commit f689666 on branch master, for **lkj 0.1.56** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.56) is behind the latest release on PyPI (0.1.57): `pip install lkj` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | f6896662529e622260c778a1d350fa832c5b9469 |
| Branch              | master                                   |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/i2mint/lkj            |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | i2mint/lkj                                                                    |
| Run          | 52596124418                                                                   |
| Ref          | refs/heads/master                                                             |
| Event commit | f6896662529e622260c778a1d350fa832c5b9469 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                                         |
|---------------|-----------------------------------------|
| theme         | auto (Sphinx theme pydata_sphinx_theme) |
| accent        | #694191                                 |
| api_generator | autosummary                             |
| ignore        | tests/, scrap/, examples/               |
| agent_outputs | true                                    |
| aggregates    | md                                      |
| ai_artifacts  | true                                    |

## Package on PyPI

Latest release: 0.1.57, newer than the documented version (0.1.56).

## Reproduce

```bash
git clone https://github.com/i2mint/lkj && cd lkj
git checkout f6896662529e622260c778a1d350fa832c5b9469
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
