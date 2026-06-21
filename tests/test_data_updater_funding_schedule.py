from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
REFRESH_LOOP = REPO_ROOT / "ops" / "binance-data-updater" / "scripts" / "binance_data_refresh_loop.sh"
UPDATER_DOCKERFILE = REPO_ROOT / "ops" / "binance-data-updater" / "Dockerfile"


def test_binance_data_updater_fetches_funding_on_8h_cadence():
    text = REFRESH_LOOP.read_text()

    assert "Funding rates (at 00:00, 08:00, 16:00 UTC)" in text
    assert 'if [ "$H" -eq 0 ] || [ "$H" -eq 8 ] || [ "$H" -eq 16 ]; then' in text
    assert '_run_critical "Funding rates (${H_FMT}:00)" scripts/fetch_data.py funding --venue binance --all' in text
    assert 'if [ "$H" -eq 1 ]; then\n    _run_critical "Funding rates"' not in text


def test_binance_data_updater_healthcheck_comment_matches_hourly_loop():
    text = UPDATER_DOCKERFILE.read_text()

    assert "1h/5m candles run hourly; funding runs every 8h" in text
    assert "Max gap between health stamps is under 2h during normal operation" in text
