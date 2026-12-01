from pathlib import Path

from dotenv import load_dotenv

project_root = Path(__file__).resolve().parent.parent
load_dotenv(project_root / ".env")

from app import create_app

flask_app = create_app()
celery = flask_app.extensions["celery"]
