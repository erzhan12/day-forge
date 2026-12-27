from django.apps import AppConfig
from django.db.models.signals import post_migrate


class SchedulesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "schedules"

    def ready(self):
        # Register system checks (e.g. SQLite-in-production warning).
        from . import checks  # noqa: F401
        from .history import keep_block_ids_unique

        post_migrate.connect(keep_block_ids_unique, sender=self)
