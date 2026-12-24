import os
from django.core.asgi import get_asgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'subjectSupport.settings')

application = get_asgi_application()

# SSE async endpoints will be registered here in D-SSE001
# NOTE: Uvicorn serves all Django sync views transparently. Only SSE endpoints require async def.
