from django.contrib import admin

from ai.models import AIInteraction, LlmProviderConfig


@admin.register(AIInteraction)
class AIInteractionAdmin(admin.ModelAdmin):
    list_display = ("schedule", "short_command", "created_at")
    list_select_related = ("schedule",)
    readonly_fields = ("schedule", "user_command", "ai_response", "actions_json", "created_at")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Command")
    def short_command(self, obj):
        return obj.user_command[:60]


@admin.register(LlmProviderConfig)
class LlmProviderConfigAdmin(admin.ModelAdmin):
    list_display = ("llm_provider", "chat_model", "draft_model", "reasoning_effort")
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "llm_provider",
                    "reasoning_effort",
                ),
            },
        ),
        (
            "Chat",
            {
                "fields": (
                    "chat_model",
                    "chat_request_timeout",
                    "chat_max_tokens",
                ),
            },
        ),
        (
            "Draft",
            {
                "fields": (
                    "draft_model",
                    "draft_request_timeout",
                    "draft_max_tokens",
                ),
            },
        ),
    )

    def has_add_permission(self, request):
        return not LlmProviderConfig.objects.filter(pk=LlmProviderConfig.SINGLETON_PK).exists()

    def has_delete_permission(self, request, obj=None):
        return False
