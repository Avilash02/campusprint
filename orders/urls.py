from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("new/", views.new_order, name="new"),
    path("new/upload/", views.upload, name="upload"),
    path("new/prices/", views.live_prices, name="prices"),
    path("new/files/<int:pk>/remove/", views.remove_document, name="remove_document"),
    path("history/", views.order_history, name="history"),
    path("complaints/", views.complaints, name="complaints"),
    path("<str:number>/", views.order_detail, name="detail"),
    path("<str:number>/cancel/", views.cancel_order, name="cancel"),
    path("<str:number>/pay/", views.pay_online, name="pay_online"),
]
