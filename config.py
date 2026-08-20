import os
from dotenv import load_dotenv
from openai import OpenAI

# Load .env
load_dotenv()

# ==========================================================
# OMNIROUTE
# ==========================================================

OMNIROUTE_API_KEY = os.getenv("OMNIROUTE_API_KEY")
OMNIROUTE_BASE_URL = os.getenv("OMNIROUTE_BASE_URL")

client = OpenAI(
    api_key=OMNIROUTE_API_KEY,
    base_url=OMNIROUTE_BASE_URL
)

# ==========================================================
# MYSQL DATABASE
# ==========================================================

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
DB_NAME = os.getenv("DB_NAME", "restaurant_db")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD")