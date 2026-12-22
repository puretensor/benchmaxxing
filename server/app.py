"""benchmaxxing.io server entry point.

Run: BMX_DATA=./data BMX_SITE=../site BMX_ADMIN_TOKEN=<random secret> uvicorn app:app
Re-score stored bundles with the current rules: python app.py rescore [--dry-run] [--all | RUN_ID ...]
"""
if __name__ == "__main__":
    from benchmaxxing.cli import main
    main()
else:
    from benchmaxxing.app import create_app
    app = create_app()
