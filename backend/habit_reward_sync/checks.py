"""System check for habit_reward_sync (feature 0131).

The feature is not a boot dependency: without a key it is off and the check
passes. A key that is set must be a valid Fernet key.
"""

from common.integration_checks import invalid_fernet_setting
from django.conf import settings
from django.core.checks import Error, register


@register()
def error_invalid_encryption_key(app_configs, **kwargs):
    if not settings.HABIT_REWARD_ENCRYPTION_KEY:
        return []
    if not invalid_fernet_setting("HABIT_REWARD_ENCRYPTION_KEY"):
        return []
    return [
        Error(
            "HABIT_REWARD_ENCRYPTION_KEY is set but is not a valid Fernet key.",
            hint=(
                "Leave it empty to keep habit-reward disabled, or generate a key with "
                '`python -c "from cryptography.fernet import Fernet; '
                'print(Fernet.generate_key().decode())"`.'
            ),
            id="habit_reward_sync.E001",
        )
    ]
