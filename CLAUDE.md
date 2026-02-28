# Fantasy Baseball Draft Aid

## Project Overview
Interactive Streamlit dashboard for a 2025 MLB fantasy baseball draft. Visualizes projected strengths of a drafted team and helps evaluate undrafted players against current team needs.

## League Settings
- **Format**: 10-team, 5x5 rotisserie (categories)
- **Hitting categories**: AVG, RBI, R, SB, HR
- **Pitching categories**: W, ERA, WHIP, SO, SV+HLD
- **Roster**: C, 1B, 2B, 3B, SS, LF, RF, CF, UTIL, 2 SP, 3 RP, 4 IL, 12 Bench

## Data
- **Location**: `projections/hitting/` and `projections/pitching/`
- **Projection systems**: Steamer, Oopsy, Bat-X, ATC (user toggles between them in UI)
- **Format**: CSV files with marginal/z-score values (`m`-prefixed columns like `mAVG`, `mHR`, `mW`, etc.) representing value above replacement level
- **Key columns**: Name, Team, POS, ADP, PTS, Dollars, aPOS, and the `m`-prefixed category values
- **Player IDs**: `PlayerId` (FanGraphs) and `MLBAMID` for cross-system matching

## Tech Stack
- **Python 3** + **Streamlit** for interactive dashboard
- **pandas** for data manipulation
- **plotly** for charts (integrates well with Streamlit)

## Conventions
- Keep all app code in the project root or a single `app.py` unless complexity warrants splitting
- Use pandas for all CSV loading and data transformations
- Use plotly for visualizations (radar charts, bar charts, etc.)
- Streamlit session state for tracking drafted players
