from django.apps import AppConfig
from django.db.models.signals import post_delete, post_save


class ChatbotConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chatbot'
    verbose_name = 'Chatbot AI'

    def ready(self):
        from chatbot.intent.resolver import invalidate_filter_caches
        from products.models import AttributeGroup, AttributeValue, Brand, Product

        for model in (Product, Brand, AttributeGroup, AttributeValue):
            post_save.connect(invalidate_filter_caches, sender=model, dispatch_uid=f'chatbot_inv_save_{model.__name__}')
            post_delete.connect(invalidate_filter_caches, sender=model, dispatch_uid=f'chatbot_inv_del_{model.__name__}')

