import pytest
from ai.admin import LlmProviderConfigAdmin
from ai.llm_config import get_llm_provider_config, resolve_llm_config
from ai.models import LlmProviderConfig
from django.contrib.admin.sites import AdminSite
from django.core.exceptions import ValidationError
from django.test import RequestFactory


@pytest.fixture
def singleton(db):
    return get_llm_provider_config()


@pytest.mark.django_db
class TestSingleton:
    def test_migration_seeds_one_row(self):
        assert LlmProviderConfig.objects.count() == 1
        assert LlmProviderConfig.objects.filter(pk=LlmProviderConfig.SINGLETON_PK).exists()

    def test_get_or_create_reuses_pk_one(self, singleton):
        again = get_llm_provider_config()
        assert again.pk == LlmProviderConfig.SINGLETON_PK
        assert again.pk == singleton.pk
        assert LlmProviderConfig.objects.count() == 1

    def test_save_forces_pk_one(self, singleton):
        singleton.pk = 99
        singleton.save()
        singleton.refresh_from_db()
        assert singleton.pk == LlmProviderConfig.SINGLETON_PK

    def test_delete_raises(self, singleton):
        with pytest.raises(ValidationError):
            singleton.delete()


@pytest.mark.django_db
class TestResolverPrecedence:
    def test_admin_model_overrides_env(self, singleton, monkeypatch):
        monkeypatch.setenv("LLM_MODEL", "env-chat")
        singleton.chat_model = "admin-chat"
        singleton.save()
        resolved = resolve_llm_config("chat")
        assert resolved.model == "admin-chat"

    def test_env_fills_blank_admin_model(self, singleton, monkeypatch):
        singleton.chat_model = ""
        singleton.save()
        monkeypatch.setenv("LLM_MODEL", "env-chat-model")
        resolved = resolve_llm_config("chat")
        assert resolved.model == "env-chat-model"

    def test_code_default_when_admin_and_env_blank(self, singleton, monkeypatch):
        singleton.draft_model = ""
        singleton.save()
        monkeypatch.delenv("LLM_DRAFT_MODEL", raising=False)
        resolved = resolve_llm_config("draft")
        assert resolved.model == "gpt-4o"

    def test_admin_timeout_overrides_env(self, singleton, monkeypatch):
        monkeypatch.setenv("LLM_REQUEST_TIMEOUT", "99")
        singleton.chat_request_timeout = 12.5
        singleton.save()
        assert resolve_llm_config("chat").timeout == 12.5

    def test_env_timeout_when_admin_blank(self, singleton, monkeypatch):
        singleton.chat_request_timeout = None
        singleton.save()
        monkeypatch.setenv("LLM_REQUEST_TIMEOUT", "22")
        assert resolve_llm_config("chat").timeout == 22.0

    def test_admin_max_tokens_overrides_env(self, singleton, monkeypatch):
        monkeypatch.setenv("LLM_CHAT_MAX_TOKENS", "500")
        singleton.chat_max_tokens = 128
        singleton.save()
        assert resolve_llm_config("chat").max_tokens == 128

    def test_env_max_tokens_when_admin_blank(self, singleton, monkeypatch):
        singleton.chat_max_tokens = None
        singleton.save()
        monkeypatch.setenv("LLM_DRAFT_MAX_TOKENS", "4096")
        assert resolve_llm_config("draft").max_tokens == 4096

    def test_provider_and_required_key(self, singleton):
        singleton.llm_provider = LlmProviderConfig.Provider.ANTHROPIC
        singleton.save()
        resolved = resolve_llm_config("chat")
        assert resolved.provider == "anthropic"
        assert resolved.required_api_key_env == "ANTHROPIC_API_KEY"

        singleton.llm_provider = LlmProviderConfig.Provider.OPENROUTER
        singleton.save()
        resolved = resolve_llm_config("draft")
        assert resolved.required_api_key_env == "LLM_API_KEY"

    def test_reasoning_effort_blank_omitted_value(self, singleton):
        singleton.reasoning_effort = ""
        singleton.save()
        assert resolve_llm_config("chat").reasoning_effort == ""

    def test_reasoning_effort_from_admin(self, singleton):
        singleton.reasoning_effort = LlmProviderConfig.ReasoningEffort.HIGH
        singleton.save()
        assert resolve_llm_config("chat").reasoning_effort == "high"


@pytest.mark.django_db
class TestAdminShell:
    def test_cannot_add_second_row_when_singleton_exists(self, admin_user, singleton):
        factory = RequestFactory()
        request = factory.get("/admin/")
        request.user = admin_user
        admin = LlmProviderConfigAdmin(LlmProviderConfig, AdminSite())
        assert admin.has_add_permission(request) is False

    def test_cannot_delete(self, admin_user, singleton):
        factory = RequestFactory()
        request = factory.get("/admin/")
        request.user = admin_user
        admin = LlmProviderConfigAdmin(LlmProviderConfig, AdminSite())
        assert admin.has_delete_permission(request, singleton) is False

    def test_change_page_renders(self, admin_client, singleton):
        response = admin_client.get(
            f"/admin/ai/llmproviderconfig/{singleton.pk}/change/"
        )
        assert response.status_code == 200
        assert b"LLM provider configuration" in response.content