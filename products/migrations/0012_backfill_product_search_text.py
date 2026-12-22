from django.db import migrations

from products.search import normalize_search_text


def backfill_search_text(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    products = list(Product.objects.select_related('brand', 'category'))
    if not products:
        return

    for product in products:
        parts = [
            product.name,
            product.brand.name if product.brand_id and product.brand else '',
            product.category.name if product.category_id and product.category else '',
            product.product_code,
        ]
        product.search_text = normalize_search_text(' '.join(part for part in parts if part))

    Product.objects.bulk_update(products, ['search_text'])


def clear_search_text(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    Product.objects.update(search_text='')


class Migration(migrations.Migration):

    dependencies = [
        ('products', '0011_product_search_text'),
    ]

    operations = [
        migrations.RunPython(backfill_search_text, clear_search_text),
    ]
