from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0003_productcheckrequest_ai_analysis_json_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="favoriteitem",
            name="ocr_request",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=models.deletion.CASCADE,
                related_name="favorites",
                to="catalog.productcheckrequest",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="favoriteitem",
            name="favorite_exactly_one_target",
        ),
        migrations.RemoveConstraint(
            model_name="favoriteitem",
            name="unique_favorite_product_per_user",
        ),
        migrations.RemoveConstraint(
            model_name="favoriteitem",
            name="unique_favorite_ingredient_per_user",
        ),
        migrations.RemoveConstraint(
            model_name="favoriteitem",
            name="unique_favorite_brand_per_user",
        ),
        migrations.AddConstraint(
            model_name="favoriteitem",
            constraint=models.CheckConstraint(
                condition=(
                    (
                        models.Q(product__isnull=False, ingredient__isnull=True, brand__isnull=True, ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True, ingredient__isnull=False, brand__isnull=True, ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True, ingredient__isnull=True, brand__isnull=False, ocr_request__isnull=True)
                    )
                    | (
                        models.Q(product__isnull=True, ingredient__isnull=True, brand__isnull=True, ocr_request__isnull=False)
                    )
                ),
                name="favorite_exactly_one_target",
            ),
        ),
        migrations.AddConstraint(
            model_name="favoriteitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(product__isnull=False),
                fields=("user", "product"),
                name="unique_favorite_product_per_user",
            ),
        ),
        migrations.AddConstraint(
            model_name="favoriteitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(ingredient__isnull=False),
                fields=("user", "ingredient"),
                name="unique_favorite_ingredient_per_user",
            ),
        ),
        migrations.AddConstraint(
            model_name="favoriteitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(brand__isnull=False),
                fields=("user", "brand"),
                name="unique_favorite_brand_per_user",
            ),
        ),
        migrations.AddConstraint(
            model_name="favoriteitem",
            constraint=models.UniqueConstraint(
                condition=models.Q(ocr_request__isnull=False),
                fields=("user", "ocr_request"),
                name="unique_favorite_ocr_request_per_user",
            ),
        ),
    ]
