from django.apps import AppConfig


class HabitRewardSyncConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "habit_reward_sync"

    def ready(self):
        from . import checks  # noqa: F401
