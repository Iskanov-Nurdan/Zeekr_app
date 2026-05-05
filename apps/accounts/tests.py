from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class UserProfileLocaleTests(TestCase):
    def test_profile_is_created_and_language_is_activated(self):
        user = get_user_model().objects.create_user(username="locale-user", password="secret123")
        user.profile.language = "ky"
        user.profile.save(update_fields=["language"])

        self.client.force_login(user)
        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Content-Language"], "ky")
        self.assertEqual(response.wsgi_request.LANGUAGE_CODE, "ky")
        self.assertTrue(hasattr(user, "profile"))
