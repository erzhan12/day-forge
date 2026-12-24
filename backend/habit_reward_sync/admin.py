from django.contrib import admin

from habit_reward_sync.models import HabitRewardAccount


@admin.register(HabitRewardAccount)
class HabitRewardAccountAdmin(admin.ModelAdmin):
    """Ops visibility. The encrypted key is deliberately absent from ``fields``."""

    list_display = ("user", "is_paused", "problem", "last_checked_at")
    list_select_related = ("user",)
    readonly_fields = (
        "user",
        "is_paused",
        "problem",
        "reward_time_zone",
        "habitica_zone_differs",
        "last_checked_at",
        "created_at",
        "updated_at",
    )
    fields = readonly_fields

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
