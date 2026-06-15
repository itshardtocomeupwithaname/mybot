# autoescape selection uses case-insensitive comparison

Repository: pallets/flask
PR: #6013
Base ref: main

## Problem Description

Use case-insensitive comparison on file extension. Previously only lower case was used.

## Relevant Source Files

- `src/flask/sansio/app.py`
