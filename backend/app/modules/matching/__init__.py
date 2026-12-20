"""Intelligent hospital matching (Stage 6).

A deterministic, explainable recommendation engine. It never assigns a hospital:
the patient reviews the ranked list and chooses (through the existing
``select-hospital`` endpoint). Scores rank how well *reported data* matches a
request; they are not clinical assessments. See docs/matching-engine.md.
"""
