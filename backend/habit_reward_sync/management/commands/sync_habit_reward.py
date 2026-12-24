from django.core.management.base import BaseCommand

from habit_reward_sync import sync
from habit_reward_sync.models import HabitRewardAccount


class Command(BaseCommand):
    help = "Send new completions of paired Habitica items to habit-reward, once, for all users."

    def handle(self, *args, **options):
        if not sync.is_enabled():
            self.stdout.write("habit-reward is disabled: HABIT_REWARD_ENCRYPTION_KEY is not set.")
            return
        for account_id in HabitRewardAccount.objects.filter(is_paused=False).values_list(
            "pk", flat=True
        ):
            problem = sync.sync_account(account_id)
            result = "skipped" if problem is None else problem or "ok"
            self.stdout.write(f"account {account_id}: {result}")
