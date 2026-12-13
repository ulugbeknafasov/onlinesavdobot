import os
from dotenv import load_dotenv
load_dotenv()
BOT_TOKEN = os.getenv('BOT_TOKEN', '')
BOT_USERNAME = os.getenv('BOT_USERNAME', '')
WEBAPP_URL = os.getenv('WEBAPP_URL', '')
STORE_NAME = os.getenv('STORE_NAME', 'OnlineXarid')
ADMIN_IDS = {int(x.strip()) for x in os.getenv('ADMIN_IDS','').split(',') if x.strip().isdigit()}
DATABASE_URL = os.getenv('DATABASE_URL','sqlite+aiosqlite:///./onlinexarid.db')

CONTACT_TELEGRAM_URL = os.getenv('CONTACT_TELEGRAM_URL', 'https://t.me/')
