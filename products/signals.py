from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import Brand, Category, Product


def _refresh_products_search_text(products_qs):
    products = list(products_qs.select_related('brand', 'category'))
    if not products:
        return
    for product in products:
        product.search_text = product.build_search_text()
    Product.objects.bulk_update(products, ['search_text'])


@receiver(post_save, sender=Brand)
def sync_brand_products_search_text(sender, instance, created, **kwargs):
    if created:
        return
    _refresh_products_search_text(Product.objects.filter(brand=instance))


@receiver(post_save, sender=Category)
def sync_category_products_search_text(sender, instance, created, **kwargs):
    if created:
        return
    _refresh_products_search_text(Product.objects.filter(category=instance))
