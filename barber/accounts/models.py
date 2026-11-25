from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """Login for an Operator (a member of our team using the internal admin)."""
