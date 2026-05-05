from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.shortcuts import redirect, render
from django.urls import reverse_lazy

from apps.catalog.models import Brand, FavoriteItem, Ingredient, Product, ProductCheckRequest, SearchHistory
from apps.moderation.models import DataIssueReport

from .forms import UserProfileForm, ZeekrAuthenticationForm


class ZeekrLoginView(auth_views.LoginView):
    template_name = "accounts/login.html"
    authentication_form = ZeekrAuthenticationForm
    redirect_authenticated_user = True


class ZeekrLogoutView(auth_views.LogoutView):
    next_page = reverse_lazy("core:home")


@login_required
def dashboard(request):
    profile = request.user.profile
    form = UserProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("accounts:dashboard")

    context = {
        "form": form,
        "profile": profile,
        "history_entries": SearchHistory.objects.filter(user=request.user)[:20],
        "favorite_items": FavoriteItem.objects.filter(user=request.user)[:20],
        "reports": DataIssueReport.objects.filter(user=request.user)[:20],
    }
    if request.user.is_staff:
        context["admin_stats"] = {
            "users_total": User.objects.count(),
            "products_total": Product.objects.count(),
            "brands_total": Brand.objects.count(),
            "ingredients_total": Ingredient.objects.count(),
            "ocr_total": ProductCheckRequest.objects.count(),
            "reports_total": DataIssueReport.objects.count(),
            "boycott_total": Brand.objects.filter(boycott_status="active").count(),
            "checks_total": SearchHistory.objects.count(),
        }
        context["admin_recent_reports"] = DataIssueReport.objects.select_related("user")[:8]
        context["admin_recent_ocr"] = ProductCheckRequest.objects.select_related("created_by")[:8]
    return render(request, "accounts/dashboard.html", context)


@login_required
def favorites(request):
    items = FavoriteItem.objects.filter(user=request.user).select_related("product", "ingredient", "brand")
    return render(request, "accounts/favorites.html", {"items": items})


@login_required
def history(request):
    entries = SearchHistory.objects.filter(user=request.user).select_related(
        "product", "ingredient", "brand", "ocr_request"
    )
    return render(request, "accounts/history.html", {"entries": entries})
