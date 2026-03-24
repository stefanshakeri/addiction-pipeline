# Addiction Pipeline ETL

This repository implements a medallion-style ETL pipeline for YouTube videos and comments:

- `extract`: pull raw video and comment data
- `transform`: map to canonical silver schemas and generate gold user aggregates
- `load`: persist bronze/silver/gold datasets as partitioned Parquet files

## 1. Prerequisites

- Python 3.13+ (recommended: use a virtual environment)
- YouTube Data API key
- Optional: OpenAI API key (only needed for LLM-based gold filtering)

## 2. Install dependencies

From the project root:

```powershell
python -m pip install -r requirements.txt
```

If you have multiple Python installations, use the same executable you will run the pipeline with, for example:

```powershell
C:/Users/stefa/AppData/Local/Microsoft/WindowsApps/python3.13.exe -m pip install -r requirements.txt
```

## 3. Configure environment variables

You can copy `example.env` into `.env` and edit values, or set variables in your shell.

Required:

```powershell
$env:YOUTUBE_API_KEY="your_youtube_api_key"
```

Optional (for LLM gold filter):

```powershell
$env:OPENAI_API_KEY="your_openai_api_key"
```

## 4. Run the full ETL pipeline

Main entrypoint:

```powershell
python -m pipeline.run_etl --hashtags gaming focus --page-limit 1 --data-root data
```

Example sourcing hashtags from a CSV file (single column, header optional):

```powershell
python -m pipeline.run_etl --hashtags-csv .\hashtags.csv --page-limit 1 --data-root data
```

Example with comments disabled:

```powershell
python -m pipeline.run_etl --hashtags gaming --skip-comments --page-limit 1 --data-root data
```

Example with LLM gold filtering enabled:

```powershell
python -m pipeline.run_etl --hashtags gaming focus --page-limit 1 --data-root data --include-gold-llm-filter
```

Example overwrite for rerun of existing partitions:

```powershell
python -m pipeline.run_etl --hashtags gaming --page-limit 1 --data-root data --overwrite
```

## 5. Output layout

The load layer writes partitioned Parquet datasets under `data` (or your `--data-root`):

```text
data/
  bronze/
  silver/
  gold/
```

Partitions are organized by:

- `run_date=YYYY-MM-DD`
- `run_id=<uuid>`

## 6. Stage-specific commands

### Extract only

```powershell
python -m pipeline.extract.orchestrator --hashtags gaming focus --page-limit 1
```

Extract only with CSV hashtags:

```powershell
python -m pipeline.extract.orchestrator --hashtags-csv .\hashtags.csv --page-limit 1
```

### Transform from extract JSON payload

Video transform entrypoint:

```powershell
python -m pipeline.transform.youtube_video_transform --extract-output-json path/to/extract_output.json
```

Comment transform entrypoint:

```powershell
python -m pipeline.transform.youtube_comment_transform --extract-output-json path/to/extract_output.json
```

## 7. Run tests

Run all tests:

```powershell
python -m unittest discover -s tests -p "test_*.py"
```

Run only load tests:

```powershell
python -m unittest discover -s tests -p "test_load_medallion.py"
```

Run only transform tests:

```powershell
python -m unittest discover -s tests -p "test_transform_*.py"
```

## 8. Troubleshooting

- `ModuleNotFoundError` for packages like `dotenv`: ensure dependencies were installed into the same Python interpreter used to run commands.
- Empty output datasets: check your hashtag selection and API quota/state.
- Gold LLM filtering slow/rate-limited: use `--include-gold-llm-filter` only when needed and tune OpenAI rate-limit env vars.
