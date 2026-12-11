"""Crime patterns step 0.3 (PRD C5.5, decision Item 182): exposure tables, dasymetric allocation, gates X1-X4.

    python -m eval.crime_exposure fetch    # public sources -> the local cache (outside git)
    python -m eval.crime_exposure build    # cells + denominators at H3 res 7/8/9
    python -m eval.crime_exposure gates    # X1-X4, suppression, band changes -> eval/results/2026-12-11-crime-exposure/
Needs the optional analysis packages in ``eval/crime_exposure/requirements.txt`` (h3, statsmodels, pandas, pyshp, pyproj).
"""
