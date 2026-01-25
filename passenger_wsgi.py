import os
import sys

# Add project directory to path
project_home = os.path.dirname(os.path.abspath(__file__))
if project_home not in sys.path:
    sys.path.insert(0, project_home)

# Set Django settings module for production
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "kitchenware.settings.production")

from kitchenware.wsgi import application
