from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [path("webhook/", views.gateway_webhook, name="webhook")]
