from .base import *  # noqa: F403
from .base import env

SECRET_KEY = env("SECRET_KEY", default="insecure-dev-only-key")
DEBUG = env.bool("DEBUG", default=True)
# Print Messages with their real codes and links, so a booking can be finished locally.
NOTIFICATION_BACKEND = env(
    "NOTIFICATION_BACKEND", default="barber.notifications.backends.ConsoleBackend"
)
