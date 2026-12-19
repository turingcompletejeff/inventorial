from dotenv import load_dotenv
import os

load_dotenv() # load env variables from .env file

class Config:
  # Use SQLite for testing, PostgreSQL for production
  if os.environ.get('TESTING') == 'true':
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_ENGINE_OPTIONS = {}
  else:
    SQLALCHEMY_DATABASE_URI = f"{os.environ.get('DATABASE_TYPE')}://{os.environ.get('DB_USERNAME')}:{os.environ.get('DB_PASSWORD')}@{os.environ.get('DB_HOST')}:{os.environ.get('DB_PORT')}/{os.environ.get('DB_NAME')}?connect_timeout=10"
    SQLALCHEMY_ENGINE_OPTIONS = {
            'pool_timeout': 10,
            'pool_recycle': 300,
            'pool_pre_ping': True
            }

  LOGGING_LEVEL = os.environ.get('LOGGING_LEVEL', 'WARN')
  SECRET_KEY = os.environ.get('SECRET_KEY')
  REGISTRATION_ENABLED = os.environ.get('REGISTRATION_ENABLED', 'True') == 'True'
  PROFILE_UPLOAD_FOLDER = os.path.join(os.getcwd(),'uploads/profiles')
  LISTING_UPLOAD_FOLDER = os.path.join(os.getcwd(),'uploads/listings')
  LISTING_IMAGE_MAX_SIZE = 10 * 1024 * 1024 # 10MB per photo
  MAX_CONTENT_LENGTH = 50 * 1024 * 1024 # 50MB per request, so several photos fit (security: prevent DoS attacks)
  TIMEZONE = "America/New_York"
  # vermont, newhampshire or boston
  CRAIGSLIST_REGION = os.environ.get('CRAIGSLIST_REGION') or 'vermont'
  # eBay Browse API keyset, from https://developer.ebay.com/my/keys (App ID and Cert ID)
  EBAY_CLIENT_ID = os.environ.get('EBAY_CLIENT_ID')
  EBAY_CLIENT_SECRET = os.environ.get('EBAY_CLIENT_SECRET')
  # production or sandbox, matching the keyset
  EBAY_ENV = os.environ.get('EBAY_ENV') or 'production'
  EBAY_MARKETPLACE = os.environ.get('EBAY_MARKETPLACE') or 'EBAY_US'
  EBAY_TIMEOUT = int(os.environ.get('EBAY_TIMEOUT') or 10) # seconds
  JIRA_SITE_URL = os.environ.get('JIRA_SITE_URL', '').rstrip('/')
  JIRA_EMAIL = os.environ.get('JIRA_EMAIL')
  JIRA_API_TOKEN = os.environ.get('JIRA_API_TOKEN')
  # Service account tokens only work through Atlassian's API gateway, which needs the site's cloud id
  JIRA_CLOUD_ID = os.environ.get('JIRA_CLOUD_ID')
  # Which tickets can become listings
  JIRA_PROJECT = os.environ.get('JIRA_PROJECT') or 'listing-assistant'
  JIRA_TODO_STATUS = os.environ.get('JIRA_TODO_STATUS') or 'TO DO'
  JIRA_LABEL = os.environ.get('JIRA_LABEL') or 'LISTING'
  JIRA_TIMEOUT = int(os.environ.get('JIRA_TIMEOUT') or 10) # seconds
  # Comment on the ticket when its item is listed or sold
  JIRA_WRITE_BACK = os.environ.get('JIRA_WRITE_BACK') == 'True'
