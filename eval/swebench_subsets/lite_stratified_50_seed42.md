# SWE-bench Lite Stratified 50 Subset

| Field | Value |
| --- | --- |
| Dataset | `princeton-nlp/SWE-bench_Lite` |
| Split | `test` |
| Source tasks | `300` |
| Source repos | `12` |
| Subset tasks | `50` |
| Seed | `42` |
| Strategy | Group by `repo`, shuffle each repo with fixed seed, then round-robin one task per repo until 50 tasks. |

## Repo Distribution

| Repo | Full Lite tasks | Subset tasks |
| --- | ---: | ---: |
| `astropy/astropy` | 6 | 5 |
| `django/django` | 114 | 5 |
| `matplotlib/matplotlib` | 23 | 5 |
| `mwaskom/seaborn` | 4 | 4 |
| `pallets/flask` | 3 | 3 |
| `psf/requests` | 6 | 4 |
| `pydata/xarray` | 5 | 4 |
| `pylint-dev/pylint` | 6 | 4 |
| `pytest-dev/pytest` | 17 | 4 |
| `scikit-learn/scikit-learn` | 23 | 4 |
| `sphinx-doc/sphinx` | 16 | 4 |
| `sympy/sympy` | 77 | 4 |

## Selected Instances

| # | Instance ID | Repo |
| ---: | --- | --- |
| 1 | `astropy__astropy-14995` | `astropy/astropy` |
| 2 | `django__django-15790` | `django/django` |
| 3 | `matplotlib__matplotlib-26011` | `matplotlib/matplotlib` |
| 4 | `mwaskom__seaborn-3010` | `mwaskom/seaborn` |
| 5 | `pallets__flask-4045` | `pallets/flask` |
| 6 | `psf__requests-2674` | `psf/requests` |
| 7 | `pydata__xarray-4248` | `pydata/xarray` |
| 8 | `pylint-dev__pylint-7114` | `pylint-dev/pylint` |
| 9 | `pytest-dev__pytest-8906` | `pytest-dev/pytest` |
| 10 | `scikit-learn__scikit-learn-10297` | `scikit-learn/scikit-learn` |
| 11 | `sphinx-doc__sphinx-8474` | `sphinx-doc/sphinx` |
| 12 | `sympy__sympy-16281` | `sympy/sympy` |
| 13 | `astropy__astropy-14182` | `astropy/astropy` |
| 14 | `django__django-14382` | `django/django` |
| 15 | `matplotlib__matplotlib-25332` | `matplotlib/matplotlib` |
| 16 | `mwaskom__seaborn-3407` | `mwaskom/seaborn` |
| 17 | `pallets__flask-4992` | `pallets/flask` |
| 18 | `psf__requests-3362` | `psf/requests` |
| 19 | `pydata__xarray-5131` | `pydata/xarray` |
| 20 | `pylint-dev__pylint-7993` | `pylint-dev/pylint` |
| 21 | `pytest-dev__pytest-5227` | `pytest-dev/pytest` |
| 22 | `scikit-learn__scikit-learn-11040` | `scikit-learn/scikit-learn` |
| 23 | `sphinx-doc__sphinx-8273` | `sphinx-doc/sphinx` |
| 24 | `sympy__sympy-23262` | `sympy/sympy` |
| 25 | `astropy__astropy-14365` | `astropy/astropy` |
| 26 | `django__django-15814` | `django/django` |
| 27 | `matplotlib__matplotlib-23964` | `matplotlib/matplotlib` |
| 28 | `mwaskom__seaborn-3190` | `mwaskom/seaborn` |
| 29 | `pallets__flask-5063` | `pallets/flask` |
| 30 | `psf__requests-2148` | `psf/requests` |
| 31 | `pydata__xarray-3364` | `pydata/xarray` |
| 32 | `pylint-dev__pylint-7080` | `pylint-dev/pylint` |
| 33 | `pytest-dev__pytest-11148` | `pytest-dev/pytest` |
| 34 | `scikit-learn__scikit-learn-12471` | `scikit-learn/scikit-learn` |
| 35 | `sphinx-doc__sphinx-11445` | `sphinx-doc/sphinx` |
| 36 | `sympy__sympy-17022` | `sympy/sympy` |
| 37 | `astropy__astropy-6938` | `astropy/astropy` |
| 38 | `django__django-12708` | `django/django` |
| 39 | `matplotlib__matplotlib-23476` | `matplotlib/matplotlib` |
| 40 | `mwaskom__seaborn-2848` | `mwaskom/seaborn` |
| 41 | `psf__requests-1963` | `psf/requests` |
| 42 | `pydata__xarray-4493` | `pydata/xarray` |
| 43 | `pylint-dev__pylint-5859` | `pylint-dev/pylint` |
| 44 | `pytest-dev__pytest-7373` | `pytest-dev/pytest` |
| 45 | `scikit-learn__scikit-learn-14087` | `scikit-learn/scikit-learn` |
| 46 | `sphinx-doc__sphinx-8713` | `sphinx-doc/sphinx` |
| 47 | `sympy__sympy-22005` | `sympy/sympy` |
| 48 | `astropy__astropy-12907` | `astropy/astropy` |
| 49 | `django__django-11797` | `django/django` |
| 50 | `matplotlib__matplotlib-25311` | `matplotlib/matplotlib` |
