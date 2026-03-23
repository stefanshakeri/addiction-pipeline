# Running Unit Tests

This project uses Python's built-in `unittest` framework.

## From the project root

Run all test files in the `tests` directory:

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -p "test_*.py"
```

## Activate virtual environment first (optional)

You can also activate the environment and then run `python` directly:

```powershell
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests -p "test_*.py"
```

## Run a single test file

```powershell
.\venv\Scripts\python.exe -m unittest tests\test_extract_youtube_video_search.py
.\venv\Scripts\python.exe -m unittest tests\test_transform_youtube_video_transform.py
```
