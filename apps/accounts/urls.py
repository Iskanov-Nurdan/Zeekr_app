from django.urls import path

from .views import ZeekrLoginView, ZeekrLogoutView, dashboard, favorites, history

app_name = "accounts"

urlpatterns = [
    path("login/", ZeekrLoginView.as_view(), name="login"),
    path("logout/", ZeekrLogoutView.as_view(), name="logout"),
    path("dashboard/", dashboard, name="dashboard"),
    path("favorites/", favorites, name="favorites"),
    path("history/", history, name="history"),
]
