from django.conf import settings
from django.utils import translation


class UserProfileLocaleMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.supported_languages = {code for code, _label in settings.LANGUAGES}

    def __call__(self, request):
        language = None
        if getattr(request, "user", None) and request.user.is_authenticated:
            profile = getattr(request.user, "profile", None)
            language = getattr(profile, "language", None)
        if language not in self.supported_languages:
            language = translation.get_language_from_request(request, check_path=False)
        if language not in self.supported_languages:
            language = settings.LANGUAGE_CODE
        translation.activate(language)
        request.LANGUAGE_CODE = language
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", language)
        translation.deactivate()
        return response
